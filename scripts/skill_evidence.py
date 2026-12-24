"""Audit only the rollout created by the current Codex CLI trial."""

import json
import os
import re
from pathlib import Path

if __package__:
    from .local_io import file_hash, read_json
else:
    from local_io import file_hash, read_json


class PluginFallback(ValueError):
    """A session lost the entire remote catalog, possibly exposing bundled copies."""


def frozen_paths(root):
    entries = read_json(root / "catalog.json")
    paths = {Path(x["path"]) for x in entries}
    if len(paths) != len(entries) or any(
        file_hash(Path(x["path"])) != x["sha256"]
        for x in entries
    ):
        raise ValueError("Skill inventory mismatch: frozen files changed")
    return paths


def _context(path):
    """Validate the entire JSONL, retaining only catalog text and explicit injections."""
    developer = []
    injected = []
    saw_user = False
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            event = json.loads(line)
            if event["type"] != "response_item":
                continue
            item = event["payload"]
            if item.get("type") != "message":
                continue
            role = item.get("role")
            if role not in ("developer", "user"):
                continue
            for part in item.get("content", []):
                if not isinstance(part, dict):
                    continue
                text = part.get("text", "")
                if not isinstance(text, str):
                    raise ValueError("Invalid message text")
                if role == "developer":
                    developer.append(text)
                else:
                    saw_user = True
                    if text.startswith("<skill>"):
                        injected.extend(re.findall(r"<name>([^<]+)</name>", text))
    context = "\n".join(developer)
    if not context or not saw_user:
        raise ValueError("Incomplete trace")
    return context, injected


def session_path(thread):
    if not isinstance(thread, str) or not re.fullmatch(r"[a-f0-9-]{36}", thread):
        raise ValueError("Invalid session ID")
    base = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    paths = list((base / "sessions").glob("*/*/*/*" + thread + ".jsonl"))
    if len(paths) != 1:
        raise ValueError("Missing or ambiguous session")
    return paths[0]


def inspect_session(root, arm, events):
    if not events or not isinstance(events[0].get("thread_id"), str):
        raise ValueError("Missing session ID")
    thread = events[0]["thread_id"]
    context, injected = _context(session_path(thread))
    roots = dict(re.findall(r"\x60(r\d+)\x60 = \x60([^\x60]+)\x60", context))
    catalog = []
    for alias, part in re.findall(r"\(file: (r\d+)/(.+?/SKILL.md)\)", context):
        if alias not in roots:
            raise ValueError("Skill inventory mismatch: unresolved root")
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
