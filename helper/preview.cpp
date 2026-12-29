// SPDX-License-Identifier: GPL-3.0-or-later
//
// Shows over the canvas what the drawing would look like with an edit, also while the edit is still being made.
// Krita's canvas draws it itself, like its reference pictures, so it stays under the outline of the brush and moves
// with every turn and zoom. Only what really differs is drawn. Where you go on painting, it gives way at once.
#include "kriter.h"

#include <QHash>
#include <QJsonArray>
#include <QMap>
#include <QPainter>
#include <QPointer>
#include <QSet>
#include <QtConcurrent>
#include <QtMath>

#include <KisDisplayConfig.h>
#include <KisPart.h>
#include <KisView.h>
#include <canvas/kis_canvas2.h>
#include <canvas/kis_canvas_decoration.h>
#include <canvas/kis_canvas_widget_base.h>
#include <canvas/kis_coordinates_converter.h>
#include <canvas/kis_display_color_converter.h>
#include <kis_config.h>
#include <kis_default_bounds.h>

namespace kriter
{
constexpr int BLOCK = 4 * SQUARE; // a part of the preview has this many pixels in each direction
constexpr int SIZES = 5; // each part is kept whole, at a half, a quarter, ... for looking from further away
static const QString NAME = QStringLiteral("kriter");

struct Part {
    QRect rect;            // where it is in the picture
    QVector<QImage> sizes;
    bool clear = false;    // something shines through, so Krita's chequered pattern has to be under it
    bool painted = false;  // you have painted here since then
};

struct Picture {
    QVector<Part> parts;
    KisPaintDeviceSP of; // the whole picture that they were made from
    QBrush pattern;
    bool scrolls = false; // the pattern moves with the picture, instead of standing still
    bool veiled = false;
    bool old = false; // the drawing has changed since then
    bool growing = false; // the edit isn't finished yet
};
using PictureSP = std::shared_ptr<Picture>;

// in which part a pixel is, as column and row
static QPoint block(QPoint pixel)
{
    return QPoint(qFloor(pixel.x() / double(BLOCK)), qFloor(pixel.y() / double(BLOCK)));
}

class Overlay : public KisCanvasDecoration
{
public:
    explicit Overlay(QPointer<KisView> view)
        : KisCanvasDecoration(NAME, view)
    {
        setPriority(-10); // under Krita's rulers, guides and reference pictures
    }

    PictureSP picture;

protected:
    void drawDecoration(QPainter &gc, const QRectF &area, const KisCoordinatesConverter *c, KisCanvas2 *) override
    {
        if (!picture || picture->veiled) return;
        const QTransform there = c->imageToWidgetTransform();
        const qreal scale = c->effectivePhysicalZoom(); // pixels of the screen for one of the picture
        // about the same choice as Krita's canvas makes, so that nothing jumps when the edit is kept
        int size = 0;
        while (scale * (2 << size) < 1 && size + 1 < SIZES) size++;

        gc.save();
        gc.setTransform(there);
        gc.setRenderHint(QPainter::Antialiasing, false); // or the parts would have seams
        gc.setRenderHint(QPainter::SmoothPixmapTransform, scale < 2); // like Krita
        gc.setPen(Qt::NoPen);
        const QRectF seen = c->documentToImage(area);
        QBrush pattern = picture->pattern;
        QTransform turn;
        QPointF origin;
        QPolygonF all;
        c->getQPainterCheckersInfo(&turn, &origin, &all, picture->scrolls);
        pattern.setTransform(QTransform::fromTranslate(origin.x(), origin.y()) * turn * there.inverted());
        for (const Part &p : picture->parts) {
            if (p.painted || !seen.intersects(p.rect)) continue;
            if (p.clear) gc.fillRect(QRectF(p.rect), pattern);
            const QImage &im = p.sizes[qMin(size, int(p.sizes.size()) - 1)];
            gc.drawImage(QRectF(p.rect), im, QRectF(im.rect()));
        }
        gc.restore();
    }
};

static void everyView(KisImageSP image, std::function<void(KisView *)> f)
{
    for (const QPointer<KisView> &v : KisPart::instance()->views())
        if (v && v->canvasBase() && v->image().data() == image.data()) f(v);
}

// Listens to one drawing, and knows what is shown over it.
class Watch : public QObject
{
public:
    explicit Watch(KisImageSP i)
        : image(i.data())
    {
        // at once, in whatever thread Krita paints: so that nothing is missed
        connect(image, &KisImage::sigImageUpdated, this, [this] { updates++; }, Qt::DirectConnection);
        // and in the main thread, at the same time as the new pixels reach the canvas
        connect(image, &KisImage::sigImageUpdated, this, &Watch::painted, Qt::QueuedConnection);
        // a new window of the drawing shows the same, as soon as it is ready
        connect(KisPart::instance(), &KisPart::sigViewAdded, this, [this] { if (shown) show(shown); },
                Qt::QueuedConnection);
    }

    void show(PictureSP picture)
    {
        shown = picture;
        everyView(KisImageSP(image), [picture](KisView *v) {
            KisCanvasDecorationSP d = v->canvasBase()->decoration(NAME);
            if (!d && !picture) return;
            if (!d) {
                d = new Overlay(v);
                v->canvasBase()->addDecoration(d);
            }
            static_cast<Overlay *>(d.data())->picture = picture;
            d->setVisible(bool(picture)); // this paints the canvas again, too
        });
    }

    void repaint()
    {
        everyView(KisImageSP(image), [](KisView *v) { v->canvasBase()->updateCanvas(); });
    }

    void painted(const QRect &rect)
    {
        const QPoint from = block(rect.topLeft()), to = block(rect.bottomRight());
        for (int y = from.y(); y <= to.y(); y++)
            for (int x = from.x(); x <= to.x(); x++) yours << QPoint(x, y);
        if (!shown) return;
        shown->old = true;
        bool more = false;
        for (Part &p : shown->parts) {
            if (p.painted || !p.rect.intersects(rect)) continue;
            p.painted = more = true;
            p.sizes.clear();
        }
        if (more) repaint();
    }

    QPointer<KisImage> image;
    std::atomic<int> updates{0};
    QSet<QPoint> yours; // blocks in which something has changed since kr_watch
    bool veiled = false; // while you look at the drawing as it was
    PictureSP next, shown;
};

static Watch *watcher(void *document)
{
    static QHash<KisImage *, Watch *> all;
    for (auto w = all.begin(); w != all.end();) { // drawings that were closed, perhaps this one
        if (w.value()->image) {
            ++w;
        } else {
            delete w.value();
            w = all.erase(w);
        }
    }
    KisImageSP i = image(document);
    if (!i) return nullptr;
    Watch *&w = all[i.data()];
    if (!w) w = new Watch(i);
    return w;
}

static void fill(Part &p, KisPaintDeviceSP from, const KisDisplayConfig &screen)
{
    QImage im = from->convertToQImage(screen.profile, p.rect.x(), p.rect.y(), p.rect.width(), p.rect.height(),
                                      screen.intent, screen.conversionFlags);
    im = im.convertToFormat(QImage::Format_ARGB32_Premultiplied);
    for (int y = 0; y < im.height() && !p.clear; y++) {
        const QRgb *line = reinterpret_cast<const QRgb *>(im.constScanLine(y));
        for (int x = 0; x < im.width(); x++) {
            if (qAlpha(line[x]) < 255) {
                p.clear = true;
                break;
            }
        }
    }
    if (!p.clear) im = im.convertToFormat(QImage::Format_RGB32);
    p.sizes << im;
    while (p.sizes.size() < SIZES && qMin(im.width(), im.height()) > 1) {
        im = im.scaled((im.width() + 1) / 2, (im.height() + 1) / 2, Qt::IgnoreAspectRatio,
                       Qt::SmoothTransformation);
        p.sizes << im;
    }
}
}

using namespace kriter;

extern "C" {
// How often has the finished picture changed since Kriter looks at this drawing? -1 if it was closed.
// Asked while the drawing is locked, it tells later whether a copy is still up to date.
int kr_updates(void *document)
{
    Watch *w = watcher(document);
    return w ? w->updates.load() : -1;
}

// From now on, what you paint counts as done in the meantime. Returns the same as kr_updates.
int kr_watch(void *document)
{
    Watch *w = watcher(document);
    if (w) w->yours.clear();
    return kr_updates(document);
}

// Prepares what to show over `document`: where the finished pictures of `now` and `after` differ. Both have to be
// at rest. growing: `after` isn't finished yet. Then only what is new since the last time is prepared, and nothing
// where you have painted in the meantime. Returns a job. Report: {"rects": [[x, y, w, h], ...]}
int kr_compare(void *document, void *now, void *after, int growing)
{
    Watch *w = watcher(document);
    KisImageSP a = image(now), b = image(after);
    if (!w || !a || !b) return 0;
    KisDisplayConfig screen;
    bool found = false;
    everyView(KisImageSP(w->image), [&](KisView *v) {
        screen = v->canvasBase()->displayColorConverter()->multiSurfaceDisplayConfig().canvasDisplayConfig();
        found = true;
    });
    if (!found) return 0;
    PictureSP picture = std::make_shared<Picture>();
    KisConfig settings(true);
    picture->pattern = QBrush(KisCanvasWidgetBase::createCheckersImage());
    picture->scrolls = settings.scrollCheckers();
    picture->growing = growing;
    picture->of = new KisPaintDevice(*b->projection()); // shares its pixels; painting can go on meanwhile
    picture->of->setDefaultBounds(new KisDefaultBounds()); // and it outlives the hidden copy
    w->next = picture;
    const PictureSP last = growing && w->shown ? w->shown : std::make_shared<Picture>();
    const QSet<QPoint> yours = growing ? w->yours : QSet<QPoint>();
    return background([=, was = last->of, old = last->parts, all = b->bounds()](QJsonObject &report) {
        QMap<QPair<int, int>, QRect> blocks;
        for (const QPoint &s : differing(a->projection(), picture->of)) {
            const QRect r = QRect(s * SQUARE, QSize(SQUARE, SQUARE)) & all;
            const QPoint at = block(s * SQUARE);
            if (!r.isEmpty() && !yours.contains(at)) blocks[{at.y(), at.x()}] |= r;
        }
        QHash<QPoint, Part> known;
        for (const Part &p : old) known[block(p.rect.topLeft())] = p;
        if (was)
            for (const QPoint &s : differing(was, picture->of)) known.remove(block(s * SQUARE));
        QJsonArray rects;
        for (auto r = blocks.cbegin(); r != blocks.cend(); ++r) {
            Part p = known.value(QPoint(r.key().second, r.key().first));
            if (p.rect != *r) p = Part();
            p.rect = *r;
            picture->parts << p;
            rects << QJsonArray{r->x(), r->y(), r->width(), r->height()};
        }
        QtConcurrent::blockingMap(picture->parts, [picture, screen](Part &p) {
            if (p.sizes.isEmpty()) fill(p, picture->of, screen);
        });
        report["rects"] = rects;
        return true;
    });
}

// Shows it, in all windows of the drawing. 0 if the drawing has changed since `updates`: then it has to be
// prepared again.
int kr_show(void *document, int updates)
{
    Watch *w = watcher(document);
    if (!w || !w->next || w->updates != updates) return 0;
    w->next->veiled = w->veiled; // you may be holding the button right now
    if (w->next->growing) // it doesn't have what you have painted while it was being prepared
        for (Part &p : w->next->parts)
            if (w->yours.contains(block(p.rect.topLeft()))) p.painted = true;
    w->show(w->next);
    w->next.reset();
    return 1;
}

// 0 if nothing is shown, 1 if it is up to date, 2 if the drawing has changed since then
int kr_shown(void *document)
{
    Watch *w = watcher(document);
    return !w || !w->shown ? 0 : w->shown->old ? 2 : 1;
}

// for a look at the drawing as it was, now and with everything that is shown later
int kr_veil(void *document, int on)
{
    Watch *w = watcher(document);
    if (!w) return 0;
    w->veiled = on;
    if (!w->shown || w->shown->veiled == w->veiled) return bool(w->shown);
    w->shown->veiled = w->veiled;
    w->repaint();
    return 1;
}

int kr_hide(void *document)
{
    Watch *w = watcher(document);
    if (!w) return 0;
    w->next.reset();
    w->show(nullptr);
    return 1;
}
}
