"""One offline page for the inventory and all matching work samples."""

import base64
import csv
import hashlib
import json
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
MODES = ("off", "natural", "explicit")


def load(f):
    return json.loads(f.read_text("utf-8-sig"))


def describe(folder, audit):
    notes = {}
    if (folder / "简介.csv").exists():
        with (folder / "简介.csv").open(encoding="utf-8-sig", newline="") as f:
            for x in csv.DictReader(f):
                if x.get("文件") and x.get("用途"):
                    notes[x["文件"]] = x["用途"]
    if (folder / "briefs.json").exists():
        notes.update(load(folder / "briefs.json"))
    pending = {}
    for r in audit["rows"]:
        fallback = re.split(r"(?<=[。.！!])\s+", r.get("description", "").strip())[0]
        value = (
            notes.get(r.get("path"))
            or notes.get(r.get("hash"))
            or r.get("intro")
            or fallback
            or r["name"]
        )
        if (
            not notes.get(r.get("hash"))
            and not notes.get(r.get("path"))
            and r.get("hash")
            and (not re.search(r"[一-龥]", value) or len(value) > 48)
        ):
            pending[r["hash"]] = [r["name"], r.get("description", "")]
        r["intro"] = value[:82] + ("…" if len(value) > 82 else "")

    (folder / "briefs-needed.json").write_text(
        json.dumps(pending, ensure_ascii=False, indent=1), encoding="utf8"
    )


def media(path, mime):
    return (
        "data:"
        + mime
        + ";base64,"
        + base64.b64encode(path.read_bytes()).decode("ascii")
    )


def collect(work, rows):
    matches = {(r["name"], r.get("hash")) for r in rows}
    samples = []
    for item in load(work / "work.json")["results"]:
        name = item["name"]
        if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", name):
            raise ValueError("invalid name")
        if (name, item["off"]["skill"]) not in matches:
            continue
        t = work / "tasks" / (name + ".json")
        task = load(t)
        ext = task["kind"]
        if ext not in ("md", "html", "tsx", "js", "json"):
            raise ValueError("unknown artifact")
        row = {
            "hash": item["off"]["skill"],
            "name": name,
            "title": item["title"],
            "kind": ext,
            "brief": task["brief"],
            "rubric": task["rubric"],
            "fixture": task["fixture"],
            "advice": item.get("advice", ""),
        }
        for mode in MODES:
            x = item[mode]
            folder = work / "output" / name / mode
            src = folder / ("delivery." + ext)
            if (
                x["skill"] != item["off"]["skill"]
                or hashlib.sha256(t.read_bytes()).hexdigest() != x["task"]
                or hashlib.sha256(src.read_bytes()).hexdigest() != x["artifact"]
            ):
                raise ValueError("changed evidence " + name)
            v = {
                k: x[k]
                for k in [
                    "score",
                    "valid",
                    "read",
                    "seconds",
                    "grade",
                    "model",
                    "input",
                    "output",
                    "cached",
                ]
            }
            v["passed"] = x["check"]["passed"]
            v["source"] = src.read_text("utf8")
            if ext in ("html", "tsx") and (folder / "preview.mp4").exists():
                v["video"] = media(folder / "preview.mp4", "video/mp4")
                if (folder / "frame-41.png").exists():
                    v["poster"] = media(folder / "frame-41.png", "image/png")
            row[mode] = v
        samples.append(row)
    return samples


def build(folder, audit, work=None, output=None):
    describe(folder, audit)
    if (folder / "benchmark.json").exists():
        audit["benchmark"] = load(folder / "benchmark.json")
    bundle = folder / "comparisons.json"
    if work:
        samples = collect(work, audit["rows"])
        if not samples:
            raise ValueError("No work matched these Skill versions")
        bundle.write_text(json.dumps(samples, ensure_ascii=False), encoding="utf8")
    versions = {(r["name"], r.get("hash")) for r in audit["rows"]}
    samples = (
        [s for s in load(bundle) if (s["name"], s["hash"]) in versions]
        if bundle.exists()
        else []
    )
    data = (
        json.dumps(dict(audit, samples=samples), ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    template = (BASE / "assets/report.html").read_text("utf-8-sig")
    assets = BASE / "assets"
    template = template.replace(
        "</style>", (assets / "runner.css").read_text("utf8") + "</style>", 1
    )
    template = template.replace(
        '<section id="inventory">',
        (assets / "runner.html").read_text("utf8") + '<section id="inventory">',
        1,
    )
    template = template.replace(
        "</script></html>",
        "</script><script>"
        + (assets / "runner.js").read_text("utf8")
        + "</script></html>",
    )
    html = template.replace("__DATA__", data)
    (folder / "index.html").write_text(html, encoding="utf8")
    if output and output != folder:
        (output / "index.html").write_text(html, encoding="utf8")
