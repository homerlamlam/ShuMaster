"""Assemble the local audit page for read-only inspection."""

import base64
import csv
import re
from pathlib import Path

if __package__:
    from . import question_page, skill_choice
    from .audit_score import codex_catalog_note, directory_info, score_audit
    from .local_io import atomic_path, read_json, record_chunks, write_json
    from .public_forms import selector
else:
    import question_page
    import skill_choice
    from audit_score import codex_catalog_note, directory_info, score_audit
    from local_io import atomic_path, read_json, record_chunks, write_json
    from public_forms import selector

BASE = Path(__file__).resolve().parent.parent


def describe(folder, audit):
    notes = {}
    if (folder / "简介.csv").exists():
        with (folder / "简介.csv").open(encoding="utf-8-sig", newline="") as f:
            for x in csv.DictReader(f):
                if x.get("文件") and x.get("用途"):
                    notes[x["文件"]] = x["用途"]
    if (folder / "briefs.json").exists():
        notes.update(read_json(folder / "briefs.json"))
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

    write_json(folder / "briefs-needed.json", pending)


def combined_previews():
    if __package__:
        from . import papers
    else:
        import papers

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


# Keep full evidence and reversible shell commands only in audit.json.
ROW_FIELDS = (
    "name", "declared_name", "group", "plugin", "plugin_id", "clients", "path", "description",
    "intro", "issues", "issue_codes", "reads", "sessions", "recent", "signals", "last", "desktop",
    "visibility", "visibility_by_client", "history_status", "agy_sources", "suggestion", "action", "evidence", "copies", "namesakes",
    "est_tokens", "shadow_peers", "body_tokens", "lines", "savable_tokens",
    "quality_tips", "bench_match", "configuration_source", "conditional",
    "recent_reads", "recent_reads_by_client", "desc_chars", "applicable_clients",
)


def report_rows(rows, *, current=True):
    for source in rows:
        row = {k: source[k] for k in ROW_FIELDS if source.get(k)}
        if source.get("configured_enabled") is not None:
            row["configured_enabled"] = source["configured_enabled"]
        if row.get("declared_name") == row.get("name"):
            row.pop("declared_name", None)
        if row.get("description") == row.get("intro"):
            row.pop("description", None)
        if row.get("suggestion"):
            row.pop("action", None)
        for key in ("copies", "namesakes"):
            if row.get(key) == 1:
                row.pop(key)
        if current:
            if note := codex_catalog_note(source):
                row["codex_catalog_note"] = note
            if directory := (source.get("disable_guide") or {}).get("disable_path"):
                row["disable_path"] = directory
            clients = source.get("clients", [])
            name = source.get("declared_name") or source["name"]
            if "Codex" in clients or "共享" in clients:
                # Codex preflight records the parent directory of SKILL.md.
                name = source["name"]
            if source.get("namesakes", 1) > 1:
                plugin = source.get("plugin_id") or source.get("plugin")
                # Only a client with qualified inventory names can use this key.
                name = f"{plugin}:{name}" if plugin and clients == ["Claude Code"] else None
            if (source.get("configured_enabled") is not False
                    and not set(clients).intersection(("VS Code", "Claude Desktop"))
                    and skill_choice.valid(name)):
                row["benchmark_key"] = name
        else:
            row.pop("suggestion", None)
            row.pop("action", None)
        yield row


def report_data(audit):
    data = {key: audit[key] for key in (
        "date", "summary", "history", "visibility", "plugins", "clients",
        "sanitized", "overlap_groups", "budget", "optimization", "agent_metrics",
    ) if key in audit}
    data["schema"] = audit.get("schema", 1)
    current = data["schema"] == 2
    data["directory"] = directory_info(audit)
    data["report_agent"] = data["directory"]["agent"]
    # Score before report_rows drops zeroes, provenance and date fields.
    if result := score_audit(audit):
        data["score"] = result
    data["rows"] = report_rows(audit["rows"], current=current)
    data["unused_plugins"] = (audit.get("cleanup_plan") or {}).get("unused_plugins", []) if current else []
    if not current:
        data.pop("optimization", None)
    data["forms"] = list(selector())
    data["domains"] = question_page.domains()
    data["question_count"] = sum(d["count"] for d in data["domains"])
    return data


def build(folder, audit, filename="index.html"):
    if not audit.get("sanitized"):
        describe(folder, audit)
    assets = BASE / "assets"
    data = report_data(audit)
    template = (assets / "report.html").read_text("utf8")
    if audit.get("sanitized"):
        template = template.replace('data-benchmark="on"', 'data-benchmark="off"')
    else:
        question_page.build(folder / "questions.html")
    for key, file in (
        ("THEME", "theme.css"), ("STYLE", "report.css"), ("ICONS", "icons.html"),
        ("SCORE_STYLE", "score.css"), ("REPORT_JS", "report.js"),
        ("INVENTORY_JS", "inventory.js"), ("RUNNER_JS", "runner.js"),
    ):
        template = template.replace(f"__{key}__", (assets / file).read_text("utf8"))
    # Keep legacy and sanitized reports compact and free of local scoring data.
    scored = "score" in data
    for key, file in (
        ("COAST", "coast.html"), ("BANNER_STYLE", "banner.css"),
        ("BANNER", "banner.html"), ("SCORE_PANEL", "score.html"),
        ("SCORE_JS", "score.js"),
    ):
        include = not scored if key == "COAST" else scored
        content = (assets / file).read_text("utf8") if include else ""
        template = template.replace(f"__{key}__", content)
    if scored:
        image_bytes = (assets / "just-fries.png").read_bytes()
        image = base64.b64encode(image_bytes).decode("ascii")
        template = template.replace("__BRAND__", "data:image/png;base64," + image)
    head, tail = template.split("__DATA__")
    with (
        atomic_path(folder / filename) as tmp,
        tmp.open("w", encoding="utf8", newline="\n") as f,
    ):
        f.write(head)
        for chunk in record_chunks(data):
            f.write(chunk.replace("<", "\\u003c").replace(">", "\\u003e"))
        f.write(tail)
