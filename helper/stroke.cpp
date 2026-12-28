// SPDX-License-Identifier: GPL-3.0-or-later
//
// Lines with pressure, drawn by Krita's own brushes on a hidden copy. They have settings of their own: whatever
// you have switched on for your brush, such as the eraser or mirroring, makes no difference and stays as it is.
#include "kriter.h"

#include <QLineF>
#include <QSet>
#include <QtMath>

#include <KisAsynchronousStrokeUpdateHelper.h>
#include <KisGlobalResourcesInterface.h>
#include <KisResourceTypes.h>
#include <KisRunnableStrokeJobData.h>
#include <KoCanvasResourceProvider.h>
#include <KoCanvasResourcesIds.h>
#include <KoColor.h>
#include <KoColorSpaceRegistry.h>
#include <brushengine/kis_paint_information.h>
#include <brushengine/kis_paintop_preset.h>
#include <brushengine/kis_paintop_settings.h>
#include <kis_datamanager.h>
#include <kis_indirect_painting_support.h>
#include <kis_painter.h>
#include <kis_resources_snapshot.h>
#include <strokes/KisFreehandStrokeInfo.h>
#include <strokes/freehand_stroke.h>

namespace kriter
{
struct Point { // as it comes from Python
    double x, y, pressure, ms;
    QPointF place() const { return QPointF(x, y); }
    KisPaintInformation pen() const { return KisPaintInformation(place(), pressure, 0, 0, 0, 0, 1.0, ms, 0); }
};

static KisPaintOpPresetSP brush(const char *name)
{
    return KisGlobalResourcesInterface::instance()
        ->source<KisPaintOpPreset>(ResourceType::PaintOpPresets)
        .bestMatch("", "", QString::fromUtf8(name));
}

// Most brushes paint on a temporary layer, with several threads, and Krita merges it at the end. About one line
// in 500 lost whole squares there, also with Krita's own functions. Not one of 13,580 did after a single thread
// had made all the squares first. Why they get lost isn't known.
static void makeSquares(KisPaintDeviceSP device, const QVector<QPointF> &way, double reach)
{
    KisDataManagerSP squares = device->dataManager();
    QSet<QPoint> made;
    for (int i = 1; i < way.size(); i++) {
        const QPointF from = way[i - 1], step = way[i] - from;
        const int steps = qMax(1, qCeil(QLineF(QPointF(), step).length() / (SQUARE / 2)));
        for (int j = 0; j <= steps; j++) {
            const QPointF at = from + step * j / steps - QPointF(device->x(), device->y());
            for (int row = qFloor(at.y() - reach) >> 6; row <= qFloor(at.y() + reach) >> 6; row++) {
                for (int column = qFloor(at.x() - reach) >> 6; column <= qFloor(at.x() + reach) >> 6; column++) {
                    if (made.contains(QPoint(column, row))) continue;
                    made.insert(QPoint(column, row));
                    squares->getTile(column, row, true);
                }
            }
        }
    }
}

static void draw(KisImageSP image, KisNodeSP layer, KisResourcesSnapshotSP settings, const Point *p, int n, double size)
{
    KisStrokeId line = image->startStroke(
        new FreehandStrokeStrategy(settings, new KisFreehandStrokeInfo(), kundo2_noi18n(QStringLiteral("Kriter"))));
    QVector<QPointF> way;
    for (int i = 0; i < n; i++) way << p[i].place();
    const auto prepare = [layer, way, size]() mutable {
        auto *support = dynamic_cast<KisIndirectPaintingSupport *>(layer.data());
        const bool temporary = support && support->hasTemporaryTarget();
        makeSquares(temporary ? support->temporaryTarget() : layer->paintDevice(), way, size + 16);
    };
    image->addJob(line, new KisRunnableStrokeJobData(prepare, KisStrokeJobData::BARRIER));
    for (int i = 1; i < n; i++)
        image->addJob(line, new FreehandStrokeStrategy::Data(0, p[i - 1].pen(), p[i].pen()));
    image->addJob(line, new KisAsynchronousStrokeUpdateHelper::UpdateData(true));
    image->endStroke(line);
}
}

using namespace kriter;

extern "C" {
// Is there a brush with this name?
int kr_brush(const char *name)
{
    return bool(brush(name));
}

// Draws lines on a layer of a hidden copy, one after the other. points: x, y, pressure from 0 to 1 and
// milliseconds of every point of all lines; counts: how many points each of the `lines` has. size: in pixels, at
// full pressure. rgb: 0xrrggbb. Returns a job.
int kr_strokes(void *copy, const char *id, const char *name, double size, double opacity, int rgb,
               const double *points, const int *counts, int lines)
{
    KisImageSP i = image(copy);
    KisNodeSP layer = *id ? node(copy, id) : KisNodeSP();
    KisPaintOpPresetSP found = brush(name);
    if (!i || !layer || !layer->inherits("KisPaintLayer") || !found) return 0;
    KisPaintOpPresetSP mine = found->clone().dynamicCast<KisPaintOpPreset>();
    mine->settings()->setPaintOpSize(size);
    mine->settings()->setPaintOpOpacity(opacity);
    mine->settings()->setEraserMode(false);

    using namespace KoCanvasResource;
    static auto *own = new KoCanvasResourceProvider; // for good, because brushes keep a pointer to it
    const KoColor colour(QColor(QRgb(rgb)), KoColorSpaceRegistry::instance()->rgb8());
    own->setResource(ForegroundColor, QVariant::fromValue(colour));
    own->setResource(CurrentPaintOpPreset, QVariant::fromValue(mine));
    own->setResource(CurrentEffectiveCompositeOp, mine->settings()->effectivePaintOpCompositeOp());
    own->setResource(Opacity, 1.0);
    own->setResource(EffectiveZoom, 1.0);
    for (int off : {int(MirrorHorizontal), int(MirrorVertical), int(EraserMode), int(GlobalAlphaLock),
                    int(EffectiveLodAvailability)})
        own->setResource(off, false);

    const auto *p = reinterpret_cast<const Point *>(points);
    for (int line = 0; line < lines; p += counts[line++]) {
        if (counts[line] < 2) continue;
        KisResourcesSnapshotSP settings = new KisResourcesSnapshot(i, layer, own);
        settings->setStrokeStyle(KisPainter::StrokeStyleBrush);
        settings->setFillStyle(KisPainter::FillStyleNone);
        settings->setSelectionOverride(KisSelectionSP()); // what you have selected doesn't cut an edit
        draw(i, layer, settings, p, counts[line], size);
    }
    // only when they are finished it is this job's turn
    return alone(i, [layer](QJsonObject &) {
        layer->paintDevice()->purgeDefaultPixels(); // empty squares take no memory
        return true;
    });
}
}
