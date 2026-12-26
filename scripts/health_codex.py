"""Offline Codex rollout parser: catalog visibility, context budget, and verified reads."""

import json
import posixpath
import re
from pathlib import Path

if __package__:
    from .health_common import (
        LOG_ERRORS,
        actions,
        bench,
        compound_command,
        contents,
        norm,
        result_failed,
        result_ok,
        stamp,
    )
else:
    from health_common import (
        LOG_ERRORS,
        actions,
        bench,
        compound_command,
        contents,
        norm,
        result_failed,
        result_ok,
        stamp,
    )

CODEX_BUDGET_RE = re.compile(
    r"(?i)Exceeded skills context budget\.?"
    r"(?:.*?(all skill descriptions were removed))?"
    r"(?:.*?(\d+)\s+additional skill(?: was|s were) not included)?"
)
_CODEX_RESPONSE_RE = re.compile(
    rb"skill\.md|<skill>|Available skills|Host skills update", re.I
)
CATALOG_ENTRY = re.compile(
    r"(?i)^- (?:\S+|[^:]+?):[ \t]*(.*?)\(file: (.+[\\/]SKILL\.md)\)\s*$"
)
COMPACT_ENTRY = re.compile(r"^- (?:[^\s:]+:)?([^\s:/\\]+) \[(r\d+)\](?::\s*(.*))?$")
ABSOLUTE = re.compile(r"^(?:[a-zA-Z]:/|/)")
SKILL_INJECTION = re.compile(
    r"<skill>\s*<name>([^<\n]+)</name>(?:\s*<path>([^<\n]+)</path>)?"
)


def _shell_command(argv):
    """Recover a shell -c/-Command payload or an explicitly invoked file reader."""
    if not argv or not all(isinstance(arg, str) for arg in argv):
        return ""
    runner = norm(argv[0]).rsplit("/", 1)[-1].lower().removesuffix(".exe")
    if runner in ("bash", "sh", "zsh", "pwsh", "powershell", "cmd"):
        for i, flag in enumerate(argv[1:-1], start=1):
            if flag.lower() in ("-c", "-lc", "-command", "/c"):
                return argv[i + 1]
    if runner in ("cat", "head", "more", "type", "get-content", "sed"):
        return " ".join([runner, *argv[1:]])
    return ""


def visibility_defaults():
    return dict(
        timestamp="",
        omit_descriptions=None,
        budget_tokens=None,
        budget_chars=None,
        used_tokens=None,
        used_chars=None,
        omitted_count=None,
        warning="",
        descriptions_present=None,
        description_by_path={},
        hidden_names=set(),
    )


class CodexSession:
    """Keep catalog, budget and pending reads within a single thread."""

    def __init__(self, audit, meta, sid):
        self.audit = audit
        self.sid = sid
        self.cwd = meta.get("cwd", "")
        self.main = not meta.get("parent_thread_id")
        self.start = meta.get("subagent_history_start_ordinal")
        self.pending = {}
        self.available = {}
        self.roots = {}
        self.paths = []
        self.visibility = visibility_defaults()
        self.has_signal = False

    def world(self, payload):
        if not payload.get("full"):
            return False
        state = payload.get("state") or {}
        host = state.get("host_skills") or {}
        if not host:
            host = state.get("skills") or {}
        if not (host.get("entries") or host.get("instructionsSent")):
            return False
        vis = self.visibility
        omitted = host.get("omitDescriptions")
        vis["omit_descriptions"] = omitted if isinstance(omitted, bool) else None
        usage = host.get("usage") or {}
        allocation = (state.get("cloud_skills") or {}).get("allocation") or {}
        budget = allocation.get("totalBudget") or {}
        for key, value in (
            ("used_tokens", usage.get("tokens")),
            ("used_chars", usage.get("characters")),
            ("budget_tokens", budget.get("tokens")),
            ("budget_chars", budget.get("characters")),
        ):
            vis[key] = value if type(value) is int and value >= 0 else None
        vis["hidden_names"] = {
            str(k).casefold()
            for k, v in (host.get("entries") or {}).items()
            if isinstance(v, dict) and v.get("shown") is False
        }
        return True

    def warning(self, event, payload):
        if payload.get("type") in ("user_message", "agent_message"):
            return False
        message = (
            (event.get("item") or {}).get("message")
            or payload.get("message")
            or (payload.get("item") or {}).get("message")
        )
        match = CODEX_BUDGET_RE.search(message) if isinstance(message, str) else None
        if not match:
            return False
        vis = self.visibility
        vis["warning"] = message[match.start():match.start() + 240]
        if match[1]:
            vis["omit_descriptions"] = True
        vis["omitted_count"] = int(match[2]) if match[2] else None
        return True

    def catalog(self, text):
        if re.search(r"(?m)^## (?:Cloud|Executor) skills\b", text) and "## Host skills" not in text:
            return False
        full = "Available skills" in text
        if not full and "Host skills update" not in text:
            return False
        if full:
            self.roots.clear()
            self.available.clear()
            self.paths = []
            self.visibility["description_by_path"] = {}
            self.visibility["descriptions_present"] = None
        self.roots.update(re.findall(r"\x60(r\d+)\x60 = \x60([^\x60]+)\x60", text))
        # Resolve the locator once, at emission time. An update may remap an alias.
        changed = False
        for line in text.splitlines():
            regular = CATALOG_ENTRY.match(line)
            compact = COMPACT_ENTRY.match(line) if not regular else None
            if regular:
                desc, raw = regular.groups()
                raw = raw.replace("\\", "/")
                alias, _, part = raw.partition("/")
                if re.fullmatch(r"r\d+", alias):
                    if alias not in self.roots or part.startswith("/"):
                        continue
                    raw = posixpath.join(self.roots[alias], part)
            elif compact:
                name, alias, desc = compact.groups()
                if alias not in self.roots or name in (".", ".."):
                    continue
                raw = posixpath.join(self.roots[alias], name, "SKILL.md")
            else:
                continue
            raw = raw.replace("\\", "/")
            if not ABSOLUTE.match(raw) or ".." in raw.split("/") or "\0" in raw:
                continue
            key = norm(raw)
            self.available[key] = Path(raw)
            self.visibility["description_by_path"][key] = bool((desc or "").strip())
            changed = True
        if not changed:
            return False
        self.paths = list(self.available.values())
        self.visibility["descriptions_present"] = any(self.visibility["description_by_path"].values())
        return True

    def request(self, item, cid, day):
        if item.get("name") not in (
            None, "exec_command", "shell_command", "shell", "exec", "functions.exec",
            "functions.exec_command", "functions.shell_command", "functions.shell",
        ):
            return
        cwd = self.cwd
        value = item.get("input", item.get("arguments", ""))
        if item["type"] == "function_call" and isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                pass
        if isinstance(value, dict):
            workdir = value.get("workdir") or value.get("cwd")
            if isinstance(workdir, str):
                workdir = workdir.replace("\\", "/")
                cwd = workdir if ABSOLUTE.match(workdir) else posixpath.join(norm(cwd), workdir)
            value = value.get("cmd", value.get("command", ""))
        if isinstance(value, list):
            value = _shell_command(value)
        if not isinstance(value, str) or "skill.md" not in value.lower():
            return
        if bench(value) and ("/runs/" in norm(value).lower() or "public-probe/" in norm(value).lower()):
            return
        targets = set(actions(value, self.audit.home, cwd))
        if targets:
            self.pending[cid] = day, targets, compound_command(value)

    def response(self, item, cid, day):
        started, targets, compound = self.pending.pop(cid)
        out = contents(item.get("output"))
        ok = result_ok(out)
        if not ok and result_failed(out):
            return
        for target in targets:
            evidence = (self.sid, cid, target)
            if evidence in self.audit.calls:
                continue
            self.audit.calls.add(evidence)
            confirmed = ok and not compound and (
                len(targets) == 1
                or re.search(
                    r'(?i)\bname:\s*["\x27]?' + re.escape(Path(target).parent.name) + r"\b",
                    out,
                )
            )
            kind = "读取成功" if confirmed else "读取线索"
            self.audit.events.append(("Codex", self.sid, day or started, target, kind))

    def accept(self, event):
        kind = event.get("type")
        payload = event.get("payload", {})
        when = event.get("timestamp", "")
        if self.main and kind == "world_state":
            signal = self.world(payload)
        elif self.main and kind in ("item.completed", "event_msg"):
            signal = self.warning(event, payload)
        elif kind == "response_item":
            event_type = payload.get("type")
            if event_type == "message" and payload.get("role") == "developer":
                signal = self.main and self.catalog(contents(payload.get("content")))
            else:
                if self.start and event.get("ordinal", 0) < self.start:
                    return
                cid = payload.get("call_id")
                if event_type == "message" and payload.get("role") == "user":
                    text = contents(payload.get("content")).lstrip()
                    if text.startswith("<skill>") and text.rstrip().endswith("</skill>"):
                        for name, path in SKILL_INJECTION.findall(text):
                            target = norm(path)
                            if target and ABSOLUTE.match(target) and target.lower().endswith("/skill.md"):
                                self.audit.events.append(
                                    ("Codex", self.sid, stamp(when), target, "显式注入")
                                )
                            elif not path:
                                self.audit.events.append(
                                    ("Codex", self.sid, stamp(when), name, "注入线索")
                                )
                elif event_type in ("custom_tool_call", "function_call") and cid:
                    self.request(payload, cid, stamp(when))
                elif (
                    event_type in ("custom_tool_call_output", "function_call_output")
                    and cid in self.pending
                ):
                    self.response(payload, cid, stamp(when))
                return
        else:
            return
        if signal:
            self.has_signal = True
            self.visibility["timestamp"] = max(str(when), self.visibility["timestamp"])

    def parse(self, stream, stats):
        for line in stream:
            if b'"response_item"' in line:
                if not (
                    b"SKILL.md" in line
                    or b"skill.md" in line
                    or b"Skill.md" in line
                    or b"<skill>" in line
                    or b"Available skills" in line
                    or b"Host skills update" in line
                    or (self.pending and b'call_output"' in line)
                    or ((b".md" in line or b".MD" in line) and _CODEX_RESPONSE_RE.search(line))
                ):
                    continue
            elif (
                b'"world_state"' not in line
                and b"Exceeded skills context budget" not in line
            ):
                continue
            try:
                self.accept(json.loads(line))
            except LOG_ERRORS:
                stats["errors"] += 1


class _CodexCollector:
    """Thread-safe sink for isolated single-file Codex parsing."""

    def __init__(self, home):
        self.home = home
        self.events = []
        self.calls = set()


def _serialize_vis(vis):
    return {
        **vis,
        "hidden_names": sorted(vis.get("hidden_names") or ()),
    }


def _deserialize_vis(vis):
    return {
        **visibility_defaults(),
        **vis,
        "hidden_names": set(vis.get("hidden_names") or ()),
    }


def _parse_codex_file(path, home):
    try:
        with path.open("rb", buffering=128 * 1024) as stream:
            first = stream.readline()
            meta = json.loads(first).get("payload", {})
            if bench(meta.get("cwd", "")):
                return {"ok": True, "excluded": True}
            thread = meta.get("id") or path.stem
            sid = str(meta.get("session_id") or thread)
            day = stamp(meta.get("timestamp"))
            sink = _CodexCollector(home)
            local_stats = {"errors": 0}
            session = CodexSession(sink, meta, sid)
            session.parse(stream, local_stats)
            return {
                "ok": True,
                "excluded": False,
                "thread": str(thread),
                "cwd": session.cwd,
                "sid": sid,
                "day": day,
                "events": [list(e) for e in sink.events],
                "calls": [list(c) for c in sink.calls],
                "has_signal": session.has_signal,
                "visibility": _serialize_vis(session.visibility),
                "paths": [str(p) for p in session.paths],
                "errors": local_stats["errors"],
            }
    except (*LOG_ERRORS, OSError):
        return {"ok": False}
