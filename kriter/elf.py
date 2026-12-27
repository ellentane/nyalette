# SPDX-License-Identifier: GPL-3.0-or-later
"""The number that the linker writes into every library. Two builds of the same version differ in it."""

from pathlib import Path

NOTE = b"\x04\0\0\0\x14\0\0\0\x03\0\0\0GNU\0"  # name of 4 bytes, content of 20, "build id"


def build_number(library: Path) -> str:
    with open(library, "rb") as f:
        head = f.read(65536)
    at = head.find(NOTE)
    return head[at + len(NOTE) : at + len(NOTE) + 20].hex() if at >= 0 else ""
