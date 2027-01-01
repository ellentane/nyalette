// SPDX-License-Identifier: GPL-3.0-or-later
//
// How an edit gets from the hidden copy into a drawing.
//
// There are three versions of the drawing: `start` as it was when you asked, `work` with Nyalette's changes, and
// `target`, on which you may have gone on in the meantime. Whatever differs between start and work is carried
// over, down to the single pixel. Whatever you have changed yourself stays as you made it, and the report says so.
//
// All of it is one job in Krita's own queue. Nothing else runs at the same time, nobody sees a half-finished
// state, and one undo takes everything back. The preview is the same job on a fresh copy.
#include "nyalette.h"

#include <QJsonArray>
#include <QSet>

#include <KisNodeAdditionFlags.h>
#include <KisNodeRenameCommand.h>
#include <KisView.h>
#include <KoColorSpace.h>
#include <commands/kis_image_layer_move_command.h>
#include <commands/kis_node_compositeop_command.h>
#include <commands/kis_node_opacity_command.h>
#include <commands/kis_node_property_list_command.h>
#include <kis_command_utils.h>
#include <kis_image_signal_router.h>
#include <kis_datamanager.h>
#include <kis_group_layer.h>
#include <kis_image_animation_interface.h>
#include <kis_layer_properties_icons.h>
#include <kis_layer_utils.h>
#include <kis_stroke_strategy_undo_command_based.h>
#include <kis_transaction.h>
#include <kundo2stack.h>

#include <cstring>

namespace nyalette
{
using Children = QVector<QUuid>; // of one group, from the bottom to the top

static Children childrenOf(KisNodeSP parent)
{
    Children found;
    for (KisNodeSP n = parent->firstChild(); n; n = n->nextSibling())
        if (!n->isFakeNode()) found << n->uuid();
    return found;
}

// The fewest layers that have to move to get from one order to the other: all that are not part of the longest
// sequence that both have in common. Layers that only one of them has don't count.
static QSet<QUuid> movedLayers(Children before, Children after)
{
    before.removeIf([&](const QUuid &id) { return !after.contains(id); });
    after.removeIf([&](const QUuid &id) { return !before.contains(id); });
    const int n = before.size();
    QVector<QVector<int>> longest(n + 1, QVector<int>(n + 1));
    for (int i = n - 1; i >= 0; i--)
        for (int j = n - 1; j >= 0; j--)
            longest[i][j] = before[i] == after[j] ? longest[i + 1][j + 1] + 1
                                                  : qMax(longest[i + 1][j], longest[i][j + 1]);
    QSet<QUuid> moved(before.cbegin(), before.cend());
    for (int i = 0, j = 0; i < n && j < n;) {
        if (before[i] == after[j]) {
            moved.remove(before[i]);
            i++, j++;
        } else if (longest[i + 1][j] >= longest[i][j + 1])
            i++;
        else
            j++;
    }
    return moved;
}

// Krita takes the pixels of an only layer for the picture of the whole group. When that ends, all that the group has
// of its own is an empty picture, or an old one with layers that you have deleted since.
static bool borrows(KisNodeSP parent)
{
    const auto *group = qobject_cast<const KisGroupLayer *>(parent.data());
    return group && !group->projectionIsValid();
}

// All new layers of a step. The picture is made anew only when the last one is in its place, or gone. While they are
// taken out, nothing may ask for it in between: Krita would still draw the next ones when your next line throws the
// undone step away, and them with it, and then it crashes.
struct Fresh
{
    struct Place
    {
        KisNodeSP parent;
        QVector<KisNodeSP> layers;
        bool all = false; // the group has had no picture of its own
        QVector<QRect> were; // where the layers had something before they were taken out
        int lowest = 0; // and how many others lay below all of them
    };
    QVector<Place> places;

    void add(KisNodeSP layer, KisNodeSP parent)
    {
        for (Place &p : places)
            if (p.parent == parent) {
                p.layers << layer;
                return;
            }
        places << Place{parent, {layer}};
    }
    void borrowed(KisNodeSP parent)
    {
        for (Place &p : places) p.all = p.all || p.parent == parent;
    }
};
using FreshSP = std::shared_ptr<Fresh>;

// so that nothing is drawn twice where they overlap
static void cover(QVector<QRect> &rects, QRect r)
{
    if (r.isEmpty()) return;
    for (int i = 0; i < rects.size();)
        if (rects[i].intersects(r)) {
            r |= rects.takeAt(i);
            i = 0;
        } else
            i++;
    rects << r;
}

// It has to be there twice, as the first and as the last command around the new layers.
class DrawFresh : public KisCommandUtils::FlipFlopCommand
{
public:
    DrawFresh(KisImageSP image, FreshSP fresh, bool last)
        : FlipFlopCommand(last), m_image(image), m_fresh(fresh), m_last(last)
    {
    }
    void partA() override
    {
        KisImageSP image = m_image.toStrongRef();
        if (!image || !m_last) return;
        for (Fresh::Place &p : m_fresh->places) {
            p.were.clear();
            p.lowest = p.parent->childCount();
            for (const KisNodeSP &layer : p.layers) {
                cover(p.were, layer->extent() & image->bounds());
                p.lowest = qMin(p.lowest, p.parent->index(layer));
            }
        }
    }
    void partB() override
    {
        KisImageSP image = m_image.toStrongRef();
        if (!image) return;
        for (const Fresh::Place &p : m_fresh->places) {
            const QVector<QRect> rects = m_last ? come(p, image->bounds()) : go(p, image);
            // a hidden layer says nothing to the pictures of an animation that Krita has in store
            image->animationInterface()->notifyNodeChanged(p.parent.data(), rects, true);
        }
    }

private:
    // Filters above can reach beyond the new layers. Krita thinks of that only if it begins with a layer and not with
    // the group.
    static QVector<QRect> come(const Fresh::Place &p, const QRect &page)
    {
        KisNodeSP lowest = p.parent->firstChild(); // what is above it is drawn along with it
        while (lowest && !p.layers.contains(lowest)) lowest = lowest->nextSibling();
        QVector<QRect> rects;
        for (const KisNodeSP &layer : p.layers) cover(rects, p.all ? page : layer->extent() & page);
        if (lowest) lowest->setDirty(rects);
        return rects;
    }
    static QVector<QRect> go(const Fresh::Place &p, KisImageSP image)
    {
        if (p.were.isEmpty()) return p.were;
        const auto layer = [](KisNodeSP n) { return qobject_cast<const KisLayer *>(n.data()); };
        KisNodeSP next = p.parent->at(p.lowest);
        while (next && !layer(next)) next = next->nextSibling();
        if (!next) next = p.lowest ? p.parent->at(p.lowest - 1) : KisNodeSP();
        while (next && !layer(next)) next = next->prevSibling();
        if (next)
            next->setDirty(p.were);
        else
            image->refreshGraphAsync(p.parent, p.were, image->bounds());
        return p.were;
    }

    KisImageWSP m_image;
    FreshSP m_fresh;
    bool m_last;
};

// Krita's own command redraws the whole picture for every new layer. This one redraws what is on it, or leaves that
// to DrawFresh.
class AddLayer : public KUndo2Command
{
public:
    AddLayer(KisImageSP image, KisNodeSP layer, KisNodeSP parent, KisNodeSP above, FreshSP fresh)
        : m_image(image), m_layer(layer), m_parent(parent), m_above(above), m_fresh(fresh)
    {
        if (m_fresh) m_fresh->add(layer, parent);
    }
    void redo() override
    {
        KisImageSP image = m_image.toStrongRef();
        if (!image) return;
        const bool all = borrows(m_parent);
        image->addNode(m_layer, m_parent, m_above, KisNodeAdditionFlag::DontActivateNode);
        if (!m_fresh)
            m_layer->setDirty(all ? image->bounds() : m_layer->extent());
        else if (all)
            m_fresh->borrowed(m_parent);
    }
    void undo() override
    {
        KisImageSP image = m_image.toStrongRef();
        if (!image) return;
        const QRect was = m_layer->extent() & image->bounds();
        image->removeNode(m_layer);
        if (!m_fresh && !was.isEmpty())
            image->refreshGraphAsync(m_parent, QVector<QRect>{was}, image->bounds());
    }

private:
    KisImageWSP m_image;
    KisNodeSP m_layer, m_parent, m_above;
    FreshSP m_fresh;
};

KUndo2Command *addLayer(KisImageSP image, KisNodeSP layer, KisNodeSP parent, KisNodeSP above)
{
    return new AddLayer(image, layer, parent, above, nullptr);
}
// Krita's own commands redraw what is on the layer. This also redraws the rest, whenever that is needed.
class Setting : public KUndo2Command
{
public:
    Setting(KisNodeSP node, KUndo2Command *command) : m_node(node), m_command(command) {}
    void redo() override { carry(&KUndo2Command::redo); }
    void undo() override { carry(&KUndo2Command::undo); }

private:
    void carry(void (KUndo2Command::*out)())
    {
        const bool before = borrows(m_node->parent());
        (m_command.get()->*out)();
        KisImageSP image = m_node->image().toStrongRef();
        if (image && before && !borrows(m_node->parent())) m_node->setDirty(image->bounds());
    }

    KisNodeSP m_node;
    std::unique_ptr<KUndo2Command> m_command;
};

KUndo2Command *setting(KisNodeSP node, KUndo2Command *command)
{
    return new Setting(node, command);
}

class Keep : public KisCommandUtils::AggregateCommand
{
public:
    Keep(KisImageSP target, KisImageSP start, KisImageSP work, KUndo2Command *guides, JobSP job)
        : m_target(target), m_start(start->root()), m_work(work->root()), m_guides(guides), m_job(job)
    {
    }

    static bool moves(KisNodeSP start, KisNodeSP work)
    {
        bool any = false;
        walk(work, [&](KisNodeSP w) {
            KisNodeSP s = KisLayerUtils::findNodeByUuid(start, w->uuid());
            any = any || (s && moved(s, w));
        });
        return any;
    }

    void populateChildCommands() override
    {
        m_image = m_target.toStrongRef();
        if (m_image) {
            walk(m_work, [this](KisNodeSP w) { layer(w); });
            // a new layer goes right above its neighbour, so the neighbour has to be in its place by then
            walk(m_work, [this](KisNodeSP w) { place(w); });
            m_fresh = std::make_shared<Fresh>();
            addCommand(new DrawFresh(m_image, m_fresh, false));
            walk(m_work, [this](KisNodeSP w) { add(w); });
            addCommand(new DrawFresh(m_image, m_fresh, true));
            m_fresh.reset();
            if (m_guides) addCommand(m_guides.release());
        }
        QJsonObject &r = m_job->report;
        r["tiles"] = m_squares;
        r["clash"] = m_clash;
        r["added"] = m_added;
        r["changed"] = m_changed;
        r["gone"] = m_gone;
        r["locked"] = m_locked;
        r["moved"] = m_moved;
        r["yours"] = m_yours;
        // the hidden copies must not live on in the undo history
        m_image = nullptr;
        m_start = m_work = nullptr;
        m_job.reset();
    }

private:
    // All layers below a node, each before what is in it, from the bottom to the top. Not those that stand for
    // guides and reference pictures: Krita makes them itself, and they hold on to the very drawing they are in.
    static void walk(KisNodeSP parent, const std::function<void(KisNodeSP)> &f)
    {
        for (KisNodeSP n = parent->firstChild(); n; n = n->nextSibling()) {
            if (n->isFakeNode()) continue;
            f(n);
            walk(n, f);
        }
    }

    KisNodeSP inStart(KisNodeSP n) { return KisLayerUtils::findNodeByUuid(m_start, n->uuid()); }
    KisNodeSP inTarget(KisNodeSP n) { return KisLayerUtils::findNodeByUuid(m_image->root(), n->uuid()); }
    static QString name(KisNodeSP n) { return n->uuid().toString(); }

    void layer(KisNodeSP w)
    {
        KisNodeSP s = inStart(w);
        if (!s) return; // new, comes later
        QVector<QPoint> squares;
        if (s->paintDevice() && w->paintDevice()) squares = differing(s->paintDevice(), w->paintDevice());
        const bool set = w->name() != s->name() || w->opacity() != s->opacity()
            || w->compositeOpId() != s->compositeOpId() || w->visible(false) != s->visible(false)
            || w->userLocked() != s->userLocked();
        if (squares.isEmpty() && !set) return;
        KisNodeSP t = inTarget(w);
        if (!t) {
            m_gone << name(w);
            return;
        }
        if (!squares.isEmpty()) pixels(t, s, w, squares);
        if (set) settings(t, s, w);
    }

    void pixels(KisNodeSP t, KisNodeSP s, KisNodeSP w, const QVector<QPoint> &squares)
    {
        KisPaintDeviceSP start = s->paintDevice(), mine = w->paintDevice(), target = t->paintDevice();
        if (t->userLocked() && !s->userLocked()) {
            m_locked << name(t);
            return;
        }
        if (!target || target->x() != start->x() || target->y() != start->y()
            || *target->colorSpace() != *start->colorSpace() || target->defaultPixel() != start->defaultPixel()) {
            m_moved << name(t);
            return;
        }
        const QPoint origin(target->x(), target->y());
        KisDataManagerSP was = start->dataManager(), wanted = mine->dataManager(), is = target->dataManager();
        QVector<QPoint> written;
        int both = 0;
        KisTransaction transaction(target);
        for (const QPoint &q : squares) {
            const QRect r(q * SQUARE, QSize(SQUARE, SQUARE));
            bool a, b;
            const auto *before = was->getReadOnlyTileLazy(q.x(), q.y(), a)->tileData();
            if (before == is->getReadOnlyTileLazy(q.x(), q.y(), b)->tileData())
                is->bitBlt(wanted.data(), r); // shares the square instead of copying it
            else if (!merge(target, start, mine, r.translated(origin), both))
                continue;
            written << q;
        }
        addCommand(transaction.endAndTake());
        target->setDirty(rectangles(written, origin));
        if (both) m_clash[name(t)] = both;
        if (!written.isEmpty()) changed(t);
        m_squares += written.size();
    }

    // Both of us have been in this square. Yours stays wherever you have changed a pixel.
    static bool merge(KisPaintDeviceSP target, KisPaintDeviceSP start, KisPaintDeviceSP mine, QRect r, int &both)
    {
        const KoColorSpace *colours = target->colorSpace();
        const int size = target->pixelSize(), n = SQUARE * SQUARE;
        QByteArray s(n * size, 0), m(n * size, 0), t(n * size, 0);
        const auto bytes = [](QByteArray &x) { return reinterpret_cast<quint8 *>(x.data()); };
        start->readBytes(bytes(s), r);
        mine->readBytes(bytes(m), r);
        target->readBytes(bytes(t), r);
        // a pixel that can't be seen has no colour, whatever its numbers say
        const auto differ = [&](const quint8 *a, const quint8 *b) {
            return memcmp(a, b, size) && (colours->opacityU8(a) || colours->opacityU8(b));
        };
        bool any = false;
        for (int i = 0; i < n * size; i += size) {
            const quint8 *was = bytes(s) + i, *wanted = bytes(m) + i;
            quint8 *is = bytes(t) + i;
            if (!differ(was, wanted)) continue;
            if (!differ(was, is)) {
                memcpy(is, wanted, size);
                any = true;
            } else if (differ(wanted, is))
                both++;
        }
        if (any) target->writeBytes(bytes(t), r);
        return any;
    }

    // each setting on its own: mine arrives if you haven't touched it
    void settings(KisNodeSP t, KisNodeSP s, KisNodeSP w)
    {
        bool yours = false, any = false;
        const auto carry = [&](bool mine, bool same, bool untouched, const std::function<KUndo2Command *()> &make) {
            if (!mine || same) return;
            if (untouched) {
                addCommand(setting(t, make()));
                any = true;
            } else
                yours = true;
        };
        carry(w->name() != s->name(), w->name() == t->name(), t->name() == s->name(),
              [&] { return new KisNodeRenameCommand(t, t->name(), w->name()); });
        carry(w->opacity() != s->opacity(), w->opacity() == t->opacity(), t->opacity() == s->opacity(),
              [&] { return new KisNodeOpacityCommand(t, w->opacity()); });
        carry(w->compositeOpId() != s->compositeOpId(), w->compositeOpId() == t->compositeOpId(),
              t->compositeOpId() == s->compositeOpId(),
              [&] { return new KisNodeCompositeOpCommand(t, w->compositeOpId()); });
        const auto flag = [&](const KoID &id, bool on) {
            KisBaseNode::PropertyList p = t->sectionModelProperties();
            KisLayerPropertiesIcons::setNodeProperty(&p, id, on);
            return new KisNodePropertyListCommand(t, p);
        };
        carry(w->visible(false) != s->visible(false), w->visible(false) == t->visible(false),
              t->visible(false) == s->visible(false),
              [&] { return flag(KisLayerPropertiesIcons::visible, w->visible(false)); });
        carry(w->userLocked() != s->userLocked(), w->userLocked() == t->userLocked(),
              t->userLocked() == s->userLocked(),
              [&] { return flag(KisLayerPropertiesIcons::locked, w->userLocked()); });
        if (yours) m_yours << name(t);
        if (any) changed(t);
    }

    // the nearest layer below it that the target has in the same group; none means the very bottom
    KisNodeSP below(KisNodeSP w, KisNodeSP parent)
    {
        for (KisNodeSP n = w->prevSibling(); n; n = n->prevSibling()) {
            KisNodeSP t = n->isFakeNode() ? KisNodeSP() : inTarget(n);
            if (t && t->parent() == parent) return t;
        }
        return KisNodeSP();
    }

    // Nyalette makes only plain paint layers. A group would bring along what is in it, and that would come twice.
    void add(KisNodeSP w)
    {
        if (inStart(w)) return;
        KisNodeSP parent = inTarget(w->parent());
        if (!parent) {
            m_gone << name(w->parent());
            return;
        }
        KisNodeSP layer = w->clone();
        layer->setUuid(w->uuid());
        layer->setImage(m_image);
        addCommand(new AddLayer(m_image, layer, parent, below(w, parent), m_fresh));
        m_added << name(w);
    }

    // Was a layer moved, from one version of the drawing to another? Not if only others moved around it.
    static bool moved(KisNodeSP before, KisNodeSP after)
    {
        KisNodeSP a = before->parent(), b = after->parent();
        if (a->uuid() != b->uuid()) return true;
        return movedLayers(childrenOf(a), childrenOf(b)).contains(after->uuid());
    }

    void place(KisNodeSP w)
    {
        KisNodeSP s = inStart(w);
        if (!s || !moved(s, w)) return;
        KisNodeSP t = inTarget(w);
        if (!t) return; // you deleted it
        KisNodeSP group = inTarget(w->parent());
        if (!group) {
            m_gone << name(w->parent());
            return;
        }
        bool inside = false; // you have put the group into this very layer
        for (KisNodeSP n = group; n; n = n->parent()) inside = inside || n == t;
        if (inside || moved(s, t)) {
            m_yours << name(t);
            return;
        }
        KisNodeSP above = below(w, group);
        if (t->parent() == group && t->prevSibling() == above) return;
        addCommand(new KisImageLayerMoveCommand(m_image, t, group, above, true));
        changed(t);
    }

    void changed(KisNodeSP t)
    {
        if (!m_changed.contains(name(t))) m_changed << name(t);
    }

    KisImageWSP m_target;
    KisImageSP m_image;
    KisNodeSP m_start, m_work;
    std::unique_ptr<KUndo2Command> m_guides;
    FreshSP m_fresh;
    JobSP m_job;
    int m_squares = 0;
    QJsonObject m_clash;
    QJsonArray m_added, m_changed, m_gone, m_locked, m_moved, m_yours;
};

// Krita jumps to every layer that is moved. This takes you back, also after undo and redo. It has to be there
// twice, as the first and as the last command of the step.
class BackToYours : public KisCommandUtils::FlipFlopCommand
{
public:
    BackToYours(KisImageSP image, KisNodeSP yours, bool last) : FlipFlopCommand(last), m_image(image), m_yours(yours) {}
    void partB() override
    {
        KisImageSP image = m_image.toStrongRef();
        if (!image) return;
        image->signalRouter()->emitNotification(
            ComplexNodeReselectionSignal(m_yours, KisNodeList(), m_yours, KisNodeList()));
    }

private:
    KisImageWSP m_image;
    KisNodeSP m_yours;
};

// How a step in the history is known here: by its address and its text. The address alone wouldn't do, because a
// new step can get the one of a step that is gone.
static QString known(const KUndo2Command *step)
{
    return QString("%1 %2").arg(quintptr(step), 0, 16).arg(step->actionText());
}

// Nothing goes on in a drawing while one of these exists, if it could be had. The history may be read only then:
// every stroke ends in a thread of its own, and puts its step there without asking anybody.
class Rest
{
public:
    explicit Rest(KisImageSP image)
        : m_image(image && image->isIdle() && image->tryBarrierLock(true) ? image : nullptr)
    {
    }
    ~Rest()
    {
        if (m_image) m_image->unlock();
    }
    explicit operator bool() const { return m_image; }

private:
    Q_DISABLE_COPY(Rest)
    KisImageSP m_image;
};

// One undo step. Krita's own KisProcessingApplicator would first ask every tool to come to an end, and the crop
// tool would then cut the drawing to a frame that you are still drawing. It could also be stopped with Esc.
class Handover : public KisStrokeStrategyUndoCommandBased
{
public:
    Handover(KisImageSP image, const char *name, JobSP job)
        : KisStrokeStrategyUndoCommandBased(kundo2_noi18n(QString::fromUtf8(name)), false, image.data()), m_job(job)
    {
        setRequestsOtherStrokesToEnd(false);
        setAsynchronouslyCancellable(false);
    }
    void finishStrokeCallback() override
    {
        KisStrokeStrategyUndoCommandBased::finishStrokeCallback();
        done.set_value(true);
    }
    void postProcessToplevelCommand(KUndo2Command *step) override // which gets into the history as it is
    {
        KisStrokeStrategyUndoCommandBased::postProcessToplevelCommand(step);
        m_job->report["step"] = known(step);
    }
    std::promise<bool> done; // is broken if the drawing is closed before

private:
    JobSP m_job;
};
}

using namespace nyalette;

extern "C" {
// Carries everything that differs between start and work over to target, as one undo step with this name.
// `active` is the layer that you are on; without a window, as in a hidden copy, it is empty. Returns a job.
// Report, always with ids of layers:
//   tiles   how many squares were written        added, changed   what it did
//   clash   {id: pixels that both of us changed; yours stayed}
//   gone, locked, moved    layers that Nyalette wanted to paint on, but you deleted, locked or moved them
//   yours   layers with a setting or a place that both of us changed; yours stayed
//   guides  how many there are more
//   step    how ny_step() knows it
int ny_keep(void *target, void *start, void *work, const char *name, const char *active)
{
    KisImageSP t = image(target), s = image(start), w = image(work);
    if (!t || !s || !w) return 0;
    KisNodeSP yours = *active && Keep::moves(s->root(), w->root()) ? node(target, active) : KisNodeSP();
    JobSP job = std::make_shared<Job>();
    int count = 0;
    KUndo2Command *guides = addGuides(target, start, work, count);
    job->report["guides"] = count;
    auto *step = new Handover(t, name, job);
    job->end = step->done.get_future();
    const KisStrokeId id = t->startStroke(step);
    const auto add = [&](KUndo2Command *c, KisStrokeJobData::Sequentiality order,
                         KisStrokeJobData::Exclusivity others = KisStrokeJobData::NORMAL) {
        t->addJob(id, new KisStrokeStrategyUndoCommandBased::Data(c, false, order, others));
    };
    if (yours) add(new BackToYours(t, yours, false), KisStrokeJobData::BARRIER);
    add(new Keep(t, s, w, guides, job), KisStrokeJobData::SEQUENTIAL, KisStrokeJobData::EXCLUSIVE);
    if (yours) add(new BackToYours(t, yours, true), KisStrokeJobData::BARRIER);
    t->endStroke(id);
    return watch(job);
}

// Which step Ctrl+Z would take back next. Returns 0 if there is nothing to take back, and -2 if nobody can tell
// at the moment, because something goes on in the drawing.
int ny_top(void *document, char *name, int size)
{
    *name = 0;
    const Rest rest(image(document));
    if (!rest) return -2;
    KUndo2QStack *steps = undoStack(document);
    const KUndo2Command *top = steps && steps->index() > 0 ? steps->command(steps->index() - 1) : nullptr;
    if (top) qstrncpy(name, known(top).toUtf8(), size);
    return bool(top);
}

// What has become of a step: 2 if Ctrl+Z would take it back next, 1 if there are later ones on top of it, 0 if it
// is taken back, -1 if it is gone for ever, and -2 if nobody can tell at the moment.
int ny_step(void *document, const char *step)
{
    const Rest rest(image(document));
    if (!rest) return -2;
    KUndo2QStack *steps = undoStack(document);
    for (int i = steps ? steps->count() - 1 : -1; i >= 0; i--)
        if (known(steps->command(i)) == QString::fromUtf8(step))
            return i >= steps->index() ? 0 : i == steps->index() - 1 ? 2 : 1;
    return -1;
}

// The id of the layer you are on. Krita's own Document.activeNode() can't be used: it first lets everything run
// that waits for its turn, even Krita's end, in the middle of the function that has asked.
int ny_active(void *document, char *id, int size)
{
    *id = 0;
    KisView *v = view(image(document));
    KisNodeSP n = v ? v->currentNode() : KisNodeSP();
    if (n) qstrncpy(id, n->uuid().toString().toLatin1(), size);
    return bool(n);
}
}
