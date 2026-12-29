"""Read only the summary files in returned archives."""

import csv
import hashlib
import json
import sys
import zipfile
from math import isclose, isfinite
from pathlib import Path

from scripts import papers
from scripts.local_io import atomic_csv
from scripts.report_values import consistent_scores, csv_value, paired_rows

base = Path(__file__).resolve().parent


def digest(p):
    return hashlib.sha256((base / p).read_bytes()).hexdigest()


def check_summary(rows, summary):
    """Cross-check the exported numbers against the paired task records."""
    for key in ("score", "continuous"):
        if key not in summary or not consistent_scores(rows, summary, key):
            raise ValueError(f"Inconsistent {key} summary")
    for arm in ("off", "on"):
        items = [row[arm] for row in rows]
        if (
            not all(
                type(x["total"]) is int
                and x["total"] > 0
                and isfinite(x["seconds"])
                and x["seconds"] >= 0
                for x in items
            )
            or sum(x["total"] for x in items) != summary[arm]["total"]
            or not isclose(
                sum(x["seconds"] for x in items), summary[arm]["seconds"], abs_tol=1e-8
            )
        ):
            raise ValueError(f"Inconsistent {arm} usage")
        uncached = [x["uncached_plus_output"] for x in items]
        expected = None if None in uncached else sum(uncached)
        if expected != summary[arm]["uncached_plus_output"]:
            raise ValueError(f"Inconsistent {arm} uncached usage")
    trials = [row[arm] for row in rows for arm in ("off", "on")]
    start = min(x["start"] for x in trials)
    for key, end in (("wall", "end"), ("with_grading", "verified")):
        elapsed = max(x[end] for x in trials) - start
        if not isfinite(elapsed) or not isclose(elapsed, summary[key], abs_tol=1e-8):
            raise ValueError(f"Inconsistent {key}")


def load_report(data, cfg):
    rows = data["rows"]
    provider = cfg.get("provider", "codex")
    fallback_count = rows[0].get("on", {}).get("skill_count") if rows else None
    count = cfg.get("counts", {}).get("on", fallback_count)
    if type(count) is not int or count <= 0:
        raise ValueError("Invalid inventory count")
    profile = data["selection"].get("profile", "pro")
    if profile not in papers.PROFILES and not papers.question_bank.is_local(profile):
        raise ValueError("Invalid form")
    if (
        cfg.get("profile", "pro") != profile
        or cfg["form"] != digest(papers.path(profile))
        or data["selection"] != papers.read(profile)
        or not paired_rows(rows, data["selection"]["chosen"])
    ):
        raise ValueError("Different form")
    m = data["summary"]
    configs = {(r[a]["model"], r[a]["effort"]) for r in rows for a in ("on", "off")}
    ((model, effort),) = configs
    if (cfg.get("skill", "") != data.get("skill", "")
            or provider != data.get("agent", provider)
            or cfg.get("model", model) != model or cfg.get("effort", effort) != effort):
        raise ValueError("Different client or model settings")
    for x in rows:
        if (
            not x["on"]["prompt_hash"]
            or x["on"]["prompt_hash"] != x["off"]["prompt_hash"]
        ):
            raise ValueError("Different paired prompts")
        verifier = (papers.domain_bridge.fingerprint(x["task"])
                    if x["task"] in papers.domain_bridge.TASKS
                    else digest("source/" + x["task"] + "/verifier/test_outputs.py"))
        for a in ("on", "off"):
            if x[a]["verifier"] != verifier or x[a]["skill_count"] != (
                count if a == "on" else 0
            ):
                raise ValueError("Different verifier or inventory count")
    check_summary(rows, m)
    return [
        cfg["id"],
        profile,
        provider,
        model,
        effort,
        count,
        cfg["skills"][:12],
        data.get("skill") or "auto",
        *[round(m[a]["continuous"], 3) for a in ("off", "on")],
        round(m["continuous"]["delta"], 3),
        round(m["score"]["delta"], 3),
        *[m[a]["total"] for a in ("off", "on")],
        *[
            None if provider == "agy" else m[a]["uncached_plus_output"]
            for a in ("off", "on")
        ],
        *[round(m[a]["seconds"], 1) for a in ("off", "on")],
        round(m["wall"], 1),
        round(m["with_grading"], 1),
    ]


def main(paths):
    if not paths:
        raise SystemExit(
            "Usage: python compare.py first-return.zip [other-return.zip ...]"
        )
    rows = []
    form = None
    for path in paths:
        with zipfile.ZipFile(path) as z:
            cfg = json.loads(z.read("config.json"))
            data = json.loads(z.read("results.json"))
        profile = cfg.get("profile", "pro")
        if form is not None and form != profile:
            raise ValueError("Compare only identical forms")
        form = profile
        rows.append(load_report(data, cfg))

    # Open the output only after every input has passed validation.
    with atomic_csv(Path("comparison.csv")) as f:
        writer = csv.writer(f)
        writer.writerow(
            (
                "run profile provider model effort skill_count skill_set "
                "assigned_skill off on delta reward_delta tokens_off tokens_on "
                "uncached_plus_output_off uncached_plus_output_on "
                "seconds_off seconds_on wall_seconds graded_seconds"
            ).split()
        )
        writer.writerows([csv_value(v) for v in row] for row in rows)
    print("comparison.csv", len(rows), "rows")


if __name__ == "__main__":
    main(sys.argv[1:])
