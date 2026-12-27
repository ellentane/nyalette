// SPDX-License-Identifier: GPL-3.0-or-later
#include "kriter.h"

#include <QHash>
#include <QPointer>
#include <QThreadPool>
#include <QUuid>

#include <KisDocument.h>
#include <kis_layer_utils.h>

// The class behind Krita's Python Document. Its document() is exported, but private in Krita's header.
class Document
{
public:
    QPointer<KisDocument> document() const;
};

namespace kriter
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

KisImageSP image(void *document)
{
    QPointer<KisDocument> d = document ? static_cast<Document *>(document)->document() : nullptr;
    return d ? KisImageSP(d->image()) : KisImageSP();
}

KisNodeSP node(void *document, const char *id)
{
    KisImageSP i = image(document);
    return i ? KisLayerUtils::findNodeByUuid(i->root(), QUuid(QString::fromLatin1(id))) : KisNodeSP();
}

KisPaintDeviceSP device(void *document, const char *id)
{
    if (!*id) {
        KisImageSP i = image(document);
        return i ? i->projection() : KisPaintDeviceSP();
    }
    KisNodeSP n = node(document, id);
    return n ? n->paintDevice() : KisPaintDeviceSP();
}

int watch(JobSP job)
{
    s_jobs.insert(++s_last, job);
    return s_last;
}

int background(std::function<bool(QByteArray &)> work)
{
    JobSP job = std::make_shared<Job>();
    pool()->start([job, work] {
        const bool ok = work(job->report);
        job->state = ok ? 1 : -1;
    });
    return watch(job);
}
}

using namespace kriter;

extern "C" {
// 0 while it runs, 1 when it is done, -1 if it failed or was never started
int kr_job(int number)
{
    JobSP job = s_jobs.value(number);
    if (!job) return -1;
    const int state = job->state;
    if (state && job->report.isEmpty()) s_jobs.remove(number);
    return state;
}

// what a finished job has to say; asking for it forgets the job
int kr_report(int number, char *text, int size)
{
    JobSP job = s_jobs.take(number);
    if (!job || job->report.size() >= size) return -1;
    qstrncpy(text, job->report.constData(), size);
    return job->report.size();
}

// is nothing being painted or put together in this drawing?
int kr_idle(void *document)
{
    KisImageSP i = image(document);
    return i ? i->isIdle() : -1;
}

// before Krita closes: nothing of ours may still be running
int kr_finish()
{
    pool()->waitForDone();
    return 1;
}
}
