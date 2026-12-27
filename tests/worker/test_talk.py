# SPDX-License-Identifier: GPL-3.0-or-later
"""The worker and its parent. What it does together with a real Krita is in tests/krita/job_link.py."""

import subprocess
import sys
import time
from pathlib import Path

TESTS = Path(__file__).parents[1]
PARENT = """
import subprocess, sys, time
p = subprocess.Popen([sys.executable, sys.argv[1]], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
p.stdin.write(b'{"do": "think"}\\n')
p.stdin.flush()
p.stdout.readline()
print(p.pid, flush=True)
time.sleep(60)
"""


def alive(pid):
    try:
        return "Z" not in Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except OSError:
        return False


def test_it_ends_when_krita_is_gone(tmp_path):
    folder = tmp_path / "kriter-1-test"
    folder.mkdir()
    (folder / "pixels").write_text("left behind")
    around = {"PYTHONPATH": str(TESTS.parent / "worker"), "KRITER_FOLDER": str(folder)}
    echo = TESTS / "krita/worker_echo.py"
    parent = subprocess.Popen([sys.executable, "-c", PARENT, echo], stdout=subprocess.PIPE, env=around)
    worker = int(parent.stdout.readline())
    assert alive(worker)
    parent.kill()
    parent.wait()
    end = time.monotonic() + 2
    while alive(worker) and time.monotonic() < end:
        time.sleep(0.02)
    assert not alive(worker)
    assert not folder.exists()
