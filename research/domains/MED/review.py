"""Blind review only. Keep rubric and decisions outside the answer directory."""

import argparse
import json
from pathlib import Path

from adapter import load, original, task


def rubric(task_id):
    t = task(task_id)
    if t["status"] != "review" or "asset" not in t:
        raise ValueError("not staged for review")
    k = t["source_id"]
    return load(
        original(
            k,
            "tests/hidden/rubric.json" if k.startswith("FV:") else "tests/rubric.json",
        )
    )


def tally(doc, votes):
    if "items" in doc:
        groups = [([x["id"]], x["weight"]) for x in doc["items"]]
    else:
        groups = [
            ([q["id"] for q in prop["questions"]], 1)
            for shot in doc["shots"]
            for prop in shot["aspects"].values()
            if prop["applicability"] == "required"
        ]
    keys = {i for ids, _ in groups for i in ids}
    if not votes:
        return {k: None for k in sorted(keys)}
    if set(votes) != keys or not all(type(x) is bool for x in votes.values()):
        raise ValueError("complete boolean decisions required")
    total = sum(w for ids, w in groups if all(votes[i] for i in ids))
    return {
        "blind_review_only": round(
            100 * max(0, total) / sum(max(0, w) for _, w in groups), 4
        )
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("id")
    parser.add_argument("--votes", type=Path)
    args = parser.parse_args()
    doc = rubric(args.id)
    if args.votes:
        votes = load(args.votes)
        if not votes:
            parser.error("empty votes")
        print(tally(doc, votes))
    else:
        print(
            json.dumps(
                {"rubric": doc, "votes": tally(doc, {})}, ensure_ascii=False, indent=2
            )
        )
