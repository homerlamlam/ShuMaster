"""Read only the summary files in returned archives."""

from scripts import papers
import json, sys, zipfile, csv, hashlib
from pathlib import Path

base = Path(__file__).resolve().parent


def digest(p):
    return hashlib.sha256((base / p).read_bytes()).hexdigest()


def load_report(data, label, provider="codex", skillset="original", count=216):
    rows = data["rows"]
    profile = data["selection"].get("profile", "pro")
    if profile not in papers.PROFILES:
        raise ValueError("Invalid form")
    expected = (
        json.loads((base / "frozen.json").read_bytes())
        if profile == "pro"
        else json.loads((base / "forms" / (profile + ".json")).read_bytes())
    )
    if (
        data["selection"] != expected
        or [r["task"] for r in rows] != data["selection"]["chosen"]
    ):
        raise ValueError("Different form")
    m = data["summary"]
    configs = {(r[a]["model"], r[a]["effort"]) for r in rows for a in ("on", "off")}
    ((model, effort),) = configs
    for x in rows:
        verifier = digest("source/" + x["task"] + "/verifier/test_outputs.py")
        for a in ("on", "off"):
            if x[a]["verifier"] != verifier or x[a]["skill_count"] != (
                count if a == "on" else 0
            ):
                raise ValueError("Different verifier or inventory count")
    return [
        label,
        profile,
        provider,
        model,
        effort,
        count,
        skillset,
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


rows = []
form = None
for path in sys.argv[1:]:
    with zipfile.ZipFile(path) as z:
        cfg = json.loads(z.read("config.json"))
        data = json.loads(z.read("results.json"))
        profile = cfg.get("profile", "pro")
        if (
            cfg.get("skill", "") != data.get("skill", "")
            or profile not in papers.PROFILES
            or data["selection"].get("profile", "pro") != profile
        ):
            raise ValueError("Unknown form")
        if form and form != profile:
            raise ValueError("Compare only identical forms")
        form = profile
        if cfg["form"] != digest(
            "frozen.json" if profile == "pro" else "forms/" + profile + ".json"
        ):
            raise ValueError("Different form")
        rows.append(
            load_report(
                json.loads(z.read("results.json")),
                cfg["id"],
                cfg.get("provider", "codex"),
                cfg["skills"][:12],
                cfg.get("counts", {}).get("on", 216),
            )
        )

with open("comparison.csv", "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.writer(f)
    writer.writerow(
        "run profile provider model effort skill_count skill_set assigned_skill off on delta reward_delta tokens_off tokens_on uncached_plus_output_off uncached_plus_output_on seconds_off seconds_on wall_seconds graded_seconds".split()
    )
    writer.writerows(rows)
print("comparison.csv", len(rows), "rows")
