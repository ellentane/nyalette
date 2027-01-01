# SPDX-License-Identifier: GPL-3.0-or-later
"""Opens the website on this computer: python3 website/show.py

Browsers refuse to play the paintings from a plain file, so this serves the folder, only to this computer,
until you press Ctrl+C. --quiet doesn't open a browser and only says where the page is."""

import sys
import webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Files(SimpleHTTPRequestHandler):
    def guess_type(self, path):
        """what some systems don't know, or have wrong"""
        known = {".js": "text/javascript", ".webp": "image/webp"}
        return known.get(Path(path).suffix) or super().guess_type(path)

    def log_message(self, *_):
        """nobody needs a line for every file"""

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")  # so that you see what you have just changed
        super().end_headers()


def serve(port=0):
    return ThreadingHTTPServer(("127.0.0.1", port), partial(Files, directory=Path(__file__).parent))


if __name__ == "__main__":
    with serve() as server:
        where = f"http://127.0.0.1:{server.server_port}/"
        print(f"The website is at {where}. Ctrl+C ends it.", flush=True)
        if "--quiet" not in sys.argv:
            webbrowser.open(where)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print()
