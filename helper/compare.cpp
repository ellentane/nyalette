// SPDX-License-Identifier: GPL-3.0-or-later
#include "kriter.h"

#include <QJsonArray>

#include <KoColorSpace.h>
#include <kis_datamanager.h>
#include <tiles3/kis_tile_data_store.h>

#include <cstring>

namespace kriter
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

using namespace kriter;

extern "C" {
// Do both have the same size and colours, so that an edit of one fits the other?
int kr_fits(void *a, void *b)
{
    KisImageSP p = image(a), q = image(b);
    return p && q && p->bounds() == q->bounds() && *p->colorSpace() == *q->colorSpace();
}

// How many squares of pixels does all of Krita hold? If copies were not let go, this would grow.
int kr_squares()
{
    return KisTileDataStore::instance()->numTilesInMemory();
}

// Which parts of a layer differ between two copies? Returns a job, or 0 if one of them has no such layer.
// Report: {"moved": the whole layer was moved, "rects": [[x, y, w, h], ...]}
int kr_changed(void *a, void *b, const char *id)
{
    KisPaintDeviceSP p = device(a, id), q = device(b, id);
    if (!p || !q) return 0;
    return background([p, q](QJsonObject &report) {
        const QPoint origin(p->x(), p->y());
        const bool moved = origin != QPoint(q->x(), q->y());
        QJsonArray rects;
        if (!moved) {
            for (const QRect &r : rectangles(differing(p, q), origin))
                rects << QJsonArray{r.x(), r.y(), r.width(), r.height()};
        }
        report["moved"] = moved;
        report["rects"] = rects;
        return true;
    });
}
}
