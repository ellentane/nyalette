// SPDX-License-Identifier: GPL-3.0-or-later
//
// Kriter's helper does what Krita's Python interface can't: compare two copies of a drawing, hand a whole
// edit over as one undo step, and draw strokes with pressure. Python loads it as a plain library.
//
// Every kr_ function is called in Krita's main thread and returns at once. What takes longer runs in the
// background; it returns a number, and kr_job() tells when it is done.
#pragma once

#include <QByteArray>

#include <atomic>
#include <functional>
#include <memory>

#include <kis_image.h>
#include <kis_node.h>
#include <kis_paint_device.h>

namespace kriter
{
// `document` is a Document of Krita's Python interface. An empty id means the finished picture.
KisImageSP image(void *document);
KisNodeSP node(void *document, const char *id);
KisPaintDeviceSP device(void *document, const char *id);

struct Job {
    std::atomic<int> state{0}; // 0 runs, 1 done, -1 failed
    QByteArray report;         // written before the state changes
};
using JobSP = std::shared_ptr<Job>;

int watch(JobSP job);
int background(std::function<bool(QByteArray &report)> work);
}
