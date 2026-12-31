// SPDX-License-Identifier: GPL-3.0-or-later
//
// Shows over the canvas what the drawing would look like with an edit, also while the edit is still being made.
// Krita's canvas draws it itself, like its reference pictures, so it stays under the outline of the brush and moves
// with every turn and zoom. Only what really differs is drawn. Where you go on painting, it gives way at once.
#include "nyalette.h"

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
#include <KisProofingConfiguration.h>
#include <KisView.h>
#include <KoChannelInfo.h>
#include <KoColorConversionTransformation.h>
#include <KoColorModelStandardIds.h>
#include <KoColorSpace.h>
#include <KoColorSpaceRegistry.h>
#include <canvas/kis_canvas2.h>
#include <canvas/kis_canvas_decoration.h>
#include <canvas/kis_canvas_widget_base.h>
#include <canvas/kis_coordinates_converter.h>
#include <canvas/kis_display_color_converter.h>
#include <canvas/kis_display_filter.h>
#include <kis_config.h>
#include <kis_default_bounds.h>
#include <kis_group_layer.h>

namespace nyalette
{
constexpr int BLOCK = 4 * SQUARE; // a part of the preview has this many pixels in each direction
constexpr int SIZES = 5; // each part is kept whole, at a half, a quarter, ... for looking from further away
static const QString NAME = QStringLiteral("nyalette");

// What the filter of the docker "LUT Management" makes of n × n × n colours
static QVector<float> filtered(KisDisplayFilter *filter, int n)
{
    QVector<float> colours;
    for (int i = 0; i < n * n * n; i++)
        colours << i % n / (n - 1.f) << i / n % n / (n - 1.f) << i / n / n / (n - 1.f) << 1.f;
    filter->filter(reinterpret_cast<quint8 *>(colours.data()), n * n * n);
    return colours;
}

const int FINE = 52, STEP = 255 / (FINE - 1);

// What the canvas makes of the colours, so that the preview fits: the profile of your screen, and what you have set
// yourself. Krita's plain canvas can't show how it would look in print.
struct Look {
    KisDisplayConfig screen;
    bool printed = false, unmanaged = false; // the filter wants the colours as they are in the drawing
    KisProofingConfiguration print;
    QBitArray channels;   // those you want to see, or empty
    QByteArray few;       // colours from the filter, to notice a change. As bytes, because some may be no number
    QVector<float> many;  // and to do the same as the filter

    Look() = default;
    explicit Look(KisView *view, bool toUse = false)
    {
        KisCanvas2 *canvas = view->canvasBase();
        screen = canvas->displayColorConverter()->multiSurfaceDisplayConfig().canvasDisplayConfig();
        const KisProofingConfigurationSP p = canvas->proofingConfiguration();
        printed = canvas->canvasIsOpenGL() && p
            && p->displayFlags.testFlag(KoColorConversionTransformation::SoftProofing);
        if (printed) print = *p;
        const KisImageSP image = view->image().toStrongRef();
        // only here, because you can change the filter while the threads are at work
        if (const QSharedPointer<KisDisplayFilter> filter = canvas->displayFilter()) {
            unmanaged = !filter->useInternalColorManagement();
            const QVector<float> colours = filtered(filter.data(), 4);
            few = QByteArray(reinterpret_cast<const char *>(colours.data()), colours.size() * sizeof(float));
            if (toUse) many = filtered(filter.data(), FINE);
            return;
        }
        const QBitArray chosen = image->rootLayer()->channelFlags();
        const QList<KoChannelInfo *> all = image->colorSpace()->channels();
        if (chosen.size() == all.size())
            for (int i = 0; i < all.size(); i++)
                if (!chosen.testBit(i) && all[i]->channelType() == KoChannelInfo::COLOR) channels = chosen;
    }
    bool operator==(const Look &o) const
    {
        return screen == o.screen && printed == o.printed && (!printed || print == o.print)
            && unmanaged == o.unmanaged && channels == o.channels && few == o.few;
    }
};

// Pixels on their way to the screen, in the same steps as in Krita's KisOpenGLUpdateInfoBuilder and KisImagePyramid
struct Pixels {
    const KoColorSpace *space;
    int count;
    QByteArray bytes;

    Pixels(KisPaintDeviceSP from, const QRect &r)
        : space(from->colorSpace()), count(r.width() * r.height()), bytes(count * space->pixelSize(), 0)
    {
        from->readBytes(data(), r);
    }
    quint8 *data() { return reinterpret_cast<quint8 *>(bytes.data()); }
    void become(const KoColorSpace *next, const std::function<void(const quint8 *, quint8 *)> &convert)
    {
        QByteArray result(count * next->pixelSize(), 0);
        convert(data(), reinterpret_cast<quint8 *>(result.data()));
        bytes.swap(result);
        space = next;
    }
    void only(const QBitArray &channels)
    {
        const KoColorSpace *own = space;
        const bool one = channels.count(true) - channels.testBit(own->alphaPos()) == 1;
        const bool grey = one && !KisConfig(true).showSingleChannelAsColor();
        int first = 0;
        while (grey && (first == int(own->alphaPos()) || !channels.testBit(first))) first++;
        become(own, [&](const quint8 *a, quint8 *b) {
            if (grey)
                own->convertChannelToVisualRepresentation(a, b, count, first);
            else
                own->convertChannelToVisualRepresentation(a, b, count, channels);
        });
    }
    void print(const KoColorSpace *next, const Look &look)
    {
        KisProofingConfiguration how = look.print;
        const KoColorSpace *own = space, *paper = KoColorSpaceRegistry::instance()->colorSpace(
            how.proofingModel, how.proofingDepth, how.proofingProfile);
        KoColor warning = how.warningColor.convertedTo(next);
        const std::unique_ptr<KoColorConversionTransformation> way(own->createProofingTransform(
            next, paper, how.conversionIntent, how.determineDisplayIntent(look.screen.intent),
            how.useBlackPointCompensationFirstTransform, warning.data(),
            how.determineDisplayFlags(look.screen.conversionFlags)));
        become(next, [&](const quint8 *a, quint8 *b) { own->proofPixelsTo(a, b, count, way.get()); });
    }
    void filter(const QVector<float> &colours) // from the eight nearest ones
    {
        quint8 *p = data();
        for (int i = 0; i < count; i++, p += 4) {
            const quint8 rgb[] = {p[2], p[1], p[0]};
            float sum[] = {0, 0, 0};
            for (int corner = 0; corner < 8; corner++) {
                float share = 1;
                int at = 0;
                for (int c = 2; c >= 0; c--) {
                    const int low = qMin(rgb[c] / STEP, FINE - 2), up = corner >> c & 1;
                    const float beyond = float(rgb[c]) / STEP - low;
                    share *= up ? beyond : 1 - beyond;
                    at = at * FINE + low + up;
                }
                for (int c = 0; c < 3; c++) sum[c] += share * colours[4 * at + c];
            }
            for (int c = 0; c < 3; c++) p[2 - c] = quint8(qRound(255 * qBound(0.f, sum[c], 1.f)));
        }
    }
};

static QImage onScreen(KisPaintDeviceSP from, const QRect &r, const Look &look)
{
    const KisDisplayConfig &s = look.screen;
    if (!look.printed && look.many.isEmpty() && look.channels.isEmpty())
        return from->convertToQImage(s.profile, r.x(), r.y(), r.width(), r.height(), s.intent, s.conversionFlags);

    Pixels p(from, r);
    const KoColorSpace *own = p.space, *screen = KoColorSpaceRegistry::instance()->colorSpace(
        RGBAColorModelID.id(), Integer8BitsColorDepthID.id(),
        look.unmanaged && own->colorModelId() == RGBAColorModelID ? own->profile() : s.profile);
    if (!look.channels.isEmpty()) p.only(look.channels);
    if (look.printed)
        p.print(screen, look);
    else
        p.become(screen, [&](const quint8 *a, quint8 *b) {
            own->convertPixelsTo(a, b, screen, p.count, s.intent, s.conversionFlags);
        });
    if (!look.many.isEmpty()) p.filter(look.many);
    return QImage(p.data(), r.width(), r.height(), 4 * r.width(), QImage::Format_ARGB32).copy();
}

struct Part {
    QRect rect;            // where it is in the picture
    QVector<QImage> sizes;
    bool clear = false;    // something shines through, so Krita's chequered pattern has to be under it
    bool painted = false;  // you have painted here since then
};

struct Picture {
    QVector<Part> parts;
    Look look;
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
    QSet<QPoint> yours; // blocks in which something has changed since ny_watch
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

static void fill(Part &p, KisPaintDeviceSP from, const Look &look)
{
    QImage im = onScreen(from, p.rect, look).convertToFormat(QImage::Format_ARGB32_Premultiplied);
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

using namespace nyalette;

extern "C" {
// How often has the finished picture changed since Nyalette looks at this drawing? -1 if it was closed.
// Asked while the drawing is locked, it tells later whether a copy is still up to date.
int ny_updates(void *document)
{
    Watch *w = watcher(document);
    return w ? w->updates.load() : -1;
}

// From now on, what you paint counts as done in the meantime. Returns the same as ny_updates.
int ny_watch(void *document)
{
    Watch *w = watcher(document);
    if (w) w->yours.clear();
    return ny_updates(document);
}

// Prepares what to show over `document`: where the finished pictures of `now` and `after` differ. Both have to be
// at rest. growing: `after` isn't finished yet. Then only what is new since the last time is prepared, and nothing
// where you have painted in the meantime. Returns a job. Report: {"rects": [[x, y, w, h], ...]}
int ny_compare(void *document, void *now, void *after, int growing)
{
    Watch *w = watcher(document);
    KisImageSP a = image(now), b = image(after);
    if (!w || !a || !b) return 0;
    KisView *v = view(KisImageSP(w->image));
    if (!v) return 0;
    PictureSP picture = std::make_shared<Picture>();
    picture->look = Look(v, true);
    KisConfig settings(true);
    picture->pattern = QBrush(KisCanvasWidgetBase::createCheckersImage());
    picture->scrolls = settings.scrollCheckers();
    picture->growing = growing;
    picture->of = new KisPaintDevice(*b->projection()); // shares its pixels; painting can go on meanwhile
    picture->of->setDefaultBounds(new KisDefaultBounds()); // and it outlives the hidden copy
    w->next = picture;
    const bool more = growing && w->shown && w->shown->look == picture->look;
    const PictureSP last = more ? w->shown : std::make_shared<Picture>();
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
        QtConcurrent::blockingMap(picture->parts, [picture](Part &p) {
            if (p.sizes.isEmpty()) fill(p, picture->of, picture->look);
        });
        report["rects"] = rects;
        return true;
    });
}

// Shows it, in all windows of the drawing. 0 if the drawing has changed since `updates`: then it has to be
// prepared again.
int ny_show(void *document, int updates)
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

// 0 if nothing is shown, 1 if it is up to date, 2 if the drawing or the look of your canvas has changed since then
int ny_shown(void *document)
{
    Watch *w = watcher(document);
    if (!w || !w->shown) return 0;
    KisView *v = view(KisImageSP(w->image));
    return w->shown->old || (v && !(Look(v) == w->shown->look)) ? 2 : 1;
}

// for a look at the drawing as it was, now and with everything that is shown later
int ny_veil(void *document, int on)
{
    Watch *w = watcher(document);
    if (!w) return 0;
    w->veiled = on;
    if (!w->shown || w->shown->veiled == w->veiled) return bool(w->shown);
    w->shown->veiled = w->veiled;
    w->repaint();
    return 1;
}

int ny_hide(void *document)
{
    Watch *w = watcher(document);
    if (!w) return 0;
    w->next.reset();
    w->show(nullptr);
    return 1;
}
}
