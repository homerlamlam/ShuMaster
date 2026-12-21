"""Load the public adapter as the host would, without importing the task directory."""

import importlib.util
import json
import re
import tempfile
from collections import Counter
from pathlib import Path

here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("mat_domain", here / "adapter.py")
mat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mat)


def run():
    tasks = json.loads((here / "tasks.json").read_bytes())
    assert len({t["id"] for t in tasks}) == len(tasks)
    coverage = Counter()
    total = 0
    for t in tasks:
        tid = t["id"]
        assert re.fullmatch("mat-[a-z0-9-]+", tid)
        assert t["status"] in ["ready", "pending", "review"]
        if t["status"] != "ready":
            continue
        coverage[t["topic"]] += 1
        result = mat.selftest(tid)
        total += result["tests"]
        with tempfile.TemporaryDirectory(dir=mat.DATA) as tmp:
            p = Path(tmp)
            assert mat.prepare(tid, p)
            i, d, r, target = mat.load(tid)
            assert json.loads((p / "input.json").read_bytes()) == d
            (p / "input.json").write_text("{}")
            (p / "answer.json").write_bytes(b"not json")
            assert mat.grade(tid, p)["score"] == 0
            (p / "answer.json").write_text(json.dumps(r))
            assert mat.grade(tid, p)["score"] == 100
        print(tid, result["tests"], result["reference"]["detail"])
    assert len(coverage) == 7 and min(coverage.values()) >= 3
    original = mat.DATA
    try:
        with tempfile.TemporaryDirectory(dir=original) as tmp:
            mat.DATA = Path(tmp)
            for failure in (FileNotFoundError, RuntimeError):
                try:
                    mat.grade(tasks[0]["id"], tmp)
                except failure:
                    pass
                else:
                    raise AssertionError("environment failure swallowed")
                (mat.DATA / (tasks[0]["id"] + ".json")).write_text("{}")
    finally:
        mat.DATA = original
    print(coverage, total, "selftest deliveries")


if __name__ == "__main__":
    run()
