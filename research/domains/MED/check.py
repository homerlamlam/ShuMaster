"""Run from the MED directory. No provider access."""

import argparse
import re
import tempfile

from adapter import CACHE, HERE, load, prepare, selftest
from review import rubric, tally


def check(t):
    if t["status"] == "ready":
        return selftest(t["id"])
    if t["status"] == "review" and "asset" in t:
        with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
            assert prepare(t["id"], tmp)
        d = rubric(t["id"])
        keys = tally(d, {})
        negative = {x["id"] for x in d.get("items", []) if x["weight"] < 0}
        for value in (True, False):
            r = tally(d, {i: value and i not in negative for i in keys})
            assert r["blind_review_only"] == 100 * value
        return {"review_checks": len(keys)}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("topics", nargs="*")
    tasks = load(HERE / "tasks.json")
    topics = p.parse_args().topics
    assert len({x["id"] for x in tasks}) == len(tasks)
    assert set(topics) <= {x["topic"] for x in tasks}
    for t in tasks:
        assert re.fullmatch("med-[a-z0-9-]+", t["id"])
        if not topics or t["topic"] in topics:
            r = check(t)
            if r:
                print(t["id"], r, flush=True)
