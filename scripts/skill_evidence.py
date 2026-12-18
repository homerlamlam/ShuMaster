"""Audit only the rollout created by the current Codex CLI trial."""

import hashlib
import json
import re
from pathlib import Path


class PluginFallback(ValueError):
    """A session lost the entire remote catalog, possibly exposing bundled copies."""


def frozen_paths(root):
    entries = json.loads((root / "catalog.json").read_bytes())
    paths = {Path(x["path"]) for x in entries}
    if len(paths) != len(entries) or any(
        hashlib.sha256(Path(x["path"]).read_bytes()).hexdigest() != x["sha256"]
        for x in entries
    ):
        raise ValueError("Skill inventory mismatch: frozen files changed")
    return paths


def inspect_session(root, arm, events):
    thread = events[0]["thread_id"]
    if not re.fullmatch(r"[a-f0-9-]{36}", thread):
        raise ValueError("Invalid session ID")
    paths = list((Path.home() / ".codex/sessions").glob("*/*/*/*" + thread + ".jsonl"))
    if len(paths) != 1:
        raise ValueError("Missing or ambiguous session")
    messages = [json.loads(l) for l in paths[0].read_text("utf8").splitlines()]
    texts = [
        (e["payload"].get("role"), c.get("text", ""))
        for e in messages
        if e["type"] == "response_item" and e["payload"].get("type") == "message"
        for c in e["payload"].get("content", [])
        if isinstance(c, dict)
    ]
    context = "\n".join(s for role, s in texts if role == "developer")
    if not context or not any(role == "user" for role, _ in texts):
        raise ValueError("Incomplete trace")
    roots = dict(re.findall(r"\x60(r\d+)\x60 = \x60([^\x60]+)\x60", context))
    catalog = []
    for alias, part in re.findall(r"\(file: (r\d+)/(.+?/SKILL.md)\)", context):
        catalog.append(Path(roots[alias]) / part)
    expected = frozen_paths(root) if arm != "off" else set()
    actual = set(catalog)
    if len(actual) != len(catalog) or context.count("(file: ") != len(catalog):
        raise ValueError("Skill inventory mismatch: duplicate or unreadable paths")
    if actual != expected:
        remote = {p for p in expected if "openai-curated-remote" in p.parts}
        extra = actual - expected
        error = ValueError
        if (remote and expected - actual == remote and all(
            "openai-bundled" in p.parts and p.parent.name in {q.parent.name for q in remote}
            for p in extra
        )):
            error = PluginFallback
        raise error(
            f"Skill inventory mismatch {len(actual)} vs {len(expected)}: "
            f"missing {len(expected - actual)}, unexpected {len(extra)}"
        )
    injected = [
        n
        for role, s in texts
        if role == "user" and s.startswith("<skill>")
        for n in re.findall(r"<name>([^<]+)</name>", s)
    ]
    reads = read_paths(events)
    if arm == "off" and (injected or reads):
        raise ValueError("Unexpected Skill access in control")
    return {
        "thread": thread,
        "count": len(catalog),
        "path_hashes_verified": True,
        "names": [p.parent.name for p in catalog],
        "injected": injected,
        "read_paths": reads,
    }


def read_paths(events):
    paths = set()
    for event in events:
        item = event.get("item", {})
        if (
            event["type"] != "item.completed"
            or item.get("type") != "command_execution"
            or item.get("exit_code") != 0
        ):
            continue
        cmd = item["command"].replace("\\", "/")
        if re.search(
            r"\b(Get-Content|cat|type|read_text|open|head|more)\b", cmd, re.IGNORECASE
        ):
            paths.update(
                re.findall(r"(?i)(?:[a-z]:/|/|~/)[^'\x22\r\n;]*?/SKILL\.md\b", cmd)
            )
    return sorted(paths)
