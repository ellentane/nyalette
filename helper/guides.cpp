// SPDX-License-Identifier: GPL-3.0-or-later
//
// Vanishing points that the pen snaps to. Krita calls them assistants. They belong to a drawing, but not to any
// of its layers, and nothing in the picture shows them.
#include "nyalette.h"

#include <QCheckBox>
#include <QCoreApplication>
#include <QLineF>

#include <KLocalizedString>
#include <KisDocument.h>
#include <KisView.h>
#include <KoCanvasController.h>
#include <KoToolBase.h>
#include <KoToolManager.h>
#include <kis_canvas2.h>
#include <kis_painting_assistant.h>
#include <kundo2command.h>

namespace nyalette
{
using Guides = QList<KisPaintingAssistantSP>;

// After an undo of Krita's own tool there are clones in the place of the guides that were there before. So they
// can only be told by where they are.
static bool same(KisPaintingAssistantSP a, KisPaintingAssistantSP b)
{
    const auto &p = a->handles(), &q = b->handles();
    if (a->id() != b->id() || p.size() != q.size()) return false;
    for (int i = 0; i < p.size(); i++)
        if (QLineF(*p[i], *q[i]).length() > 0.01) return false;
    return true;
}

struct Added {
    QPointer<KisDocument> document;
    Guides guides;

    void set(bool there) const
    {
        if (!document) return; // it was closed
        Guides now = document->assistants();
        for (const KisPaintingAssistantSP &mine : guides) {
            for (int i = now.size() - 1; i >= 0; i--) {
                if (!same(now[i], mine)) continue;
                now.removeAt(i);
                break;
            }
        }
        // clones, because whoever moves a guide changes the guide itself
        if (there) now << KisPaintingAssistant::cloneAssistantList(guides);
        document->setAssistants(now);
    }
};

// Undo and redo run in the background, but guides may only be changed in Krita's main thread. The first time they
// are there already.
class AddGuides : public KUndo2Command
{
public:
    explicit AddGuides(const Added &added) : m_added(added) {}
    void redo() override
    {
        if (!m_first) later(true);
        m_first = false;
    }
    void undo() override { later(false); }

private:
    void later(bool there)
    {
        QMetaObject::invokeMethod(qApp, [added = m_added, there] { added.set(there); }, Qt::QueuedConnection);
    }

    const Added m_added;
    bool m_first = true;
};

KUndo2Command *addGuides(void *target, void *start, void *work, int &count)
{
    const Guides more = document(work)->assistants().mid(document(start)->assistants().size());
    count = more.size();
    if (!count) return nullptr;
    const Added added{document(target), KisPaintingAssistant::cloneAssistantList(more)};
    added.set(true);
    return new AddGuides(added);
}
}

using namespace nyalette;

extern "C" {
// Gives a copy vanishing points, as x and y in pixels. They replace those that this edit has added before; the
// guides that were there at the start stay.
int ny_guides(void *start, void *copy, const double *points, int n)
{
    QPointer<KisDocument> s = document(start), d = document(copy);
    const auto *kind = KisPaintingAssistantFactoryRegistry::instance()->get("vanishing point");
    if (!s || !d || !kind) return 0;
    KisImageSP i = d->image();
    Guides guides = d->assistants().mid(0, s->assistants().size());
    for (const double *p = points; p < points + 2 * n; p += 2) {
        KisPaintingAssistantSP guide(kind->createPaintingAssistant());
        const QPointF at(p[0] / i->xRes(), p[1] / i->yRes());
        guide->addHandle(new KisPaintingAssistantHandle(at), HandleType::NORMAL);
        for (int side : {-70, -140, 70, 140}) // as Krita puts them, to turn its lines with
            guide->addHandle(new KisPaintingAssistantHandle(at + QPointF(side, 0)), HandleType::SIDE);
        guide->setAssistantGlobalColorCache(d->assistantsGlobalColor());
        guides << guide;
    }
    d->setAssistants(guides);
    return 1;
}

// How many guides does a drawing have? Their first points are written to `points`, x and y in pixels.
int ny_guided(void *of, double *points, int most)
{
    QPointer<KisDocument> d = document(of);
    if (!d) return 0;
    const Guides guides = d->assistants();
    for (int i = 0; i < qMin(most, int(guides.size())); i++) {
        const QPointF at = guides[i]->handles().isEmpty() ? QPointF() : *guides[i]->handles().first();
        points[2 * i] = at.x() * d->image()->xRes();
        points[2 * i + 1] = at.y() * d->image()->yRes();
    }
    return guides.size();
}

// Without "Snap to Assistants", an option of Krita's brush, guides are nothing but lines. It is off whenever
// Krita starts. This switches it for a drawing that is in front: 1 if that was needed, 0 if not, -1 if it isn't
// in front or the option can't be found.
int ny_snap(void *of, int on)
{
    KisView *v = view(image(of));
    KoToolManager *tools = KoToolManager::instance();
    KoCanvasController *front = tools->activeCanvasController();
    if (!v || !front || front->canvas() != v->canvasBase()) return -1; // Krita would give us another one's brush
    KoToolBase *brush = tools->toolById(v->canvasBase(), "KritaShape/KisToolBrush");
    if (!brush) return -1;
    const QString name = i18nd("krita", "Snap to Assistants");
    for (const QPointer<QWidget> &options : brush->optionWidgets()) {
        if (!options) continue;
        for (QCheckBox *box : options->findChildren<QCheckBox *>()) {
            if (box->text() != name) continue;
            const bool was = box->isChecked();
            box->setChecked(on);
            return was != bool(on);
        }
    }
    return -1;
}
}
