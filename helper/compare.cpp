// SPDX-License-Identifier: GPL-3.0-or-later
#include "nyalette.h"

#include <QJsonArray>
#include <QUuid>

#include <KoColorSpace.h>
#include <kis_datamanager.h>
#include <kis_image_animation_interface.h>
#include <kis_layer_utils.h>
#include <kis_time_span.h>
#include <tiles3/kis_tile_data_store.h>

#include <cstring>

namespace nyalette
{
static bool sameContent(KisTileSP a, KisTileSP b, int bytes)
{
    a->lockForRead();
    b->lockForRead();
    const bool same = !memcmp(a->data(), b->data(), bytes);
    b->unlockForRead();
    a->unlockForRead();
    return same;
}

QVector<QPoint> differing(KisPaintDeviceSP a, KisPaintDeviceSP b)
{
    QVector<QPoint> found;
    KisDataManagerSP p = a->dataManager(), q = b->dataManager();
    const QRect all = p->extent() | q->extent();
    if (all.isEmpty()) return found;
    const int bytes = SQUARE * SQUARE * a->pixelSize();
    for (int row = all.top() >> 6; row <= all.bottom() >> 6; row++) {
        for (int column = all.left() >> 6; column <= all.right() >> 6; column++) {
            bool inA, inB;
            KisTileSP s = p->getReadOnlyTileLazy(column, row, inA);
            KisTileSP t = q->getReadOnlyTileLazy(column, row, inB);
            if (!inA && !inB) continue;
            if (s->tileData() != t->tileData() && !sameContent(s, t, bytes)) found << QPoint(column, row);
        }
    }
    return found;
}

QVector<QRect> rectangles(const QVector<QPoint> &squares, QPoint origin)
{
    QVector<QRect> rows;
    for (const QPoint &s : squares) { // they come row by row
        const QRect r(s * SQUARE, QSize(SQUARE, SQUARE));
        if (!rows.isEmpty() && rows.last().top() == r.top() && rows.last().right() + 1 == r.left())
            rows.last() |= r;
        else
            rows << r;
    }
    QVector<QRect> found;
    for (const QRect &r : rows) {
        bool grown = false;
        for (QRect &f : found) {
            if (f.bottom() + 1 == r.top() && f.left() == r.left() && f.width() == r.width()) {
                f |= r;
                grown = true;
                break;
            }
        }
        if (!grown) found << r;
    }
    for (QRect &f : found) f.translate(origin);
    return found;
}
}

using namespace nyalette;

extern "C" {
// Do both have the same size and colours, so that an edit of one fits the other?
int ny_fits(void *a, void *b)
{
    KisImageSP p = image(a), q = image(b);
    return p && q && p->bounds() == q->bounds() && *p->colorSpace() == *q->colorSpace();
}

// Is the drawing at the same place of its animation as this copy of it? Every frame has pixels of its own. If there
// is no other one in between, all layers look the same there, so that is as good.
int ny_here(void *document, void *copy)
{
    KisImageSP d = image(document), c = image(copy);
    if (!d || !c) return 1;
    const int is = d->animationInterface()->currentUITime(), was = c->animationInterface()->currentUITime();
    bool same = true;
    if (is != was)
        KisLayerUtils::recursiveApplyNodes(d->root(), [&](KisNodeSP n) {
            same = same && KisTimeSpan::calculateNodeIdenticalFrames(n.data(), is).contains(was);
        });
    return same;
}

// How many squares of pixels does all of Krita hold? If copies were not let go, this would grow.
int ny_squares()
{
    return KisTileDataStore::instance()->numTilesInMemory();
}

// Which parts of which layers has an edit changed? A new layer counts from the first pixel. Returns a job.
// Report: {"layers": {id: [[x, y, w, h], ...]}}, only those where something differs
int ny_changed(void *start, void *work)
{
    KisImageSP s = image(start), w = image(work);
    if (!s || !w) return 0;
    return background([s, w](QJsonObject &report) {
        QJsonObject layers;
        KisLayerUtils::recursiveApplyNodes(w->root(), [&](KisNodeSP n) {
            KisPaintDeviceSP mine = n->paintDevice();
            if (!mine || !n->inherits("KisPaintLayer")) return;
            KisNodeSP was = KisLayerUtils::findNodeByUuid(s->root(), n->uuid());
            KisPaintDeviceSP before = was ? was->paintDevice() : new KisPaintDevice(mine->colorSpace());
            if (!was) before->moveTo(mine->x(), mine->y());
            QJsonArray rects;
            for (const QRect &r : rectangles(differing(before, mine), QPoint(mine->x(), mine->y())))
                rects << QJsonArray{r.x(), r.y(), r.width(), r.height()};
            if (!rects.isEmpty()) layers[n->uuid().toString()] = rects;
        });
        report["layers"] = layers;
        return true;
    });
}
}
