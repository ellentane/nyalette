// SPDX-License-Identifier: GPL-3.0-or-later
#include "nyalette.h"

#include <QHash>
#include <QJsonDocument>
#include <QPointer>
#include <QThreadPool>
#include <QUuid>

#include <KisDocument.h>
#include <KisPart.h>
#include <KisView.h>
#include <KoCanvasController.h>
#include <KoToolManager.h>
#include <KoColorSpaceRegistry.h>
#include <kis_canvas2.h>
#include <kis_command_utils.h>
#include <kis_layer_utils.h>
#include <kis_processing_applicator.h>
#include <kundo2stack.h>

// The class behind Krita's Python Document. Its document() is exported, but private in Krita's header.
class Document
{
public:
    QPointer<KisDocument> document() const;
};

namespace nyalette
{
static QHash<int, JobSP> s_jobs;
static int s_last = 0;

static QThreadPool *pool()
{
    static QThreadPool *threads = [] {
        auto *p = new QThreadPool;
        p->setMaxThreadCount(2);
        return p;
    }();
    return threads;
}

QPointer<KisDocument> document(void *of)
{
    return of ? static_cast<Document *>(of)->document() : nullptr;
}

KisImageSP image(void *of)
{
    QPointer<KisDocument> d = document(of);
    return d ? KisImageSP(d->image()) : KisImageSP();
}

KUndo2QStack *undoStack(void *of)
{
    QPointer<KisDocument> d = document(of);
    return d ? d->undoStack() : nullptr;
}

KisView *view(KisImageSP image)
{
    if (!image) return nullptr;
    QList<QPointer<KisView>> views = KisPart::instance()->views();
    KoCanvasController *front = KoToolManager::instance()->activeCanvasController();
    if (auto *canvas = front ? dynamic_cast<KisCanvas2 *>(front->canvas()) : nullptr) views.prepend(canvas->imageView());
    for (const QPointer<KisView> &v : views)
        if (v && v->image().data() == image.data()) return v;
    return nullptr;
}

KisNodeSP node(void *of, const char *id)
{
    KisImageSP i = image(of);
    return i ? KisLayerUtils::findNodeByUuid(i->root(), QUuid(QString::fromLatin1(id))) : KisNodeSP();
}

KisPaintDeviceSP device(void *of, const char *id)
{
    if (!*id) {
        KisImageSP i = image(of);
        return i ? i->projection() : KisPaintDeviceSP();
    }
    KisNodeSP n = node(of, id);
    return n ? n->paintDevice() : KisPaintDeviceSP();
}

int watch(JobSP job)
{
    s_jobs.insert(++s_last, job);
    return s_last;
}

int background(std::function<bool(QJsonObject &)> work)
{
    JobSP job = std::make_shared<Job>();
    pool()->start([job, work]() mutable {
        const bool ok = work(job->report);
        work = nullptr; // lets go of the drawings, so that this thread never is the last one to have them
        job->state = ok ? 1 : -1;
    });
    return watch(job);
}

int alone(KisImageSP image, std::function<bool(QJsonObject &)> work)
{
    JobSP job = std::make_shared<Job>();
    KisProcessingApplicator applicator(image, KisNodeList(), KisProcessingApplicator::NONE);
    applicator.applyCommand(new KisCommandUtils::LambdaCommand([job, work]() -> KUndo2Command * {
                                job->failed = !work(job->report);
                                return nullptr;
                            }),
                            KisStrokeJobData::SEQUENTIAL, KisStrokeJobData::EXCLUSIVE);
    applicator.end();
    job->end = applicator.successfullyCompletedFuture();
    return watch(job);
}
}

using namespace nyalette;

extern "C" {
// Called once, before anything else. Whenever a drawing is closed while fewer than a hundred tiles are in use, Krita
// gives back the memory that all tiles come from. It looks whether one of them is being used, but not whether a new one
// is just being made. You could be painting in a tiny drawing while Nyalette closes a hidden copy of it, so Nyalette always
// keeps a hundred tiles of its own. They take 1.6 MB, and stay until Krita has ended
void ny_ready()
{
    static KisPaintDevice *own = nullptr;
    if (own) return;
    own = new KisPaintDevice(KoColorSpaceRegistry::instance()->rgb8());
    own->ref();
    const QVector<quint8> something(640 * 640 * 4, 1);
    own->writeBytes(something.constData(), QRect(0, 0, 640, 640));
}

// 0 while it runs, 1 when it is done, -1 if it failed or was never started
int ny_job(int number)
{
    JobSP job = s_jobs.value(number);
    if (!job) return -1;
    if (job->end.valid() && job->end.wait_for(std::chrono::seconds(0)) == std::future_status::ready) {
        try {
            job->state = job->end.get() && !job->failed ? 1 : -1;
        } catch (const std::future_error &) { // the drawing was closed in the middle
            job->state = -1;
        }
    }
    const int state = job->state;
    if (state && job->report.isEmpty()) s_jobs.remove(number);
    return state;
}

// what a finished job has to say, as JSON. Returns how long it is, and forgets the job once it fits into `size`
int ny_report(int number, char *text, int size)
{
    JobSP job = s_jobs.value(number);
    if (!job) return 0;
    const QByteArray json = QJsonDocument(job->report).toJson(QJsonDocument::Compact);
    if (json.size() < size) {
        qstrncpy(text, json.constData(), size);
        s_jobs.remove(number);
    }
    return json.size();
}

// is nothing being painted or put together in this drawing?
int ny_idle(void *document)
{
    KisImageSP i = image(document);
    return i ? i->isIdle() : -1;
}

// Finishes what Krita keeps open for a while: a layer you have just moved or deleted, because another one could
// follow. With `tools` also a transformation or a move that you haven't applied yet, as Krita does before it saves.
// Not every tool may be asked for that: the crop tool would cut the drawing to the frame that you are still drawing.
int ny_settle(void *document, int tools)
{
    KisImageSP i = image(document);
    if (!i) return 0;
    Q_EMIT i->sigStrokeEndRequestedActiveNodeFiltered(); // only Krita's list of layers listens to this one
    const QString tool = KoToolManager::instance()->activeToolId();
    if (tools && (tool == "KisToolTransform" || tool == "KritaTransform/KisToolMove")) i->requestStrokeEnd();
    return 1;
}

// Copying needs a drawing at rest. Never waits: 0 if something is being painted. Always unlock again.
int ny_lock(void *document)
{
    KisImageSP i = image(document);
    return i && i->tryBarrierLock(true);
}

int ny_unlock(void *document)
{
    image(document)->unlock();
    return 1;
}
}
