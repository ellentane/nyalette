// SPDX-License-Identifier: GPL-3.0-or-later
//
// What the worker may do to a hidden copy. Pixels travel in files: raw, 8 bit, red green blue alpha, row by row.
#include "nyalette.h"

#include <QFile>
#include <QJsonArray>
#include <QUuid>

#include <KoColorModelStandardIds.h>
#include <KoColorSpace.h>
#include <commands/kis_image_layer_move_command.h>
#include <commands/kis_node_opacity_command.h>
#include <commands/kis_node_property_list_command.h>
#include <kis_layer_properties_icons.h>
#include <kis_layer_utils.h>
#include <kis_paint_layer.h>
#include <kundo2command.h>

namespace nyalette
{
static bool plainColours(KisPaintDeviceSP d)
{
    return d && d->colorSpace()->colorModelId() == RGBAColorModelID
        && d->colorSpace()->colorDepthId() == Integer8BitsColorDepthID;
}

// Krita keeps blue first
static void swapRedAndBlue(quint8 *p, qint64 pixels)
{
    for (const quint8 *end = p + 4 * pixels; p < end; p += 4) std::swap(p[0], p[2]);
}

// Every step x step pixels become one: their average, in which see-through pixels count for less.
static void shrink(const quint8 *in, int w, int lines, int step, quint8 *out)
{
    for (int x = 0; x < w; x += step, out += 4) {
        const int columns = qMin(step, w - x);
        quint32 sum[4] = {0, 0, 0, 0};
        for (int row = 0; row < lines; row++) {
            const quint8 *p = in + 4 * (qint64(row) * w + x);
            for (int i = 0; i < columns; i++, p += 4) {
                for (int c = 0; c < 3; c++) sum[c] += p[c] * p[3];
                sum[3] += p[3];
            }
        }
        const quint32 n = lines * columns, a = sum[3];
        for (int c = 0; c < 3; c++) out[c] = a ? (sum[c] + a / 2) / a : 0;
        out[3] = (a + n - 1) / n; // rounded up, so that even the faintest line stays visible
    }
}

bool toFile(KisPaintDeviceSP from, QRect part, int step, const QString &path)
{
    QFile f(path);
    if (!f.open(QIODevice::WriteOnly)) return false;
    const int w = part.width(), h = part.height(), lines = step == 1 ? 128 : step, columns = (w + step - 1) / step;
    QByteArray band(qint64(lines) * w * 4, Qt::Uninitialized), small(columns * 4, Qt::Uninitialized);
    auto *in = reinterpret_cast<quint8 *>(band.data());
    auto *out = reinterpret_cast<quint8 *>(small.data());
    for (int row = 0; row < h; row += lines) {
        const int n = qMin(lines, h - row);
        from->readBytes(in, part.x(), part.y() + row, w, n);
        if (step == 1)
            swapRedAndBlue(in, qint64(n) * w);
        else {
            shrink(in, w, n, step, out);
            swapRedAndBlue(out, columns);
        }
        const qint64 size = step == 1 ? qint64(n) * w * 4 : columns * 4;
        if (f.write(step == 1 ? band.constData() : small.constData(), size) != size) return false;
    }
    return f.flush();
}

// Krita's commands do the work here without an undo history
static void once(KUndo2Command *command)
{
    command->redo();
    delete command;
}

// Where a layer goes: right above another one, or to the bottom of a group or of everything
struct Place {
    KisNodeSP group, above;
    Place(void *copy, const char *over, const char *into)
    {
        KisImageSP i = image(copy);
        KisNodeSP a = *over ? node(copy, over) : KisNodeSP();
        if (!i || (*over && !a)) return;
        KisNodeSP g = *into ? node(copy, into) : a ? a->parent() : i->root();
        if (!g || !g->inherits("KisGroupLayer") || (a && a->parent() != g)) return;
        group = g;
        above = a;
    }
    bool isIn(KisNodeSP n) const
    {
        for (KisNodeSP p = group; p; p = p->parent())
            if (p == n) return true;
        return false;
    }
};

}

using namespace nyalette;

extern "C" {
// All layers and masks of a copy, from the bottom to the top, each before what is in it. Returns a job.
// Report: {"layers": [{"id", "name", "type", "depth", "visible", "locked", "opacity", "blend", "bounds", "plain",
//                      "fresh", "clipped"}]}
// visible: also everything it is in. bounds: what is painted on it. plain: its pixels can be read and written.
// fresh: it wasn't there at the start. clipped: it inherits the alpha of what lies below it.
int ny_layers(void *start, void *copy)
{
    KisImageSP s = image(start), i = image(copy);
    if (!s || !i) return 0;
    return background([s, i](QJsonObject &report) {
        QJsonArray rows;
        std::function<void(KisNodeSP, int, bool)> walk = [&](KisNodeSP parent, int depth, bool seen) {
            for (KisNodeSP n = parent->firstChild(); n; n = n->nextSibling()) {
                // Krita's own: guides and reference pictures, and the selection as a mask of everything
                if (n->isFakeNode() || (depth == 1 && n->inherits("KisSelectionMask"))) continue;
                const bool visible = seen && n->visible(false);
                const QRect b = n->exactBounds();
                const auto *layer = qobject_cast<const KisLayer *>(n.data());
                rows << QJsonObject{{"id", n->uuid().toString()},
                                    {"name", n->name()},
                                    {"type", QString::fromLatin1(n->metaObject()->className())},
                                    {"depth", depth},
                                    {"visible", visible},
                                    {"locked", n->userLocked()},
                                    {"opacity", n->opacity()},
                                    {"blend", n->compositeOpId()},
                                    {"bounds", QJsonArray{b.x(), b.y(), b.width(), b.height()}},
                                    {"plain", n->inherits("KisPaintLayer") && plainColours(n->paintDevice())},
                                    {"fresh", !KisLayerUtils::findNodeByUuid(s->root(), n->uuid())},
                                    {"clipped", layer && layer->alphaChannelDisabled()}};
                walk(n, depth + 1, visible);
            }
        };
        walk(i->root(), 1, true);
        report["layers"] = rows;
        return true;
    });
}

// Can pixels of this layer be read and written here?
int ny_plain(void *copy, const char *id)
{
    return plainColours(device(copy, id));
}

// Writes a part of a layer, or of the finished picture if id is empty, into a file. Returns a job.
int ny_read(void *copy, const char *id, int x, int y, int w, int h, int step, const char *file)
{
    KisPaintDeviceSP d = device(copy, id);
    if (!plainColours(d) || w < 1 || h < 1 || step < 1) return 0;
    const QString path = QFile::decodeName(file);
    return background([=](QJsonObject &) { return toFile(d, QRect(x, y, w, h), step, path); });
}

// Replaces a part of a layer by the pixels in a file. Returns a job.
int ny_write(void *copy, const char *id, int x, int y, int w, int h, const char *file)
{
    KisImageSP i = image(copy);
    KisNodeSP n = *id ? node(copy, id) : KisNodeSP();
    if (!i || !n || !plainColours(n->paintDevice()) || w < 1 || h < 1) return 0;
    const QString path = QFile::decodeName(file);
    return alone(i, [=](QJsonObject &) mutable {
        QFile f(path);
        if (!f.open(QIODevice::ReadOnly)) return false;
        QByteArray pixels = f.readAll();
        if (pixels.size() != qint64(w) * h * 4) return false;
        auto *p = reinterpret_cast<quint8 *>(pixels.data());
        swapRedAndBlue(p, qint64(w) * h);
        n->paintDevice()->writeBytes(p, x, y, w, h);
        n->paintDevice()->purgeDefaultPixels(); // empty squares take no memory
        n->setDirty(QRect(x, y, w, h));
        return true;
    });
}

// A new, empty paint layer right above another one. Without one, at the bottom of a group, or of everything if
// that is empty, too. Its id is written to `id`, which needs 64 bytes. Returns a job.
int ny_add(void *copy, const char *name, const char *above, const char *into, char *id)
{
    KisImageSP i = image(copy);
    const Place place(copy, above, into);
    if (!place.group) return 0;
    KisNodeSP layer(new KisPaintLayer(i, QString::fromUtf8(name), OPACITY_OPAQUE_U8));
    qstrncpy(id, layer->uuid().toString().toLatin1().constData(), 64);
    return alone(i, [=](QJsonObject &) {
        once(addLayer(i, layer, place.group, place.above));
        return true;
    });
}

// Puts a layer somewhere else; where, is said in the same way. Returns a job.
int ny_put(void *copy, const char *id, const char *above, const char *into)
{
    KisImageSP i = image(copy);
    KisNodeSP n = node(copy, id);
    const Place place(copy, above, into);
    if (!n || n->inherits("KisMask") || !place.group || n == place.above || place.isIn(n)) return 0;
    return alone(i, [=](QJsonObject &) {
        once(new KisImageLayerMoveCommand(i, n, place.group, place.above, true));
        return true;
    });
}

// Settings of a layer. No name and -1 leave them as they are. Returns a job.
int ny_set(void *copy, const char *id, const char *name, int opacity, int visible, int locked)
{
    KisImageSP i = image(copy);
    KisNodeSP n = node(copy, id);
    if (!i || !n) return 0;
    const QString called = name ? QString::fromUtf8(name) : n->name();
    return alone(i, [=](QJsonObject &) mutable {
        n->setName(called);
        if (opacity >= 0) once(setting(n, new KisNodeOpacityCommand(n, quint8(qMin(opacity, 255)))));
        KisBaseNode::PropertyList p = n->sectionModelProperties();
        if (visible >= 0) KisLayerPropertiesIcons::setNodeProperty(&p, KisLayerPropertiesIcons::visible, bool(visible));
        if (locked >= 0) KisLayerPropertiesIcons::setNodeProperty(&p, KisLayerPropertiesIcons::locked, bool(locked));
        once(setting(n, new KisNodePropertyListCommand(n, p)));
        return true;
    });
}
}
