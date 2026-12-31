# SPDX-License-Identifier: GPL-3.0-or-later
"""The part of Nyalette that thinks, looks and paints. It runs outside Krita, in a program of its own."""

import os

# These two have to be there before numpy and onnxruntime are.

# Or numpy asks for huge pages. When memory is nearly full, Linux has to clear room for each of them first,
# and everything on a large canvas takes four times as long.
os.environ.setdefault("NUMPY_MADVISE_HUGEPAGE", "0")

# Or onnxruntime tells Microsoft what computer this is and where its Python lies, which has your name in it.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"
