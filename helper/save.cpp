// SPDX-License-Identifier: GPL-3.0-or-later
#include "kriter.h"

#include <QFile>

#include <KisDocument.h>
#include <KisImportExportErrorCode.h>
#include <KisImportExportUtils.h>

static const char SAVED[] = "kriter_saved", WHY[] = "kriter_why";

using namespace kriter;

extern "C" {
// Saves a hidden copy as a .kra file, in the background and in Krita's own way. The file appears when it is
// complete. Until kr_saved() says so, the copy mustn't be closed, because Krita would wait for the file.
int kr_save(void *copy, const char *file)
{
    QPointer<KisDocument> d = document(copy);
    if (!d) return 0;
    const auto over = [d](bool worked, const QString &why) {
        d->setProperty(SAVED, worked ? 1 : -1);
        d->setProperty(WHY, why);
    };
    d->setFileBatchMode(true); // if it goes wrong, Krita doesn't open a window about it
    d->setProperty(SAVED, 0);
    QObject::connect(
        d, &KisDocument::sigCompleteBackgroundSaving, d,
        [over](const KritaUtils::ExportFileJob &, KisImportExportErrorCode how, const QString &, const QString &) {
            over(how.isOk(), how.errorMessage());
        },
        Qt::SingleShotConnection);
    if (!d->exportDocument(QFile::decodeName(file), KisDocument::nativeFormatMimeType())) over(false, QString());
    return 1;
}

// 0 while it is being saved, 1 when the file is there, -1 if that didn't work; then `text` is Krita's reason
int kr_saved(void *copy, char *text, int size)
{
    QPointer<KisDocument> d = document(copy);
    if (!d) return -1;
    qstrncpy(text, d->property(WHY).toString().toUtf8().constData(), size);
    return d->property(SAVED).toInt();
}
}
