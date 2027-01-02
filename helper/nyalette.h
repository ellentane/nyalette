// SPDX-License-Identifier: GPL-3.0-or-later
//
// Nyalette's helper does what Krita's Python interface can't: compare two copies of a drawing, hand a whole
// edit over as one undo step, and draw strokes with pressure. Python loads it as a plain library.
//
// Every ny_ function is called in Krita's main thread and returns at once. What takes longer runs in the
// background; it returns a number, and ny_job() tells when it is done.
#pragma once

#include <QByteArray>
#include <QJsonObject>
#include <QPoint>
#include <QPointer>
#include <QRect>
#include <QVector>

#include <atomic>
#include <functional>
#include <future>
#include <memory>

#include <kis_image.h>
#include <kis_node.h>
#include <kis_paint_device.h>

class KUndo2Command;
class KUndo2QStack;
class KisDocument;
class KisView;

namespace nyalette
{
// The argument is a Document of Krita's Python interface. An empty id means the finished picture.
QPointer<KisDocument> document(void *of);
KisImageSP image(void *of);
KisNodeSP node(void *of, const char *id);
KisPaintDeviceSP device(void *of, const char *id);
KUndo2QStack *undoStack(void *of);
// a window with this picture, the one in front if it is there several times
KisView *view(KisImageSP image);

// Krita keeps pixels in squares of 64 x 64, and copies of a layer share every square that nobody has changed.
constexpr int SQUARE = 64;

// the squares, as column and row, in which two layers differ
QVector<QPoint> differing(KisPaintDeviceSP a, KisPaintDeviceSP b);
// the same as few rectangles in the coordinates of the picture
QVector<QRect> rectangles(const QVector<QPoint> &squares, QPoint origin);

struct Job {
    std::atomic<int> state{0}; // 0 runs, 1 done, -1 failed
    std::future<bool> end;     // instead of the state, for jobs that Krita runs
    bool failed = false;       // written before the end, like the report
    QJsonObject report;
};
using JobSP = std::shared_ptr<Job>;

int watch(JobSP job);
// in a thread of our own, for what only reads
int background(std::function<bool(QJsonObject &report)> work);
// as a job of the image, while nothing else happens to it. For hidden copies: there is no way back.
int alone(KisImageSP image, std::function<bool(QJsonObject &report)> work);

// Writes a part of a layer into a file: 8 bit, red green blue alpha, row by row. step 3 makes one pixel of every 3 x 3.
bool toFile(KisPaintDeviceSP from, QRect part, int step, const QString &path);

// Puts a new layer into the picture without jumping to it. No `above` means the very bottom.
KUndo2Command *addLayer(KisImageSP image, KisNodeSP layer, KisNodeSP parent, KisNodeSP above);

// Carries out Krita's command for a setting of a layer, and sees to it that the picture is right afterwards.
KUndo2Command *setting(KisNodeSP node, KUndo2Command *command);

// Puts the guides that work has and start hasn't into the target, at once. What it returns, if there are any,
// belongs into the undo step of the edit.
KUndo2Command *addGuides(void *target, void *start, void *work, int &count);
}
