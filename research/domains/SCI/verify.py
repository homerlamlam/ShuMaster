"""Run from this directory with python -B -X utf8 verify.py."""

import json
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

from adapter import CACHE, TASKS, grade, load, prepare, quake, selftest


def boundaries():
    assert len(TASKS) == 162
    assert len({t["source_id"] for t in TASKS.values()}) == len(TASKS)
    assert all(re.fullmatch("sci-[a-z0-9-]+", k) for k in TASKS)
    assert min(Counter(t["topic"] for t in TASKS.values()).values()) >= 2
    event = "time\n2019-07-04T19:00:"
    assert quake(event + "05", event + "00")["score"] == 0
    assert quake(event + "04.999", event + "00")["score"] == 100
    dense = event + "01\n2019-07-04T19:00:02"
    assert 66 < quake(dense, event + "00")["score"] < 67
    assert quake(event + "02\n2019-07-04T19:00:02", event + "00")["score"] == 0
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        root = Path(tmp)
        key = "sci-sci09-item-0"
        prepare(key, root)
        assert [p.name for p in root.iterdir()] == ["history.csv"]
        original = load(key)
        (root / "history.csv").write_text("tampered")
        out = root / "answer.json"
        for values in [
            [float("nan")] * 30,
            [True] * 30,
            [1] * 29,
            original["gold"] * 2,
        ]:
            out.write_text(json.dumps(values))
            assert grade(key, root)["score"] == 0
        out.write_text(json.dumps(original["gold"]))
        assert grade(key, root)["score"] == 100
    for key in TASKS:
        d = load(key)
        for name in d["inputs"]:
            assert not Path(name).is_absolute() and ".." not in Path(name).parts
        if "history" in d:
            assert len(d["gold"]) == 30 and len(d["history"]) == 305
        if "tests" in d:
            assert all("assert" in case and "target" in case for case, _ in d["tests"])


def wave():
    sys.path.insert(0, str(CACHE / "tools"))
    import obspy

    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        root = Path(tmp)
        key = "sci-sb-earthquake-phase-association"
        prepare(key, root)
        traces = obspy.read(str(root / "data/wave.mseed"), format="MSEED")
        assert len(traces) == 45
        assert {p.name for p in root.rglob("*") if p.is_file()} == {
            "wave.mseed",
            "stations.csv",
        }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Do not disable checks")
    boundaries()
    if "--wave" in sys.argv:
        wave()
    counts = Counter()
    for key, t in TASKS.items():
        if "--fast" in sys.argv and t["source_id"].startswith("SCI:"):
            continue
        selftest(key)
        counts[t["topic"]] += 1
    print("PASS", sum(counts.values()), dict(sorted(counts.items())))
