"""Client-specific skill discovery and offline session/log parsers."""

import datetime as dt
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

if __package__:
    from .local_profile import folder_profiles
    from .scan_cache import ScanCache, file_key
else:
    from local_profile import folder_profiles
    from scan_cache import ScanCache, file_key

CODEX_BUDGET_RE = re.compile(
    r"(?i)Exceeded skills context budget\.?"
    r"(?:.*?(all skill descriptions were removed))?"
    r"(?:.*?(\d+)\s+additional skills were not included)?"
)
AGY_SKILL_RE = re.compile(r"(?m)^- [^\s(\n]+\s+\(([^)\n]+?[\\/]SKILL\.md)\):")
_CODEX_RESPONSE_RE = re.compile(
    rb"skill\.md|<skill>|Available skills|Host skills update", re.I
)
_SKILL_PATH_EXTRACT_RE = re.compile(
    r"""(?i)(?:[a-z]:/|/|~/)[^'"\x00-\x1f\r\n;<>|]{1,380}?/skill\.md"""
)

WORKSPACE_SKILL_DIRS = (
    (".agents/skills", "共享"),
    (".codex/skills", "Codex"),
    (".claude/skills", "Claude Code"),
    (".cursor/skills", "Cursor"),
    (".windsurf/skills", "Windsurf"),
    (".gemini/skills", "Gemini CLI"),
    (".github/skills", "GitHub Copilot"),
    (".qwen/skills", "Qwen Code"),
    (".kimi/skills", "Kimi CLI"),
    (".cline/skills", "Cline"),
    (".roo/skills", "Roo Code"),
    (".opencode/skills", "OpenCode"),
    (".trae/skills", "Trae"),
    (".kiro/skills", "Kiro"),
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
            elif b'"world_state"' not in line and b"Exceeded skills context budget" not in line:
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


def _parse_agy_db_file(path):
    import sqlite3

    try:
        conv_mtime = dt.datetime.fromtimestamp(path.stat().st_mtime).isoformat()
        conv_date = conv_mtime[:10]
        # Read-only snapshot of local 1.5.x tool payloads. The schema is not a public API.
        db = sqlite3.connect(
            path.absolute().as_uri() + "?mode=ro&immutable=1", uri=True
        )
        try:
            excluded = False
            candidate_paths = set()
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
                    text = raw.decode("utf8", "ignore").replace("\\", "/")
                    for match in _SKILL_PATH_EXTRACT_RE.findall(text):
                        candidate_paths.add(norm(match))
            if excluded:
                return {"ok": True, "excluded": True}
            agy_paths = []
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
                        agy_paths = list(AGY_SKILL_RE.findall(block))
                        if agy_paths:
                            break
            return {
                "ok": True,
                "excluded": False,
                "conv_id": path.stem,
                "conv_mtime": conv_mtime,
                "conv_date": conv_date,
                "candidate_paths": sorted(candidate_paths),
                "agy_paths": agy_paths,
            }
        finally:
            db.close()
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        return {"ok": False}


def _strip_json_str(val):
    if not isinstance(val, str):
        return ""
    s = val.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        try:
            decoded = json.loads(s)
            if isinstance(decoded, str):
                return decoded
        except ValueError:
            return s[1:-1]
    return s


def _parse_agy_transcript(path):
    try:
        conv_id = path.parents[2].name
        conv_mtime = dt.datetime.fromtimestamp(path.stat().st_mtime).isoformat()
        conv_date = conv_mtime[:10]
        reads = set()
        agy_paths = []
        errors = 0
        with path.open("rb", buffering=64 * 1024) as stream:
            for line in stream:
                if not line.strip():
                    continue
                if (
                    b"skill.md" not in line.lower()
                    and b"<skills>" not in line
                ):
                    continue
                try:
                    event = json.loads(line)
                except LOG_ERRORS:
                    errors += 1
                    continue
                if not isinstance(event, dict):
                    continue
                etype = event.get("type")
                if etype == "USER_INPUT":
                    content = str(event.get("content") or "")
                    if bench(content):
                        return {"ok": True, "excluded": True}
                if etype == "PLANNER_RESPONSE":
                    for tc in event.get("tool_calls") or ():
                        if not isinstance(tc, dict):
                            continue
                        if tc.get("name") not in ("read_file", "view_file"):
                            continue
                        args = tc.get("args") or {}
                        if not isinstance(args, dict):
                            continue
                        target = _strip_json_str(
                            args.get("Path")
                            or args.get("AbsolutePath")
                            or args.get("file_path")
                            or args.get("path")
                        )
                        if target and norm(target).endswith("/skill.md"):
                            reads.add(norm(target))
                content = event.get("content")
                if not agy_paths and isinstance(content, str) and "<skills>" in content:
                    start_idx = content.find("<skills>")
                    end_idx = content.find("</skills>", start_idx)
                    block = content[
                        start_idx : end_idx if end_idx > start_idx else len(content)
                    ]
                    agy_paths = list(AGY_SKILL_RE.findall(block))
        return {
            "ok": True,
            "excluded": False,
            "conv_id": conv_id,
            "conv_mtime": conv_mtime,
            "conv_date": conv_date,
            "reads": sorted(reads),
            "agy_paths": agy_paths,
            "errors": errors,
        }
    except (OSError, ValueError, OverflowError):
        return {"ok": False}


class ClientScannerMixin:
    def _get_cache(self):
        cache = getattr(self, "_cache", None)
        if cache is None:
            cache = ScanCache(enabled=False)
            self._cache = cache
        return cache

    def _seen_cache_keys(self):
        keys = getattr(self, "_cache_seen", None)
        if keys is None:
            keys = set()
            self._cache_seen = keys
        return keys

    def codex(self):
        stats = self.stats["Codex"]
        cache = self._get_cache()
        seen_keys = self._seen_cache_keys()
        latest = None
        all_paths = []
        for folder in ("sessions", "archived_sessions"):
            root_dir = self.cod / folder
            if root_dir.is_dir():
                all_paths.extend(root_dir.rglob("*.jsonl"))
        all_paths.sort(key=lambda p: str(p))

        records = {}
        to_parse = []
        for path in all_paths:
            try:
                st = path.stat()
            except OSError:
                stats["errors"] += 1
                continue
            seen_keys.add(file_key(path))
            cached = cache.get(path, st)
            if cached is not None:
                records[path] = cached
            else:
                to_parse.append((path, st))

        if len(to_parse) > 32:
            with ThreadPoolExecutor(max_workers=4) as pool:
                parsed = list(
                    pool.map(lambda item: _parse_codex_file(item[0], self.home), to_parse)
                )
        else:
            parsed = [_parse_codex_file(p, self.home) for p, _ in to_parse]

        for (path, st), rec in zip(to_parse, parsed):
            records[path] = rec
            if rec.get("ok"):
                cache.put(path, st, rec)

        for path in all_paths:
            rec = records.get(path)
            if not rec or not rec.get("ok"):
                stats["errors"] += 1
                continue
            if rec.get("excluded"):
                stats["excluded"] += 1
                continue
            thread = rec["thread"]
            if thread in self.seen:
                stats["duplicates"] = stats.get("duplicates", 0) + 1
                continue
            self.seen.add(thread)
            sid = rec["sid"]
            self.sources_by_thread.add(sid)
            stats["scanned"] += 1
            stats["errors"] += rec.get("errors", 0)
            day = rec.get("day", "")
            if day:
                self.dates.append(day)
                self.client_dates["Codex"].append(day)
            for call in rec.get("calls") or ():
                self.calls.add(tuple(call))
            for event in rec.get("events") or ():
                self.events.append(tuple(event))
            if not rec.get("has_signal"):
                continue
            # A newer warning without a catalog cannot describe an older thread.
            vis = _deserialize_vis(rec["visibility"])
            paths_list = [Path(p) for p in rec.get("paths") or ()]
            rank = bool(paths_list), vis["timestamp"], str(thread)
            if latest is None or rank > latest:
                latest = rank
                self.codex_vis = vis
                if paths_list:
                    self.desktop = vis["timestamp"], paths_list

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

    def _add_agy_plugins(self, base, kind):
        if not base.is_dir():
            return
        try:
            root = base.resolve()
            entries = sorted(base.iterdir(), key=lambda p: p.name)
        except OSError:
            self.errors += 1
            return
        for plugin_dir in entries:
            try:
                if not plugin_dir.is_dir() or ".." in plugin_dir.parts:
                    continue
                if not plugin_dir.resolve().is_relative_to(root):
                    continue
                skills_dir = plugin_dir / "skills"
                if not skills_dir.is_dir():
                    continue
                meta = {}
                for rel in (
                    "plugin.json",
                    ".antigravity-plugin/plugin.json",
                    ".gemini-plugin/plugin.json",
                    ".claude-plugin/plugin.json",
                ):
                    manifest = plugin_dir / rel
                    if manifest.is_file():
                        loaded = json.loads(manifest.read_bytes())
                        if isinstance(loaded, dict):
                            meta = loaded
                        break
                if meta.get("disabled") is True:
                    continue
                raw_name = meta.get("name")
                label = (
                    ""
                    if kind == "系统"
                    else (raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else plugin_dir.name)
                )
                self._add_folder(skills_dir, kind, "Antigravity", label)
            except (OSError, ValueError, TypeError):
                self.errors += 1

    def discover(self, workspace=None):
        ws = Path(workspace).resolve() if workspace is not None else self.workspace
        xdg = getattr(self, "xdg", self.home / ".config")
        for base, client in [
            (self.home / ".agents/skills", "共享"),
            (xdg / "opencode/skills", "OpenCode"),
            (self.home / ".qwen/skills", "Qwen Code"),
            (self.home / ".kimi/skills", "Kimi CLI"),
            (self.home / ".cursor/skills", "Cursor"),
            (self.home / ".codeium/windsurf/skills", "Windsurf"),
            (self.home / ".windsurf/skills", "Windsurf"),
            (self.home / ".copilot/skills", "GitHub Copilot"),
            (self.home / ".trae/skills", "Trae"),
            (self.home / ".kiro/skills", "Kiro"),
            (xdg / "amp/skills", "Amp"),
            (xdg / "goose/skills", "Goose"),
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
            for rel in (".agents/plugins", "_agents/plugins"):
                self._add_agy_plugins(ws / rel, "项目")
        for base, client in [
            (self.cod / "skills/.system", "Codex"),
            (self.agy / "builtin/skills", "Antigravity"),
            (self.gem / "antigravity/builtin/skills", "Antigravity"),
            (self.home / ".cursor/skills-cursor", "Cursor"),
        ]:
            self._add_folder(base, "系统", client)
        for base in (
            self.agy / "builtin/plugins",
            self.gem / "antigravity/builtin/plugins",
        ):
            self._add_agy_plugins(base, "系统")
        for base in (
            self.gem / "config/plugins",
            self.agy / "plugins",
            self.gem / "antigravity/plugins",
        ):
            self._add_agy_plugins(base, "插件")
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
        cache = self._get_cache()
        seen_keys = self._seen_cache_keys()
        # Structured tool events only. Neither user text nor a catalogue is usage.
        for client, folder, pattern, parse in [
            ("Claude Code", self.claude_dir / "projects", "**/*.jsonl", self._claude),
            ("Gemini CLI", self.gem / "tmp", "*/chats/session-*.json", self._gemini),
        ]:
            stats = self.stats[client]
            if not folder.is_dir():
                continue
            for path in folder.glob(pattern):
                if bench(path):
                    stats["excluded"] += 1
                    continue
                try:
                    st = path.stat()
                except OSError:
                    stats["errors"] += 1
                    continue
                seen_keys.add(file_key(path))
                cached = cache.get(path, st)
                if cached is not None:
                    if cached.get("excluded"):
                        stats["excluded"] += 1
                    else:
                        stats["scanned"] += 1
                        stats["errors"] += cached.get("errors", 0)
                        if cached.get("first"):
                            self.client_dates[client].append(cached["first"])
                        for ev in cached.get("events") or ():
                            self.events.append(tuple(ev))
                    continue
                ev_start = len(self.events)
                dt_start = len(self.client_dates[client])
                err_start = stats["errors"]
                try:
                    with path.open("rb") as stream:
                        included = parse(stream, path, stats)
                    stats["scanned" if included else "excluded"] += 1
                    new_events = [list(e) for e in self.events[ev_start:]]
                    new_dates = self.client_dates[client][dt_start:]
                    cache.put(path, st, {
                        "excluded": not included,
                        "events": new_events,
                        "first": new_dates[0] if new_dates else "",
                        "errors": stats["errors"] - err_start,
                    })
                except (*LOG_ERRORS, OSError, OverflowError):
                    stats["errors"] += 1

        stats = self.stats["Antigravity"]
        db_dir = self.agy / "conversations"
        if db_dir.is_dir():
            for f in db_dir.glob("*.db"):
                try:
                    st = f.stat()
                except OSError:
                    stats["errors"] += 1
                    continue
                seen_keys.add(file_key(f))
                rec = cache.get(f, st)
                if rec is None:
                    rec = _parse_agy_db_file(f)
                    if rec.get("ok"):
                        cache.put(f, st, rec)
                if not rec or not rec.get("ok"):
                    stats["errors"] += 1
                    continue
                if rec.get("excluded"):
                    stats["excluded"] += 1
                    continue
                stats["scanned"] += 1
                self.client_dates["Antigravity"].append(rec["conv_date"])
                signals = set()
                for cand in rec.get("candidate_paths") or ():
                    if cand in self.alias:
                        signals.add(cand)
                for key in signals:
                    self.events.append(
                        ("Antigravity", rec["conv_id"], rec["conv_date"], key, "读取线索")
                    )
                agy_paths = [Path(m) for m in rec.get("agy_paths") or ()]
                if agy_paths and (
                    not self.agy_desktop[0] or rec["conv_mtime"] >= self.agy_desktop[0]
                ):
                    self.agy_desktop = (rec["conv_mtime"], agy_paths)

        # Antigravity Desktop App transcripts (structured read_file calls + <skills> list).
        brain_dir = self.gem / "antigravity/brain"
        if brain_dir.is_dir():
            for tf in brain_dir.glob("*/.system_generated/logs/transcript.jsonl"):
                try:
                    st = tf.stat()
                except OSError:
                    stats["errors"] += 1
                    continue
                seen_keys.add(file_key(tf))
                rec = cache.get(tf, st)
                if rec is None:
                    rec = _parse_agy_transcript(tf)
                    if rec.get("ok"):
                        cache.put(tf, st, rec)
                if not rec or not rec.get("ok"):
                    stats["errors"] += 1
                    continue
                if rec.get("excluded"):
                    stats["excluded"] += 1
                    continue
                stats["scanned"] += 1
                stats["errors"] += rec.get("errors", 0)
                self.client_dates["Antigravity"].append(rec["conv_date"])
                for target in rec.get("reads") or ():
                    self.events.append(
                        ("Antigravity", rec["conv_id"], rec["conv_date"], target, "读取成功")
                    )
                agy_paths = [Path(m) for m in rec.get("agy_paths") or ()]
                if agy_paths and (
                    not self.agy_desktop[0] or rec["conv_mtime"] >= self.agy_desktop[0]
                ):
                    self.agy_desktop = (rec["conv_mtime"], agy_paths)

        cache.prune(seen_keys)
        cache.save()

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
