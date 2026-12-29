"""Audit only the rollout created by the current Codex CLI trial."""

import json
import os
import re
from pathlib import Path

if __package__:
    from .health_common import actions, compound_command, norm, result_failed
    from .health_codex import ABSOLUTE, COMPACT_ENTRY, SKILL_INJECTION
    from .local_io import file_hash, read_json
else:
    from health_common import actions, compound_command, norm, result_failed
    from health_codex import ABSOLUTE, COMPACT_ENTRY, SKILL_INJECTION
    from local_io import file_hash, read_json


class PluginFallback(ValueError):
    """A session lost the entire remote catalog, possibly exposing bundled copies."""


def frozen_catalog(root):
    """Return verified paths and the selection, absent in ordinary full runs."""
    entries = read_json(root / "catalog.json")
    paths = {Path(x["path"]) for x in entries}
    if len(paths) != len(entries) or any(
        file_hash(Path(x["path"])) != x["sha256"]
        for x in entries
    ):
        raise ValueError("Skill inventory mismatch: frozen files changed")
    target = [x for x in entries if "name" in x]
    if target and len(target) != len(entries):
        raise ValueError("Incomplete Codex selection")
    return paths, target


def _context(path, *, target=None):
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
                    fragment = text.strip()
                    if fragment.startswith("<skill>"):
                        header = SKILL_INJECTION.match(fragment)
                        if not header or not fragment.endswith("</skill>"):
                            raise ValueError("Malformed Skill injection")
                        if target and header[2] and not any(
                            norm(header[2]) == norm(t["path"])
                            and header[1] in _aliases(t) for t in target
                        ):
                            raise ValueError("Unexpected Codex Skill injection path")
                        # The body can itself teach XML via nested <name> examples.
                        injected.append(header[1])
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


def _catalog(context):
    """Accept legacy, absolute and compact locators. Never drop a bad row."""
    roots = {}
    catalog = []
    for line in context.splitlines():
        line = line.strip().replace("\\", "/")
        roots.update(re.findall(r"\x60(r\d+)\x60 = \x60([^\x60]+)\x60", line))
        compact = COMPACT_ENTRY.fullmatch(line)
        locator = re.search(r"(?i)\(file:\s*(.+/SKILL\.md)\)$", line)
        if compact:
            name, alias, _ = compact.groups()
            if name in (".", "..") or not roots.get(alias):
                raise ValueError("Skill inventory mismatch: invalid compact locator")
            raw = f"{roots[alias]}/{name}/SKILL.md"
        elif locator and line.lower().count("(file:") == 1:
            raw = locator[1]
            alias, _, part = raw.partition("/")
            if re.fullmatch(r"r\d+", alias):
                if not roots.get(alias) or part.startswith("/") or ABSOLUTE.match(part):
                    raise ValueError("Skill inventory mismatch: unresolved root")
                raw = f"{roots[alias]}/{part}"
        elif "(file:" in line.lower() or re.search(r"^-\s+.*\s\[r\d+\]", line):
            raise ValueError("Skill inventory mismatch: unreadable locator")
        else:
            continue
        if not ABSOLUTE.match(raw) or ".." in raw.split("/") or "\0" in raw:
            raise ValueError("Skill inventory mismatch: invalid path")
        catalog.append(Path(raw))
    if len(set(catalog)) != len(catalog):
        raise ValueError("Skill inventory mismatch: duplicate paths")
    return catalog


def _aliases(item):
    name = item["name"]
    return {name, name.split(":", 1)[-1], Path(item["path"]).parent.name}


def inspect_session(root, arm, events):
    if not events or not isinstance(events[0].get("thread_id"), str):
        raise ValueError("Missing session ID")
    thread = events[0]["thread_id"]
    expected, target = frozen_catalog(root) if arm != "off" else (set(), None)
    context, injected = _context(session_path(thread), target=target)
    catalog = _catalog(context)
    actual = set(catalog)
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
    reads = read_paths(events, control=arm == "off")
    if arm == "off" and (injected or reads):
        raise ValueError("Unexpected Skill access in control")
    evidence = {
        "thread": thread,
        "count": len(catalog),
        "path_hashes_verified": True,
        "names": [p.parent.name for p in catalog],
        "injected": injected,
        "read_paths": reads,
    }
    if target:
        aliases = set().union(*map(_aliases, target))
        selected = {norm(t["path"]): t.get("alias", t["name"]) for t in target}
        if any(value not in aliases for value in injected):
            raise ValueError("Unexpected Codex Skill injection")
        # Check attempted and compound reads as in the control, but count
        # only standalone successful reads as evidence of actual use.
        def matched(path):
            if path.startswith("~/"):
                path = Path.home() / path[2:]
            if norm(path) not in selected:
                raise ValueError("Unexpected Codex Skill access outside selected path")
            return selected[norm(path)]

        for path in read_paths(events, control=True):
            matched(path)
        evidence.update(names=sorted(selected.values()),
                        confirmed=sorted({matched(path) for path in reads}))
    return evidence


_SHELL = re.compile(
    r"""(?ix)^\s*["']?(?:(?:[a-z]:)?/(?:[^"'\r\n]*/)?)?(?:pwsh|powershell|cmd|bash|zsh|sh)(?:\.exe)?["']?
        (?:\s+-(?:noprofile|nologo|noninteractive))*\s+(?:-command|-lc|-c|/c)\s+"""
)


def _command_payload(command):
    # Codex records both direct calls and shell-wrapped command strings.
    # Unwrap only a recognized executable, never eval a logged command.
    text = command.replace("\\", "/").strip()
    shell = _SHELL.match(text)
    if shell:
        text = text[shell.end():].strip()
        if len(text) >= 2 and text[0] in ("'", '"') and text[0] == text[-1]:
            quote = text[0]
            text = text[1:-1].replace(quote * 2, quote)
    return text


def command_failed(item):
    """Compress failure evidence into a flag, without retaining command output."""
    return bool(
        item.get("failed") or item.get("error")
        or item.get("status") in ("failed", "error", "aborted", "cancelled", "canceled")
        or result_failed(item.get("aggregated_output") or "")
    )


def read_paths(events, *, control=False):
    paths = set()
    for event in events:
        item = event.get("item", {})
        if (
            event.get("type") != "item.completed"
            or item.get("type") != "command_execution"
            or not isinstance(item.get("command"), str)
        ):
            continue
        cmd = _command_payload(item["command"])
        if "skill.md" not in cmd.lower():
            continue
        # A compound command's exit status is insufficient proof of a read.
        # In the control arm attempted access still invalidates the trial.
        if not control and (type(item.get("exit_code")) is not int or item["exit_code"] != 0
                            or command_failed(item) or compound_command(cmd)):
            continue
        commands = [cmd]
        if control and compound_command(cmd):
            commands = re.findall(r"""(?:[^;&|\r\n"']+|"[^"]*"|'[^']*')+""", cmd)
        for command in commands:
            for path in actions(command, Path("~"), "."):
                # Keep original Windows spelling and $skill placeholders for the
                # historic report reader, which uses the folder as the display name.
                original = re.search(re.escape(path), command, re.IGNORECASE)
                paths.add(original[0] if original else path)
    return sorted(paths)
