"""Verify copies of completed trials; retain original outputs."""

import sys
import time
import os
import shutil
import subprocess as sp
from pathlib import Path
import advanced as a
import official as o

GRADED_BOOKS = {
    "weighted-gdp-calc": "gdp.xlsx",
    "shock-analysis-demand": "test_demand.xlsx",
}


def grade(root, arm, k):
    lock = root / "verify" / arm / "locks" / k
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        lock.mkdir()
    except FileExistsError:
        return
    try:
        _grade(root, arm, k)
    finally:
        lock.rmdir()


def _grade(root, arm, k):
    out = root / "verify" / arm
    src = root / "source" / k / "verifier"
    dest = out / "checks" / k
    if (dest / "score.json").exists():
        return
    work = out / "work" / k
    shutil.copytree(root / arm / k, work, dirs_exist_ok=True, ignore=shutil.ignore_patterns('.gemini','.git','.agents'))
    if k in GRADED_BOOKS:
        x = GRADED_BOOKS[k]
        if (work / x).is_file():
            sp.run(
                [
                    str(root / "calculation/Scripts/python.exe"),
                    str(Path(__file__).with_name("calc_sheets.py")),
                    str(work / x),
                ],
                check=True,
                timeout=90,
            )
    o.verify(out, k, source=src, python=root / "env/Scripts/python.exe")


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    for key in ["OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"]:
        os.environ[key] = "1"
    pending = {
        (arm, k)
        for arm in ("on", "off")
        for k in a.read(root / "frozen.json")["chosen"]
    }
    until = time.time() + 3600
    while pending and time.time() < until:
        for arm, k in sorted(pending):
            path = root / "runs" / arm / (k + ".json")
            if not path.is_file() or time.time() - path.stat().st_mtime < 1:
                continue
            pending.remove((arm, k))
            try:
                grade(root, arm, k)
            except Exception as e:
                print("VERIFY ERROR", arm, k, str(e)[-300:], flush=True)
        if pending:
            time.sleep(4)
