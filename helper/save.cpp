// SPDX-License-Identifier: GPL-3.0-or-later
#include "nyalette.h"

#include <QFile>

#include <KisDocument.h>
#include <KisImportExportErrorCode.h>
#include <KisImportExportUtils.h>

static const char SAVED[] = "nyalette_saved", WHY[] = "nyalette_why";

using namespace nyalette;

extern "C" {
// Saves a hidden copy as a .kra file, in the background and in Krita's own way. The file appears when it is
// complete. Until ny_saved() says so, the copy mustn't be closed, because Krita would wait for the file.
int ny_save(void *copy, const char *file)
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
int ny_saved(void *copy, char *text, int size)
{
    QPointer<KisDocument> d = document(copy);
    if (!d) return -1;
    qstrncpy(text, d->property(WHY).toString().toUtf8().constData(), size);
    return d->property(SAVED).toInt();
}
}
