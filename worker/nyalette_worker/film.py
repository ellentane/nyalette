# SPDX-License-Identifier: GPL-3.0-or-later
"""How a painting came about, as a film to show somebody.

While Nyalette paints, small pictures of the drawing are kept in the memory of this program and nowhere else.
Only when somebody asks for the film are they written to a file. The next painting takes their place.
"""

import io
import itertools
import os
import secrets
import shutil
import subprocess
import time
import traceback
from contextlib import suppress
from pathlib import Path

from PIL import Image

from .drawing import fetch
from .pixels import on_white
from .talk import Sorry, Stopped

LONG = 960  # pixels on the longer side, at most
PAUSE = 0.25  # seconds from one picture to the next, at first
MOST = 260  # pictures. If there are more, every second one goes, so what takes long runs faster
SHARE = 1 / 20  # of the time may go into them, so a large drawing, where each takes longer, has fewer.
FREE = 1.0  # The first second of looking doesn't count, or there would be hardly any of a quick painting
PACE, REST = 12, 2.5  # pictures in a second, and for how many seconds the finished painting stays
FINE = 92  # how good they are in the memory, from 0 to 100,
GOOD = 82  # and in a moving picture

# the film over her shoulder
WIDE = 960  # pixels
SKETCHED, PAINTED = (
    0.45,
    6.0,
)  # seconds of her time from one picture to the next, for the sketch and for the paint
IDLE = 0.5  # seconds that a pause of hers lasts at most
LONGEST = 720  # pictures, that is a minute

VIDEO = ["-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-f", "mp4"]
EVEN = ["-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2"]  # no video has an odd number of pixels on a side
KINDS = ".webp", ".mp4"
GONE = "There is no film of this painting any more. Nyalette only keeps the one of the last painting."
NO_VIDEO = "ffmpeg couldn't make a video of it. As a moving picture (.webp) it works without ffmpeg."


def packed(picture):
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=FINE, subsampling=0)
    return out.getvalue()


class Film:
    def __init__(self, pictures=(), pause=None, title=""):
        """title: what the painting is called"""
        self.pictures, self.pause = list(pictures), PAUSE if pause is None else pause  # as JPEG
        self.title, self.next, self.free = title, 0.0, FREE
        self.over_her = None  # the other film of the same painting, if an artist has made it
        self.lost = False  # something went wrong, and it isn't the film of a whole painting any more

    def copy(self):
        """for a change of the painting: if it doesn't come to an end, there is still the one from before"""
        film = Film(self.pictures, self.pause, self.title)
        film.over_her = self.over_her
        return film

    def look(self, drawing, now=False):
        """takes a picture of the whole drawing if it is time for one. now: in any case. If that doesn't
        work, there is no film, but the painting goes on"""
        start = time.monotonic()
        if self.lost or (start < self.next and not now):
            return
        try:
            self._look(drawing)
        except Stopped:
            raise
        except Exception:
            traceback.print_exc()
            self.pictures, self.lost = [], True
        end = time.monotonic()
        took = end - start
        self.next = end + max(self.pause, (took - self.free) / SHARE)
        self.free = max(0.0, self.free - took)

    def _look(self, drawing):
        step = max(1, round(max(drawing.w, drawing.h) / LONG))  # Krita makes it smaller faster than Pillow
        rows, columns = -(-drawing.h // step), -(-drawing.w // step)
        pixels = fetch(drawing.krita, drawing.all, step=step).reshape(rows, columns, 4)
        picture = Image.fromarray(on_white(pixels))
        picture.thumbnail((LONG, LONG), Image.Resampling.LANCZOS)
        self.keep(packed(picture))

    def keep(self, picture):
        if self.pictures[-1:] != [picture]:
            self.pictures.append(picture)
        if len(self.pictures) > MOST:
            del self.pictures[1::2]
            self.pause *= 2

    def save(self, file, folder):
        """as a moving picture, or as a video if the name of the file ends in .mp4. There is no file until it
        is complete. folder: where something may lie in the meantime"""
        file = Path(file)
        if file.suffix.lower() not in KINDS:
            raise Sorry(f"The name of a film ends in {' or '.join(KINDS)}.")
        film = self.video(folder) if file.suffix.lower() == ".mp4" else self.moving()
        part = file.with_name(f".nyalette-{os.getpid()}.part")
        try:
            part.write_bytes(film)
            os.replace(part, file)
        except OSError as e:
            with suppress(OSError):
                part.unlink()
            raise Sorry(f"The film can't be saved there: {e.strerror}.") from None

    def moving(self):
        """a WebP that plays by itself, again and again"""
        first, rest = Image.open(io.BytesIO(self.pictures[0])), self.pictures[1:]
        times = [round(1000 / PACE)] * len(rest) + [round(1000 * REST)]
        how, out = {"duration": times, "loop": 0, "quality": GOOD, "method": 2}, io.BytesIO()
        first.save(out, "WEBP", save_all=True, append_images=[Reel(rest)] if rest else [], **how)
        return out.getvalue()

    def video(self, folder):
        """an MP4, which needs ffmpeg"""
        file, program = Path(folder) / "film.mp4", shutil.which("ffmpeg")
        if not program:
            raise Sorry(NO_VIDEO)
        coming = ["-f", "mjpeg", "-framerate", str(PACE), "-i", "-"]
        pictures = itertools.chain(self.pictures, [self.pictures[-1]] * round(PACE * REST))
        try:
            command = [program, "-y", "-v", "error", *coming, *EVEN, *VIDEO, file]
            with subprocess.Popen(command, stdin=subprocess.PIPE) as ffmpeg:
                with suppress(BrokenPipeError):  # it has given up, and its exit code says so
                    ffmpeg.stdin.writelines(pictures)
                    ffmpeg.stdin.flush()
                with suppress(BrokenPipeError):
                    ffmpeg.stdin.close()
            if ffmpeg.returncode:
                raise Sorry(NO_VIDEO)
            return file.read_bytes()
        except OSError:
            raise Sorry(NO_VIDEO) from None
        finally:
            file.unlink(missing_ok=True)


class OverHer(Film):
    """the same painting, but what she saw on her own screen, with every zoom, every turn and every stroke
    that she took back. It goes by her time: her pauses are cut short, and the sketch runs slower than the
    paint"""

    def __init__(self, title=""):
        super().__init__(title=title)
        self.each, self.sketched = PAINTED, 0  # the first pictures show the sketch, and all of them stay
        self.busy = self.until = 0.0

    def happened(self, painter, start, seconds):
        """something has happened on her screen. start, seconds: of her time"""
        self.busy += min(max(0.0, start - self.until), IDLE) + seconds
        self.until = start + seconds
        sketching = painter.paint_on is None
        if self.lost or self.busy < (SKETCHED if sketching else self.each):
            return
        self.busy = 0.0
        try:
            picture = painter.view.picture(painter.page, WIDE, painter.pen, painter.did[1])
            self.keep(packed(picture))
        except Exception:
            traceback.print_exc()
            self.pictures, self.lost = [], True
        self.sketched = len(self.pictures) if sketching else self.sketched

    def keep(self, picture):
        if self.pictures[-1:] != [picture]:
            self.pictures.append(picture)
        if len(self.pictures) > LONGEST:
            del self.pictures[self.sketched + 1 :: 2]
            self.each *= 2


class Reel:
    """many pictures, of which only one is unpacked at a time. Pillow takes it for a picture that moves"""

    def __init__(self, pictures):
        self.pictures, self.n_frames = pictures, len(pictures)
        self.seek(0)

    def seek(self, i):
        self.now = Image.open(io.BytesIO(self.pictures[i]))

    def __getattr__(self, name):
        return getattr(self.now, name)


class Shelf:
    """The film of the last painting. Krita knows it by a key, because that painting may be in another drawing
    than the one that somebody is looking at"""

    def __init__(self):
        self.key, self.film = "", None

    def put(self, film):
        self.key, self.film = secrets.token_hex(8), film
        return self.key

    def get(self, key):
        return self.film if key and key == self.key else None

    # ---- what Krita asks for
    def save(self, krita, message):
        film = self.get(message["film"])
        film = film and film.over_her if message.get("over_her") else film
        if not film:
            raise Sorry(GONE)
        film.save(message["file"], krita.folder)
        krita.tell("done")

    def forget(self, krita, message):
        """nobody can want it any more"""
        if self.get(message["film"]):
            self.key, self.film = "", None

    @property
    def jobs(self):
        return {"film": self.save, "forget": self.forget}
