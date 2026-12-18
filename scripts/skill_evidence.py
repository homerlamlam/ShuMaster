"""Audit only the rollout created by the current Codex CLI trial."""

import hashlib
import json
import re
from pathlib import Path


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
    expected = (
        {
            Path(x["path"]): x["sha256"]
            for x in json.loads((root / "catalog.json").read_bytes())
        }
        if arm != "off"
        else {}
    )
    if (
        set(catalog) != set(expected)
        or len(catalog) != len(expected)
        or context.count("(file: ") != len(catalog)
        or any(
            hashlib.sha256(p.read_bytes()).hexdigest() != h for p, h in expected.items()
        )
    ):
        raise ValueError(
            f"Skill inventory mismatch {len(catalog)} vs {len(expected)}: {set(catalog) ^ set(expected)}"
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
