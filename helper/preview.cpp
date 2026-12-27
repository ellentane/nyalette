// SPDX-License-Identifier: GPL-3.0-or-later
//
// Shows over the canvas what the drawing would look like with an edit. Krita's canvas draws it itself, like its
// reference pictures, so it stays under the outline of the brush and moves with every turn and zoom. Only what
// really differs is drawn. Where you go on painting, it gives way at once.
#include "kriter.h"

#include <QHash>
#include <QJsonArray>
#include <QMap>
#include <QPainter>
#include <QPointer>
#include <QtConcurrent>

#include <KisDisplayConfig.h>
#include <KisPart.h>
#include <KisView.h>
#include <canvas/kis_canvas2.h>
#include <canvas/kis_canvas_decoration.h>
#include <canvas/kis_canvas_widget_base.h>
#include <canvas/kis_coordinates_converter.h>
#include <canvas/kis_display_color_converter.h>
#include <kis_config.h>

namespace kriter
{
constexpr int BLOCK = 4; // squares of Krita, in each direction, that become one part of the preview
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
    QBrush pattern;
    bool scrolls = false; // the pattern moves with the picture, instead of standing still
    bool veiled = false;  // while you look at the drawing as it was
    bool old = false;     // the drawing has changed since then
};
using PictureSP = std::shared_ptr<Picture>;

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
    PictureSP next, shown;
};

static Watch *watcher(void *document)
{
    static QHash<KisImage *, Watch *> all;
    KisImageSP i = image(document);
    if (!i) return nullptr;
    for (auto w = all.begin(); w != all.end();) { // drawings that were closed
        if (w.value()->image) {
            ++w;
        } else {
            delete w.value();
            w = all.erase(w);
        }
    }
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

// Prepares what to show over `document`: where the finished pictures of `now` and `after` differ. Returns a job.
// Report: {"rects": [[x, y, w, h], ...]}
int kr_compare(void *document, void *now, void *after)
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
    w->next = picture;
    return background([a, b, picture, screen](QJsonObject &report) {
        QMap<QPair<int, int>, QRect> blocks;
        for (const QPoint &s : differing(a->projection(), b->projection())) {
            const QRect r = QRect(s * SQUARE, QSize(SQUARE, SQUARE)) & b->bounds();
            if (!r.isEmpty()) blocks[{r.y() / (SQUARE * BLOCK), r.x() / (SQUARE * BLOCK)}] |= r;
        }
        QJsonArray rects;
        for (const QRect &r : blocks) {
            Part p;
            p.rect = r;
            picture->parts << p;
            rects << QJsonArray{r.x(), r.y(), r.width(), r.height()};
        }
        QtConcurrent::blockingMap(picture->parts, [b, screen](Part &p) { fill(p, b->projection(), screen); });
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
    w->next->veiled = w->shown && w->shown->veiled; // you may be holding the button right now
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

// for a look at the drawing as it was
int kr_veil(void *document, int on)
{
    Watch *w = watcher(document);
    if (!w || !w->shown) return 0;
    if (w->shown->veiled == bool(on)) return 1;
    w->shown->veiled = on;
    w->repaint();
    return 1;
}

int kr_hide(void *document)
{
    Watch *w = watcher(document);
    if (w) w->show(nullptr);
    return bool(w);
}
}
