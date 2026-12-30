# SPDX-License-Identifier: GPL-3.0-or-later
"""Which library is it? The linker writes a number into every one, and two builds of the same version differ
in it. The checksum says whether it is still as it was built."""

import hashlib
from pathlib import Path

NOTE = b"\x04\0\0\0\x14\0\0\0\x03\0\0\0GNU\0"  # name of 4 bytes, content of 20, "build id"


def build_number(library: Path) -> str:
    with open(library, "rb") as f:
        head = f.read(65536)
    at = head.find(NOTE)
    return head[at + len(NOTE) : at + len(NOTE) + 20].hex() if at >= 0 else ""


def checksum(library: Path) -> str:
    return hashlib.sha256(library.read_bytes()).hexdigest()
