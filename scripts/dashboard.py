"""Assemble the local audit page and benchmark controls."""

import model_catalog
import papers
import skill_choice
import base64
import csv
import json
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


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


def combined_previews():
    labels = {}
    for key in papers.TOPICS:
        paper = papers.SPECIAL[key]
        topic = paper["title"].split(" · ")[0]
        for task, label in zip(paper["chosen"], paper["labels"], strict=True):
            labels[task] = {"label": label, "topic": topic}
    return {
        key: [labels[task] for task in papers.read(key)["chosen"]]
        for key in (*papers.STANDARD, "all")
    }


def build(folder, audit):
    describe(folder, audit)
    data = (
        json.dumps(audit, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    template = (BASE / "assets/report.html").read_text("utf-8-sig")
    assets = BASE / "assets"
    template = template.replace("__THEME__", (assets / "theme.css").read_text("utf8"))
    bird = base64.b64encode((BASE / "just-fries.png").read_bytes()).decode("ascii")
    template = template.replace("__BIRD__", bird)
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
        + (assets / "runner.js").read_text("utf8").replace(
            "__SKILLS__", json.dumps(skill_choice.choices(audit["rows"]))
        ).replace(
            "__PREVIEWS__", json.dumps(combined_previews()).replace("<", "\\u003c")
        ).replace(
            "__PAPERS__", json.dumps(papers.SPECIAL).replace("<", "\\u003c")
        ).replace(
            "__FAMILIES__", json.dumps(list(model_catalog.FAMILIES))
        ).replace(
            "__MODELS__", json.dumps(model_catalog.presets()).replace("<", "\\u003c")
        )
        + "</script></html>",
    )
    html = template.replace("__DATA__", data)
    (folder / "index.html").write_text(html, encoding="utf8")
