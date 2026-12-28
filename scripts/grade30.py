"""Verify copies of completed trials; retain original outputs."""

import json
import os
import shutil
import subprocess as sp
import sys
import time
from pathlib import Path

import official as o
import platform_utils
from grade_records import cached_grade
from local_io import exclusive, read_json

GRADED_BOOKS = {
    "weighted-gdp-calc": "gdp.xlsx",
    "shock-analysis-demand": "test_demand.xlsx",
}


def grade_lock(root, arm, k, timeout=0):
    lock = root / "verify" / arm / "locks" / k
    if lock.is_dir():  # older runners use a directory as the lock
        raise RuntimeError(f"Existing grading lock for {arm} {k}")
    return exclusive(lock.with_name(k + ".lock"), timeout=timeout)


def grade(root, arm, k):
    with grade_lock(root, arm, k, timeout=900):
        _grade(root, arm, k)


def has_graph(path):
    try:
        graph = json.loads(path.read_bytes())
        return isinstance(graph, dict) and bool(graph.get("nodes"))
    except (FileNotFoundError, ValueError, UnicodeError):
        return False


def has_cached_grade(root, arm, task):
    import domain_bridge

    source = root / "source" / task
    verifier = source / (
        "verifier.json" if task in domain_bridge.TASKS else "verifier/test_outputs.py"
    )
    return cached_grade(root / "verify" / arm / "checks" / task, verifier) is not None


def _grade(root, arm, k):
    out = root / "verify" / arm
    src = root / "source" / k / "verifier"
    dest = out / "checks" / k
    work = out / "work" / k
    import domain_bridge
    import local_trials

    if dest.exists():
        if has_cached_grade(root, arm, k):
            return
        # Do not mix an incomplete grade with the next evaluation.
        dest.rename(dest.with_name(k + ".partial-" + str(time.time_ns())))
    if k in domain_bridge.TASKS:
        return domain_bridge.grade(root, arm, k, dest, work)
    if work.exists():
        work.rename(work.with_name(k + ".partial-" + str(time.time_ns())))
    if k in local_trials.TASKS:
        work.mkdir(parents=True)
        source = root / arm / k
        files = local_trials.deliverables(source, k)
        if k == "dialogue-parser" and not has_graph(source / "dialogue.json"):
            files = []
        for path in files:
            target = work / path.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        dest.mkdir(parents=True, exist_ok=True)
        local_trials.verify(k, work, dest, o.digest(src / "test_outputs.py"))
        return
    shutil.copytree(
        root / arm / k,
        work,
        ignore=shutil.ignore_patterns(".gemini", ".git", ".agents"),
    )
    base = Path(__file__).resolve().parents[1]
    if k in GRADED_BOOKS:
        x = GRADED_BOOKS[k]
        if (work / x).is_file():
            calc_py = platform_utils.venv_python(
                platform_utils.resolve_venv(root, base, "calculation")
            )
            sp.run(
                [
                    str(calc_py),
                    str(Path(__file__).with_name("calc_sheets.py")),
                    str(work / x),
                ],
                check=True,
                timeout=90,
            )
    env_py = platform_utils.venv_python(
        platform_utils.resolve_venv(root, base, "env")
    )
    o.verify(out, k, source=src, python=env_py)


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    for key in ["OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"]:
        os.environ[key] = "1"
    pending = {
        (arm, k)
        for arm in ("on", "off")
        for k in read_json(root / "frozen.json")["chosen"]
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
