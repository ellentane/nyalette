# SPDX-License-Identifier: GPL-3.0-or-later
"""The part of Kriter that thinks, looks and paints. It runs outside Krita, in a program of its own."""

import os

# Or numpy asks for huge pages. When memory is nearly full, Linux has to clear room for each of them first,
# and everything on a large canvas takes four times as long. This has to come before numpy.
os.environ.setdefault("NUMPY_MADVISE_HUGEPAGE", "0")
