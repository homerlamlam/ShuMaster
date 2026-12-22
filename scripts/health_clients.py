"""Client-specific skill discovery and offline session/log parsers."""

import datetime as dt
import json
import os
import re
import sqlite3
import tomllib
from pathlib import Path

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
    return re.sub("/+", "/", str(x).replace(chr(92), "/")).casefold()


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


class ClientScannerMixin:
    def codex(self):
        st = self.stats["Codex"]
        # Faster than parsing megabytes of ordinary text and tool outputs.
        for folder in ("sessions", "archived_sessions"):
            for path in (self.cod / folder).rglob("*.jsonl"):
                try:
                    with path.open("rb") as f:
                        meta = json.loads(f.readline()).get("payload", {})
                        cwd = meta.get("cwd", "")
                        if bench(cwd):
                            st["excluded"] += 1
                            continue
                        sid = str(meta.get("session_id") or meta.get("id") or path.stem)
                        thread = meta.get("id") or path.stem
                        if thread in self.seen:
                            st["duplicates"] = st.get("duplicates", 0) + 1
                            continue
                        self.seen.add(thread)
                        st["scanned"] += 1
                        self.sources_by_thread.add(sid)
                        meta_date = stamp(meta.get("timestamp"))
                        if meta_date:
                            self.dates.append(meta_date)
                            self.client_dates["Codex"].append(meta_date)
                        roots = {}
                        available = {}
                        pending = {}
                        sess_vis = dict(
                            timestamp="",
                            omit_descriptions=None,
                            budget_tokens=None,
                            used_tokens=None,
                            used_chars=None,
                            omitted_count=None,
                            warning="",
                            descriptions_present=None,
                            hidden_names=set(),
                            paths=[],
                            has_signal=False,
                        )
                        start = meta.get("subagent_history_start_ordinal")
                        for l in f:
                            if (
                                b'"response_item"' not in l
                                and b'"world_state"' not in l
                                and b"Exceeded skills context budget" not in l
                            ):
                                continue
                            if not (
                                b"SKILL.md" in l
                                or b"skill.md" in l
                                or b"<skill>" in l
                                or b'"world_state"' in l
                                or b"Exceeded skills context budget" in l
                                or b"Available skills" in l
                                or b"Host skills update" in l
                                or (pending and b'call_output"' in l)
                            ):
                                continue
                            try:
                                e = json.loads(l)
                                etype = e.get("type")
                                if not meta.get("parent_thread_id"):
                                    if etype == "world_state" and (
                                        e.get("payload") or {}
                                    ).get("full"):
                                        ws = (e.get("payload") or {}).get("state") or {}
                                        host = ws.get("host_skills") or {}
                                        if not host.get("entries"):
                                            host = ws.get("skills") or {}
                                        if host.get("entries") or host.get(
                                            "instructionsSent"
                                        ):
                                            when = str(e.get("timestamp", ""))
                                            sess_vis["has_signal"] = True
                                            if when >= sess_vis["timestamp"]:
                                                sess_vis["timestamp"] = when
                                            if isinstance(
                                                host.get("omitDescriptions"), bool
                                            ):
                                                sess_vis["omit_descriptions"] = host[
                                                    "omitDescriptions"
                                                ]
                                            usage = host.get("usage") or {}
                                            if isinstance(usage.get("tokens"), int):
                                                sess_vis["used_tokens"] = usage[
                                                    "tokens"
                                                ]
                                            if isinstance(usage.get("characters"), int):
                                                sess_vis["used_chars"] = usage[
                                                    "characters"
                                                ]
                                            alloc = (
                                                ws.get("cloud_skills") or {}
                                            ).get("allocation") or {}
                                            tb = alloc.get("totalBudget") or {}
                                            if isinstance(tb.get("tokens"), int):
                                                sess_vis["budget_tokens"] = tb["tokens"]
                                            sess_vis["hidden_names"] = {
                                                str(k).casefold()
                                                for k, v in (
                                                    host.get("entries") or {}
                                                ).items()
                                                if isinstance(v, dict)
                                                and v.get("shown") is False
                                            }
                                        continue
                                    if etype in ("item.completed", "event_msg"):
                                        pl = e.get("payload") or {}
                                        msg = (
                                            (e.get("item") or {}).get("message")
                                            or pl.get("message")
                                            or (pl.get("item") or {}).get("message")
                                        )
                                        if isinstance(msg, str):
                                            bm = CODEX_BUDGET_RE.search(msg)
                                            if bm:
                                                when = str(e.get("timestamp", ""))
                                                sess_vis["has_signal"] = True
                                                if when >= sess_vis["timestamp"]:
                                                    sess_vis["timestamp"] = when
                                                sess_vis["warning"] = msg[:240]
                                                if bm.group(1):
                                                    sess_vis["omit_descriptions"] = True
                                                if bm.group(2):
                                                    sess_vis["omitted_count"] = int(
                                                        bm.group(2)
                                                    )
                                        continue
                                if etype != "response_item":
                                    continue
                                p = e["payload"]
                                t = p.get("type")
                                cid = p.get("call_id")
                                date = stamp(e.get("timestamp"))
                                if t == "message" and p.get("role") == "developer":
                                    v = contents(p.get("content"))
                                    if (
                                        (
                                            "Available skills" in v
                                            or "Host skills update" in v
                                        )
                                        and "(file: r" in v
                                        and not meta.get("parent_thread_id")
                                    ):
                                        if "Available skills" in v:
                                            roots = {}
                                            available = {}
                                        roots.update(
                                            re.findall(
                                                r"\x60(r\d+)\x60 = \x60([^\x60]+)\x60",
                                                v,
                                            )
                                        )
                                        for label, desc, alias, part in re.findall(
                                            r"(?m)^- ([^\s:\n]+(?::[^\s:\n]+)*|[^:\n]+?):\s*([^\n]*?)\(file: (r\d+)/([^\n]+?/SKILL\.md)\)",
                                            v,
                                        ):
                                            available[(label, alias)] = (
                                                part,
                                                desc.strip(),
                                            )
                                        paths = [
                                            Path(roots[a]) / part
                                            for (_, a), (part, _) in available.items()
                                            if a in roots
                                        ]
                                        when = str(e.get("timestamp", ""))
                                        if paths:
                                            sess_vis["has_signal"] = True
                                            sess_vis["paths"] = paths
                                            if when >= sess_vis["timestamp"]:
                                                sess_vis["timestamp"] = when
                                            sess_vis["descriptions_present"] = any(
                                                bool(d)
                                                for (_, _), (_, d) in available.items()
                                            )
                                    continue
                                if start and e.get("ordinal", 0) < start:
                                    continue
                                if t == "message" and p.get("role") == "user":
                                    v = contents(p.get("content")).lstrip()
                                    if v.startswith("<skill>"):
                                        for name in re.findall(
                                            r"<name>([^<\n]+)</name>", v
                                        ):
                                            self.events.append(
                                                ("Codex", sid, date, name, "显式注入")
                                            )
                                if t in ("custom_tool_call", "function_call") and cid:
                                    v = p.get("input", p.get("arguments", ""))
                                    if t == "function_call" and isinstance(v, str):
                                        try:
                                            v = json.loads(v)
                                        except ValueError:
                                            pass
                                    if isinstance(v, dict):
                                        v = v.get("cmd", v.get("command", ""))
                                    if (
                                        not isinstance(v, str)
                                        or "skill.md" not in v.lower()
                                    ):
                                        continue
                                    if bench(v) and (
                                        "/runs/" in norm(v)
                                        or "public-probe/" in norm(v)
                                    ):
                                        continue
                                    targets = set(actions(v, self.home, cwd))
                                    if targets:
                                        pending[cid] = (date, targets)
                                elif (
                                    t
                                    in (
                                        "custom_tool_call_output",
                                        "function_call_output",
                                    )
                                    and cid in pending
                                ):
                                    day, targets = pending.pop(cid)
                                    out = contents(p.get("output"))
                                    ok = result_ok(out)
                                    if not ok and (
                                        "failed" in out[:150].lower()
                                        or "aborted" in out[:100].lower()
                                    ):
                                        continue
                                    for target in targets:
                                        if (sid, cid, target) in self.calls:
                                            continue
                                        self.calls.add((sid, cid, target))
                                        kind = "读取线索"
                                        if ok and (
                                            len(targets) == 1
                                            or re.search(
                                                r'(?i)\bname:\s*["\x27]?'
                                                + re.escape(Path(target).parent.name)
                                                + r"\b",
                                                out,
                                            )
                                        ):
                                            kind = "读取成功"
                                        self.events.append(
                                            ("Codex", sid, date or day, target, kind)
                                        )
                            except (ValueError, TypeError, KeyError, AttributeError):
                                st["errors"] += 1
                        if not meta.get("parent_thread_id"):
                            if sess_vis["paths"] and (
                                not self.desktop[0]
                                or sess_vis["timestamp"] >= self.desktop[0]
                            ):
                                self.desktop = (sess_vis["timestamp"], sess_vis["paths"])
                            if sess_vis["has_signal"] and (
                                not self.codex_vis["timestamp"]
                                or sess_vis["timestamp"] >= self.codex_vis["timestamp"]
                            ):
                                self.codex_vis = {
                                    k: sess_vis[k] for k in self.codex_vis
                                }
                except (ValueError, OSError, AttributeError, TypeError):
                    st["errors"] += 1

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
            for f in base.glob("*/SKILL.md"):
                self.add(f, "个人", client)
        if ws is not None and ws.is_dir():
            for rel, client in WORKSPACE_SKILL_DIRS:
                for f in (ws / rel).glob("*/SKILL.md"):
                    self.add(f, "项目", client)
        for base, client in [
            (self.cod / "skills/.system", "Codex"),
            (self.agy / "builtin/skills", "Antigravity"),
        ]:
            for f in base.glob("*/SKILL.md"):
                self.add(f, "系统", client)
        cache = self.cod / "plugins/cache"
        for f in self.desktop[1]:
            if f.is_relative_to(cache):
                rel = f.relative_to(cache).parts
                if len(rel) >= 5 and ".." not in rel:
                    self.add(f, "插件", "Codex", rel[1])
            if norm(f) in self.alias:
                self.files[self.alias[norm(f)]]["desktop"] = True
        # With no prior desktop catalog, limit plugin scanning to explicitly enabled entries.
        if not self.desktop[1] and (self.cod / "config.toml").is_file():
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
                        for f in max(versions, key=lambda v: v.stat().st_mtime).glob(
                            "*/SKILL.md"
                        ):
                            self.add(f, "插件", "Codex", name)
            except (OSError, ValueError, TypeError, AttributeError):
                self.errors += 1
        claude = self.claude_dir / "plugins/installed_plugins.json"
        if claude.is_file():
            try:
                for k, specs in json.loads(claude.read_bytes())["plugins"].items():
                    for spec in specs:
                        p = Path(spec["installPath"])
                        if p.is_relative_to(claude.parent) and ".." not in p.parts:
                            for f in (p / "skills").glob("*/SKILL.md"):
                                self.add(f, "插件", "Claude Code", k.split("@")[0])
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.errors += 1

    def other(self):
        # Structured tool events only. Neither user text nor a skill catalogue is usage.
        for client, folder, pattern in [
            ("Claude Code", self.claude_dir / "projects", "**/*.jsonl"),
            ("Gemini CLI", self.gem / "tmp", "*/chats/session-*.json"),
        ]:
            stats = self.stats[client]
            for f in folder.glob(pattern):
                if bench(f):
                    stats["excluded"] += 1
                    continue
                try:
                    with f.open("rb") as stream:
                        if client == "Gemini CLI":
                            obj = json.load(stream)
                            if bench(obj.get("cwd", "")):
                                stats["excluded"] += 1
                                continue
                            sid = obj.get("sessionId", f.stem)
                            has_gdate = False
                            for m in obj.get("messages", []):
                                md = stamp(m.get("timestamp"))
                                if md:
                                    self.client_dates["Gemini CLI"].append(md)
                                    has_gdate = True
                                for tc in m.get("toolCalls", []):
                                    if tc.get("status") in ("success", "completed"):
                                        self.tool(
                                            client,
                                            sid,
                                            md,
                                            tc.get("name"),
                                            tc.get("args", {}),
                                        )
                            if not has_gdate:
                                self.client_dates["Gemini CLI"].append(
                                    dt.date.fromtimestamp(f.stat().st_mtime).isoformat()
                                )
                        else:
                            pending = {}
                            hits = []
                            skip = False
                            for line in stream:
                                if not line.strip():
                                    continue
                                event = json.loads(line)
                                if bench(event.get("cwd", "")):
                                    skip = True
                                    break
                                ed = stamp(event.get("timestamp"))
                                if ed:
                                    self.client_dates["Claude Code"].append(ed)
                                sid = event.get("sessionId", f.stem)
                                for part in event.get("message", {}).get("content", []):
                                    if not isinstance(part, dict):
                                        continue
                                    if part.get("type") == "tool_use":
                                        pending[part["id"]] = (
                                            client,
                                            sid,
                                            ed,
                                            part["name"],
                                            part.get("input", {}),
                                        )
                                    if (
                                        part.get("type") == "tool_result"
                                        and not part.get("is_error")
                                        and part.get("tool_use_id") in pending
                                    ):
                                        hits.append(pending.pop(part["tool_use_id"]))
                            if skip:
                                stats["excluded"] += 1
                                continue
                            for args in hits:
                                self.tool(*args)
                    stats["scanned"] += 1
                except (OSError, ValueError, KeyError, TypeError, AttributeError):
                    stats["errors"] += 1
        stats = self.stats["Antigravity"]
        for f in (self.agy / "conversations").glob("*.db"):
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
            except (sqlite3.Error, OSError):
                stats["errors"] += 1

    def tool(self, client, sid, date, name, args):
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
