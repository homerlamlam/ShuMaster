"""Client-specific skill discovery and offline session/log parsers."""

import datetime as dt
import json
import os
import re
from pathlib import Path

if __package__:
    from .local_profile import folder_profiles
else:
    from local_profile import folder_profiles

CODEX_BUDGET_RE = re.compile(
    r"(?i)Exceeded skills context budget\.?"
    r"(?:.*?(all skill descriptions were removed))?"
    r"(?:.*?(\d+)\s+additional skills were not included)?"
)
AGY_SKILL_RE = re.compile(r"(?m)^- [^\s(\n]+\s+\(([^)\n]+?[\\/]SKILL\.md)\):")

WORKSPACE_SKILL_DIRS = (
    (".agents/skills", "共享"),
    (".codex/skills", "Codex"),
    (".claude/skills", "Claude Code"),
    (".cursor/skills", "Cursor"),
    (".gemini/skills", "Gemini CLI"),
    (".cline/skills", "Cline"),
    (".roo/skills", "Roo Code"),
    (".opencode/skills", "OpenCode"),
)


def norm(x):
    path = str(x).replace("\\", "/").casefold()
    return re.sub("/+", "/", path) if "//" in path else path


def bench(x):
    v = "/" + norm(x).strip("/") + "/"
    return bool(
        re.search(
            r"/(?:\.cli-native|pilot30|advanced-v2|official13|work27|review27|skill-ab|tri-replay|benchmark-research)/|/runs/[^/]+/(?:on|off)/|/skillbench30/runs/|/shumaster[^/]*/runs/|/shunative/runs/",
            v,
        )
    )


def stamp(x):
    try:
        return (
            dt.datetime.fromisoformat(str(x).replace("Z", "+00:00"))
            .astimezone()
            .date()
            .isoformat()
        )
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def contents(v):
    if isinstance(v, list):
        return "\n".join(
            t.get("text", "")
            for t in v
            if isinstance(t, dict) and isinstance(t.get("text"), str)
        )
    return v if isinstance(v, str) else ""


def logical(x):
    # Same plugin across upgrades; keep its registry and plugin identity.
    return re.sub(
        r"(/plugins/cache/[^/]+/[^/]+)/[^/]+/skills/", r"\1/*/skills/", norm(x)
    )


def read_only_open(tail):
    # Only count calls with a known read mode. Never evaluate recorded code.
    return (
        re.match(
            r"""(?x)["']\s*
        (?:,\s*(?:mode\s*=\s*)?["'](?:r[bt]?|[bt]r)["']\s*)?
        (?:,\s*(?:encoding|errors|newline|buffering)\s*=\s*[^,)]+)*
        ,?\s*\)""",
            tail,
        )
        is not None
    )


def actions(cmd, home, cwd):
    cmd = re.sub("/+", "/", str(cmd).replace(chr(92), "/"))
    cmd = re.sub(
        r"(?i)(?:\$env:USERPROFILE|\$HOME|~)(?=/)", lambda _: home.as_posix(), cmd
    )
    # Require an actual read operation, never a directory listing, path mention or file write.
    for m in re.finditer(
        r"""(?ix)\b(?:
            (?:Get-Content|cat|type|head|more)\s+
            (?:(?:-literalpath|-path|-raw|-encoding\s+\w+|-n\s+\d+)\s+)*
            |(?:Get-Content|cat|readfileSync|readfile|open|path)\s*\(\s*[ru]?(?=["'])
        )
        (?P<quote>["'\x60]?)
        (?P<path>[^"'\x60\r\n;|<>]{1,400}?/SKILL\.md)
        (?=$|[\s"'\x60,);|&<>])""",
        cmd,
    ):
        raw = m["path"].strip()
        if "(" in raw or ")" in raw or "=" in raw:
            continue
        if m["quote"] and not cmd.startswith(m["quote"], m.end()):
            continue
        if re.search(
            r"""(?i)\b(?:(?:echo|write-output|write-host)\s+["']?|print\s*\(\s*["'])[ \t]*$""",
            cmd[max(0, m.start() - 80) : m.start()],
        ):
            continue
        if re.match(r"(?i)open\b", m[0]) and not read_only_open(
            cmd[m.end() : m.end() + 512]
        ):
            continue
        if re.match(r"(?i)path\s*\(", m[0]) and not re.match(
            r"""["']\s*\)\.read_(?:text|bytes)""", cmd[m.end() :]
        ):
            continue
        p = Path(raw)
        if not p.is_absolute():
            p = Path(cwd) / p
        yield norm(os.path.normpath(p))


def result_ok(out):
    head = out[:1800]
    if re.search(
        r"(?i)script failed|aborted by user|access is denied|cannot find path|permission denied|(?:exit code: |exit_code.{1,4}|exited with code )[1-9]",
        head,
    ):
        return False
    return bool(
        re.search(r"(?i)(?:exit code: |exit_code.{1,4}|exited with code )0\b", head)
        or (
            "Script completed" in head
            and re.search(r"(?i)\b(?:name|description)\s*:", head)
        )
    )


LOG_ERRORS = (ValueError, TypeError, KeyError, AttributeError, RecursionError)
CATALOG_ENTRY = re.compile(
    r"(?m)^- ([^\s:\n]+(?::[^\s:\n]+)*|[^:\n]+?):[ \t]*([^\n]*?)"
    r"\(file: (r\d+)/([^\n]+?/SKILL\.md)\)"
)


def visibility_defaults():
    return dict(
        timestamp="", omit_descriptions=None, budget_tokens=None,
        used_tokens=None, used_chars=None, omitted_count=None, warning="",
        descriptions_present=None, hidden_names=set(),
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
        if not host.get("entries"):
            host = state.get("skills") or {}
        if not (host.get("entries") or host.get("instructionsSent")):
            return False
        vis = self.visibility
        if isinstance(host.get("omitDescriptions"), bool):
            vis["omit_descriptions"] = host["omitDescriptions"]
        usage = host.get("usage") or {}
        allocation = (state.get("cloud_skills") or {}).get("allocation") or {}
        budget = allocation.get("totalBudget") or {}
        for key, value in (("used_tokens", usage.get("tokens")),
                           ("used_chars", usage.get("characters")),
                           ("budget_tokens", budget.get("tokens"))):
            if type(value) is int:
                vis[key] = value
        vis["hidden_names"] = {
            str(k).casefold() for k, v in (host.get("entries") or {}).items()
            if isinstance(v, dict) and v.get("shown") is False
        }
        return True

    def warning(self, event, payload):
        message = ((event.get("item") or {}).get("message") or payload.get("message")
                   or (payload.get("item") or {}).get("message"))
        match = CODEX_BUDGET_RE.search(message) if isinstance(message, str) else None
        if not match:
            return False
        vis = self.visibility
        vis["warning"] = message[:240]
        if match[1]:
            vis["omit_descriptions"] = True
        if match[2]:
            vis["omitted_count"] = int(match[2])
        return True

    def catalog(self, text):
        if "(file: r" not in text:
            return False
        if "Available skills" in text:
            self.roots.clear()
            self.available.clear()
        elif "Host skills update" not in text:
            return False
        self.roots.update(re.findall(r"\x60(r\d+)\x60 = \x60([^\x60]+)\x60", text))
        for label, desc, alias, part in CATALOG_ENTRY.findall(text):
            self.available[label, alias] = (part, bool(desc.strip()))
        paths = [Path(self.roots[a]) / part
                 for (_, a), (part, _) in self.available.items() if a in self.roots]
        if not paths:
            return False
        self.paths = paths
        self.visibility["descriptions_present"] = any(v[1] for v in self.available.values())
        return True

    def request(self, item, cid, day):
        value = item.get("input", item.get("arguments", ""))
        if item["type"] == "function_call" and isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                pass
        if isinstance(value, dict):
            value = value.get("cmd", value.get("command", ""))
        if not isinstance(value, str) or "skill.md" not in value.lower():
            return
        if bench(value) and ("/runs/" in norm(value) or "public-probe/" in norm(value)):
            return
        targets = set(actions(value, self.audit.home, self.cwd))
        if targets:
            self.pending[cid] = day, targets

    def response(self, item, cid, day):
        started, targets = self.pending.pop(cid)
        out = contents(item.get("output"))
        ok = result_ok(out)
        if not ok and ("failed" in out[:150].lower() or "aborted" in out[:100].lower()):
            return
        for target in targets:
            evidence = (self.sid, cid, target)
            if evidence in self.audit.calls:
                continue
            self.audit.calls.add(evidence)
            confirmed = ok and (len(targets) == 1 or re.search(
                r'(?i)\bname:\s*["\x27]?' + re.escape(Path(target).parent.name) + r"\b", out
            ))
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
                    if text.startswith("<skill>"):
                        for name in re.findall(r"<name>([^<\n]+)</name>", text):
                            self.audit.events.append(("Codex", self.sid, stamp(when), name, "显式注入"))
                elif event_type in ("custom_tool_call", "function_call") and cid:
                    self.request(payload, cid, stamp(when))
                elif event_type in ("custom_tool_call_output", "function_call_output") and cid in self.pending:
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
                if not (b"SKILL.md" in line or b"<skill>" in line
                        or b'function_call"' in line or b'custom_tool_call"' in line
                        or b"Available skills" in line or b"Host skills update" in line
                        or (self.pending and b'call_output"' in line)):
                    continue
            elif b'"world_state"' not in line and b"Exceeded skills context budget" not in line:
                continue
            try:
                self.accept(json.loads(line))
            except LOG_ERRORS:
                stats["errors"] += 1


class ClientScannerMixin:
    def codex(self):
        stats = self.stats["Codex"]
        latest = None
        for folder in ("sessions", "archived_sessions"):
            for path in (self.cod / folder).rglob("*.jsonl"):
                try:
                    with path.open("rb", buffering=128 * 1024) as stream:
                        meta = json.loads(stream.readline()).get("payload", {})
                        if bench(meta.get("cwd", "")):
                            stats["excluded"] += 1
                            continue
                        thread = meta.get("id") or path.stem
                        if thread in self.seen:
                            stats["duplicates"] = stats.get("duplicates", 0) + 1
                            continue
                        self.seen.add(thread)
                        sid = str(meta.get("session_id") or thread)
                        self.sources_by_thread.add(sid)
                        stats["scanned"] += 1
                        day = stamp(meta.get("timestamp"))
                        if day:
                            self.dates.append(day)
                            self.client_dates["Codex"].append(day)
                        session = CodexSession(self, meta, sid)
                        session.parse(stream, stats)
                except (*LOG_ERRORS, OSError):
                    stats["errors"] += 1
                    continue
                if not session.has_signal:
                    continue
                # A newer warning without a catalog cannot describe an older thread.
                vis = session.visibility
                rank = bool(session.paths), vis["timestamp"], str(thread)
                if latest is None or rank > latest:
                    latest = rank
                    self.codex_vis = vis
                    if session.paths:
                        self.desktop = vis["timestamp"], session.paths

    def _add_folder(self, base, kind, client, plugin=""):
        try:
            for entry in folder_profiles(base):
                if entry is None:
                    self.errors += 1
                    continue
                path, canonical, details = entry
                self.add(path, kind, client, plugin, canonical=canonical, details=details)
        except (OSError, RuntimeError):
            self.errors += 1

    def discover(self, workspace=None):
        ws = Path(workspace).resolve() if workspace is not None else self.workspace
        for base, client in [
            (self.home / ".agents/skills", "共享"),
            (self.home / ".config/opencode/skills", "OpenCode"),
            (self.home / ".qwen/skills", "Qwen Code"),
            (self.home / ".kimi/skills", "Kimi CLI"),
            (self.home / ".cursor/skills", "Cursor"),
            (self.home / ".cline/skills", "Cline"),
            (self.home / ".roo/skills", "Roo Code"),
            (self.cod / "skills", "Codex"),
            (self.claude_dir / "skills", "Claude Code"),
            (self.gem / "skills", "Gemini CLI"),
            (self.gem / "config/skills", "Antigravity"),
            (self.agy / "skills", "Antigravity"),
            (self.gem / "antigravity/skills", "Antigravity"),
        ]:
            self._add_folder(base, "个人", client)
        if ws is not None and ws.is_dir():
            for rel, client in WORKSPACE_SKILL_DIRS:
                self._add_folder(ws / rel, "项目", client)
        for base, client in [
            (self.cod / "skills/.system", "Codex"),
            (self.agy / "builtin/skills", "Antigravity"),
        ]:
            self._add_folder(base, "系统", client)
        cache = self.cod / "plugins/cache"
        prefix = norm(cache) + "/"
        for f in self.desktop[1]:
            name = norm(f)
            if name.startswith(prefix) and f.is_relative_to(cache):
                rel = f.relative_to(cache).parts
                if len(rel) >= 5 and ".." not in rel:
                    self.add(f, "插件", "Codex", rel[1])
            key = self.alias.get(name)
            if key:
                self.files[key]["desktop"] = True
        # With no prior desktop catalog, limit plugin scanning to explicitly enabled entries.
        if not self.desktop[1] and (self.cod / "config.toml").is_file():
            import tomllib

            try:
                with (self.cod / "config.toml").open("rb") as f:
                    plugins = tomllib.load(f).get("plugins", {})
                for pid, opts in plugins.items():
                    name, _, registry = pid.partition("@")
                    if not opts.get("enabled") or not re.fullmatch(
                        r"[\w-][\w.-]*@[\w-][\w.-]*", pid
                    ):
                        continue
                    p = cache / registry / name
                    versions = [v for v in p.glob("*/skills") if v.is_dir()]
                    if versions:
                        newest = max(versions, key=lambda v: v.stat().st_mtime)
                        self._add_folder(newest, "插件", "Codex", name)
            except (OSError, ValueError, TypeError, AttributeError):
                self.errors += 1
        claude = self.claude_dir / "plugins/installed_plugins.json"
        if claude.is_file():
            try:
                for k, specs in json.loads(claude.read_bytes())["plugins"].items():
                    for spec in specs:
                        p = Path(spec["installPath"])
                        if p.is_relative_to(claude.parent) and ".." not in p.parts:
                            self._add_folder(p / "skills", "插件", "Claude Code", k.split("@")[0])
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.errors += 1

    def _gemini(self, stream, path, stats):
        data = json.load(stream)
        if bench(data.get("cwd", "")):
            return False
        sid = data.get("sessionId", path.stem)
        if not isinstance(sid, (str, int)) or not sid:
            raise ValueError("Invalid Gemini session ID")
        first = ""
        for message in data.get("messages", []):
            if not isinstance(message, dict) or not isinstance(message.get("toolCalls", []), list):
                stats["errors"] += 1
                continue
            date = stamp(message.get("timestamp"))
            if date and (not first or date < first):
                first = date
            for call in message.get("toolCalls", []):
                if not isinstance(call, dict):
                    stats["errors"] += 1
                elif call.get("status") in ("success", "completed"):
                    self.tool("Gemini CLI", sid, date, call.get("name"), call.get("args"))
        first = first or dt.date.fromtimestamp(path.stat().st_mtime).isoformat()
        self.client_dates["Gemini CLI"].append(first)
        return True

    def _claude(self, stream, path, stats):
        # A late benchmark marker excludes the entire file, so defer its hits.
        pending, hits, first = {}, [], ""
        for line in stream:
            if not line.strip():
                continue
            try:
                event = json.loads(line)
                if bench(event.get("cwd", "")):
                    return False
                date = stamp(event.get("timestamp"))
                if date and (not first or date < first):
                    first = date
                sid = event.get("sessionId", path.stem)
                if not isinstance(sid, (str, int)) or not sid:
                    raise ValueError("Invalid Claude session ID")
                content = event.get("message", {}).get("content", [])
                if not isinstance(content, list):
                    continue
            except LOG_ERRORS:
                stats["errors"] += 1
                continue
            for part in content:
                if not isinstance(part, dict):
                    continue
                kind = part.get("type")
                if kind not in ("tool_use", "tool_result"):
                    continue
                token = part.get("id" if kind == "tool_use" else "tool_use_id")
                if not isinstance(token, str) or not token:
                    stats["errors"] += 1
                    continue
                if kind == "tool_use":
                    pending[token] = sid, date, part.get("name"), part.get("input")
                else:
                    call = pending.pop(token, None)
                    if call and not part.get("is_error"):
                        hits.append(call)
        if first:
            self.client_dates["Claude Code"].append(first)
        for args in hits:
            self.tool("Claude Code", *args)
        return True

    def other(self):
        # Structured tool events only. Neither user text nor a catalogue is usage.
        for client, folder, pattern, parse in [
            ("Claude Code", self.claude_dir / "projects", "**/*.jsonl", self._claude),
            ("Gemini CLI", self.gem / "tmp", "*/chats/session-*.json", self._gemini),
        ]:
            stats = self.stats[client]
            for path in folder.glob(pattern):
                if bench(path):
                    stats["excluded"] += 1
                    continue
                try:
                    with path.open("rb") as stream:
                        included = parse(stream, path, stats)
                    stats["scanned" if included else "excluded"] += 1
                except (*LOG_ERRORS, OSError, OverflowError):
                    stats["errors"] += 1
        stats = self.stats["Antigravity"]
        for f in (self.agy / "conversations").glob("*.db"):
            import sqlite3

            try:
                conv_mtime = dt.datetime.fromtimestamp(f.stat().st_mtime).isoformat()
                conv_date = conv_mtime[:10]
                # Read-only snapshot of local 1.5.x tool payloads. The schema is not a public API.
                db = sqlite3.connect(
                    f.absolute().as_uri() + "?mode=ro&immutable=1", uri=True
                )
                try:
                    excluded = False
                    signals = set()
                    for tp, status, raw in db.execute(
                        "select step_type,status,step_payload from steps where step_type in (14,132)"
                    ):
                        if not isinstance(raw, bytes):
                            continue
                        if re.search(
                            rb"(?i)(?:[/\\]+runs[/\\]+[\w-]+[/\\]+(?:on|off)[/\\]+|[/\\]+\.cli-native[/\\]+|[/\\]+(?:on|off)[/\\]+probe-[\da-f]{8,})",
                            raw,
                        ):
                            excluded = True
                            break
                        if (
                            tp == 132
                            and status == 3
                            and b"read_file" in raw
                            and b"skill.md" in raw.lower()
                        ):
                            text = norm(raw.decode("utf8", "ignore"))
                            for key in self.alias:
                                if key in text:
                                    signals.add(key)
                    if excluded:
                        stats["excluded"] += 1
                        continue
                    stats["scanned"] += 1
                    self.client_dates["Antigravity"].append(conv_date)
                    for key in signals:
                        self.events.append(
                            ("Antigravity", f.stem, conv_date, key, "读取线索")
                        )
                    has_gm = bool(
                        db.execute(
                            "select 1 from sqlite_master where type='table' and name='gen_metadata'"
                        ).fetchone()
                    )
                    if has_gm:
                        for (raw,) in db.execute(
                            "select data from gen_metadata order by idx desc limit 5"
                        ):
                            if isinstance(raw, bytes) and b"<skills>" in raw:
                                txt = raw.decode("utf8", "ignore")
                                start_idx = txt.find("<skills>")
                                end_idx = txt.find("</skills>", start_idx)
                                block = txt[
                                    start_idx : end_idx if end_idx > start_idx else len(txt)
                                ]
                                agy_paths = [Path(m) for m in AGY_SKILL_RE.findall(block)]
                                if agy_paths and (
                                    not self.agy_desktop[0]
                                    or conv_mtime >= self.agy_desktop[0]
                                ):
                                    self.agy_desktop = (conv_mtime, agy_paths)
                                break
                finally:
                    db.close()
            except (sqlite3.Error, OSError, ValueError, OverflowError):
                stats["errors"] += 1

    def tool(self, client, sid, date, name, args):
        if not isinstance(args, dict):
            return
        if name in ("Skill", "activate_skill", "use_skill"):
            target = args.get("skill") or args.get("name")
            if isinstance(target, str):
                self.events.append((client, sid, date, target, "显式调用"))
        if name in ("Read", "read_file"):
            target = (
                args.get("file_path") or args.get("path") or args.get("absolute_path")
            )
            if isinstance(target, str) and norm(target).endswith("/skill.md"):
                self.events.append((client, sid, date, norm(target), "读取成功"))
