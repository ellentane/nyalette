# SPDX-License-Identifier: GPL-3.0-or-later
"""The worker and its parent. What it does together with a real Krita is in tests/krita/job_link.py."""

import io
import subprocess
import sys
import time
from pathlib import Path

from nyalette_worker import talk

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


def test_large_arrays_need_no_huge_pages():
    """for those, Linux first has to clear room when memory is nearly full"""
    look = """
import nyalette_worker, numpy as np
large = np.ones(100_000_000, np.uint8)
print(sum("hg" in line.split() for line in open("/proc/self/smaps") if line.startswith("VmFlags")))
"""
    around = {"PYTHONPATH": str(TESTS.parent / "worker")}
    said = [
        subprocess.run([sys.executable, "-c", look], env=around | more, capture_output=True, text=True).stdout
        for more in ({}, {"NUMPY_MADVISE_HUGEPAGE": "1"})
    ]
    assert said[0] == "0\n" and said[1] != "0\n"  # and it would be noticed


def test_memory_is_given_back_after_every_job():
    def in_use():
        return int(Path("/proc/self/statm").read_text().split()[1]) // 256

    most, kept = [], []

    def work(krita, message):
        many = [bytearray(b"x" * 100_000) for _ in range(3000)]
        kept.append(bytearray(b"x" * 100_000))  # it lies behind them, so they can't just be cut off
        most.append(in_use())
        del many

    before = in_use()
    job = talk.Job(talk.Krita([], io.StringIO()), work, {})
    job.start()
    job.join()
    assert most[0] - before > 250 and in_use() - before < 50


def test_it_ends_when_krita_is_gone(tmp_path):
    folder = tmp_path / "nyalette-1-test"
    folder.mkdir()
    (folder / "pixels").write_text("left behind")
    around = {"PYTHONPATH": str(TESTS.parent / "worker"), "NYALETTE_FOLDER": str(folder)}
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
