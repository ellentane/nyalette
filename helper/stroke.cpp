// SPDX-License-Identifier: GPL-3.0-or-later
//
// Lines with pressure, drawn by Krita's own brushes on a hidden copy. Whatever you have switched on for your own
// brush, such as the eraser, mirroring or another blending mode, makes no difference and stays as it is.
//
// They look exactly like strokes of Krita, but they aren't any: Krita needs a while to begin and to end one, and
// a painting has thousands.
#include "nyalette.h"

#include <QFile>
#include <QThread>
#include <QtConcurrent>

#include <KisFakeRunnableStrokeJobsExecutor.h>
#include <KisGlobalResourcesInterface.h>
#include <KisPerStrokeRandomSource.h>
#include <KisResourceModel.h>
#include <KisResourceTypes.h>
#include <KisRunnableStrokeJobData.h>
#include <KoCanvasResourceProvider.h>
#include <KoColor.h>
#include <KoColorSpaceRegistry.h>
#include <KoCompositeOpRegistry.h>
#include <brushengine/kis_paint_information.h>
#include <brushengine/kis_paintop.h>
#include <brushengine/kis_paintop_preset.h>
#include <brushengine/kis_paintop_settings.h>
#include <kis_distance_information.h>
#include <kis_painter.h>
#include <kis_random_source.h>

namespace nyalette
{
struct Point { // as it comes from Python
    double x, y, pressure, ms;
    KisPaintInformation pen() const { return KisPaintInformation(QPointF(x, y), pressure, 0, 0, 0, 0, 1.0, ms, 0); }
};

struct Line {
    const Point *points;
    int count;
    KoColor colour;
    double size;
    KisPaintDeviceSP device; // what it is drawn on
    bool erases;
};

// The one that you may be painting with, together with everything you have changed about it.
static KisPaintOpPresetSP yours(const char *name)
{
    return KisGlobalResourcesInterface::instance()
        ->source<KisPaintOpPreset>(ResourceType::PaintOpPresets)
        .bestMatch("", "", QString::fromUtf8(name));
}

// The same brush as it was saved.
static KisPaintOpPresetSP brush(const char *name)
{
    static auto *known = new QHash<QPair<int, int>, KisPaintOpPresetSP>; // never freed, Krita ends before it would be
    KisPaintOpPresetSP found = yours(name);
    if (!found) return found;
    KisPaintOpPresetSP &saved = (*known)[{found->resourceId(), found->version()}];
    if (!saved) {
        saved = found->clone().dynamicCast<KisPaintOpPreset>();
        KisResourceModel(ResourceType::PaintOpPresets).reloadResource(saved);
    }
    return saved;
}

// how a line gets onto its layer
static QString onto(const Line &line, KisPaintOpSettingsSP settings)
{
    return line.erases ? COMPOSITE_ERASE : settings->effectivePaintOpCompositeOp();
}

// in the thread that calls it, all by itself
static void draw(Line &line, KisImageSP image, KisNodeSP layer, KisPaintOpPresetSP brush)
{
    KisFakeRunnableStrokeJobsExecutor here(KisFakeRunnableStrokeJobsExecutor::AllowBarrierJobs);
    KisPaintOpSettingsSP settings = brush->settings();
    KisPainter painter(line.device);
    painter.setRunnableStrokeJobsInterface(&here);
    painter.setPaintColor(line.colour);
    painter.setOpacityToUnit();
    painter.setCompositeOpId(settings->paintIncremental() ? onto(line, settings)
                                                          : settings->indirectPaintingCompositeOp());
    painter.setStrokeStyle(KisPainter::StrokeStyleBrush);
    painter.setFillStyle(KisPainter::FillStyleNone);
    painter.setPaintOpPreset(brush, layer, image);
    if (!painter.paintOp()) return;
    KisRandomSourceSP chance = new KisRandomSource();
    KisPerStrokeRandomSourceSP once = new KisPerStrokeRandomSource();
    const auto put = [&painter, &here](bool all) {
        for (bool more = true; more;) {
            QVector<KisRunnableStrokeJobData *> jobs;
            more = painter.paintOp()->doAsynchronousUpdate(jobs).second && all;
            static_cast<KisRunnableStrokeJobsInterface &>(here).addRunnableJobs(jobs);
        }
    };
    KisDistanceInformation way;
    for (int i = 1; i < line.count; i++) {
        KisPaintInformation from = line.points[i - 1].pen(), to = line.points[i].pen();
        for (KisPaintInformation *x : {&from, &to}) {
            x->setRandomSource(chance);
            x->setPerStrokeRandomSource(once);
        }
        painter.paintLine(from, to, &way);
        put(false);
    }
    put(true);
}

// Most brushes paint on a temporary layer first. Every line gets one of its own, so all cores can work at the same
// time. But only one thread ever touches the same layer: when several made its squares, about one stroke in 500 had
// a hole, also with Krita's own functions. Why isn't known.
static void draw(QVector<Line> &lines, KisImageSP image, KisNodeSP layer, KisPaintOpPresetSP brush)
{
    KisPaintDeviceSP target = layer->paintDevice();
    KisPaintOpSettingsSP settings = brush->settings();
    const bool single = lines.size() == 1;
    const auto sized = [brush, single](const Line &line) { // a brush of its own, if there are others beside it
        if (single) {
            brush->settings()->setPaintOpSize(line.size);
            return brush;
        }
        KisPaintOpPresetSP own = brush->clone().dynamicCast<KisPaintOpPreset>();
        own->settings()->setPaintOpSize(line.size);
        return own;
    };
    if (settings->paintIncremental()) { // these mix with what is below
        for (Line &line : lines) {
            line.device = target;
            draw(line, image, layer, sized(line));
        }
        layer->setDirty();
        return;
    }
    QVector<QRect> where;
    const int some = 4 * QThread::idealThreadCount();
    for (int i = 0; i < lines.size(); i += some) {
        const auto from = lines.begin() + i, to = lines.begin() + qMin(i + some, int(lines.size()));
        for (auto line = from; line != to; ++line) line->device = target->createCompositionSourceDevice();
        QtConcurrent::blockingMap(from, to, [=](Line &line) { draw(line, image, layer, sized(line)); });
        KisPainter painter(target);
        for (auto line = from; line != to; ++line) {
            const QRect r = line->device->extent();
            painter.setCompositeOpId(onto(*line, settings));
            painter.bitBlt(r.topLeft(), line->device, r);
            line->device = nullptr;
            where << r;
        }
    }
    layer->setDirty(where);
}
}

using namespace nyalette;

extern "C" {
// Is there a brush with this name?
int ny_brush(const char *name)
{
    return bool(yours(name));
}

// Draws lines on a layer of a hidden copy, one over the other. rgb: the colour of each, 0xrrggbb, or -1 for one that
// takes paint away. sizes: of the brush for each, in pixels, at full pressure. points: x, y, pressure from 0 to 1 and
// milliseconds of every point of all lines; counts: how many points each of the `lines` has. If there is a `file`, the
// part x, y, w, h of the layer goes into it afterwards, as ny_read would do it: somebody who looks at each stroke
// needn't ask a second time. Returns a job.
int ny_strokes(void *copy, const char *id, const char *name, double opacity, const int *rgb, const double *sizes,
               const double *points, const int *counts, int lines, int x, int y, int w, int h, const char *file)
{
    KisImageSP i = image(copy);
    KisNodeSP layer = *id ? node(copy, id) : KisNodeSP();
    KisPaintOpPresetSP found = brush(name);
    if (!i || !layer || !layer->inherits("KisPaintLayer") || !found || (*file && (w < 1 || h < 1))) return 0;
    static auto *own = new KoCanvasResourceProvider; // for good, because brushes keep a pointer to it
    KisPaintOpPresetSP mine = found->cloneWithResourcesSnapshot(KisGlobalResourcesInterface::instance(),
                                                                own->canvasResourcesInterface(), nullptr);
    mine->settings()->setPaintOpOpacity(opacity);

    int all = 0;
    for (int line = 0; line < lines; line++) all += counts[line];
    const auto *p = reinterpret_cast<const Point *>(points);
    const QVector<Point> way(p, p + all);
    const QVector<int> many(counts, counts + lines), colours(rgb, rgb + lines);
    const QVector<double> wide(sizes, sizes + lines);
    const QString path = QFile::decodeName(file);
    return alone(i, [=](QJsonObject &) {
        const KoColorSpace *space = KoColorSpaceRegistry::instance()->rgb8();
        QVector<Line> all;
        const Point *p = way.constData();
        for (int line = 0; line < many.size(); p += many[line++])
            if (many[line] > 1)
                all << Line{p,          many[line], KoColor(QColor(QRgb(colours[line])), space),
                            wide[line], nullptr,    colours[line] < 0};
        draw(all, i, layer, mine);
        layer->paintDevice()->purgeDefaultPixels(); // empty squares take no memory
        return path.isEmpty() || toFile(layer->paintDevice(), QRect(x, y, w, h), 1, path);
    });
}
}
