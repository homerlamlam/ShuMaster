"""Offline inventory and session-level evidence. No client launch, network or generated commands."""

import datetime as dt
import json, os, re, sqlite3, tomllib, hashlib, uuid
from pathlib import Path
from collections import Counter, defaultdict
import dashboard
from local_profile import profile

BASE = Path(__file__).resolve().parents[1]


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
    return re.match(
        r"""(?x)["']\s*
        (?:,\s*(?:mode\s*=\s*)?["'](?:r[bt]?|[bt]r)["']\s*)?
        (?:,\s*(?:encoding|errors|newline|buffering)\s*=\s*[^,)]+)*
        ,?\s*\)""",
        tail,
    ) is not None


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
            cmd[max(0, m.start() - 80):m.start()],
        ):
            continue
        if re.match(r"(?i)open\b", m[0]) and not read_only_open(cmd[m.end() : m.end() + 512]):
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


class Audit:
    def __init__(self, home=None):
        self.home = Path(home or Path.home())
        self.cod = (
            Path(os.getenv("CODEX_HOME") or self.home / ".codex")
            if home is None
            else self.home / ".codex"
        )
        self.gem = self.home / ".gemini"
        self.agy = self.gem / "antigravity-cli"
        self.files = {}
        self.alias = {}
        self.desktop = (0, [])
        self.events = []
        self.calls = set()
        self.dates = []
        self.stats = {
            k: dict(scanned=0, excluded=0, errors=0)
            for k in ["Codex", "Claude Code", "Gemini CLI", "Antigravity"]
        }
        self.errors = 0
        self.byname = defaultdict(set)
        self.versions = defaultdict(set)
        self.sources = defaultdict(set)
        self.seen = set()
        self.sources_by_thread = set()

    def add(self, f, kind, client, plugin=""):
        if not f.is_file() or f.name.lower() != "skill.md":
            return
        try:
            path = f.resolve()
            key = norm(path)
            if key not in self.files:
                if f.stat().st_size > 4 * 1024 * 1024:
                    raise ValueError()
                x = profile(f)
                x.update(group=kind, plugin=plugin, desktop=False)
                self.files[key] = x
                self.byname[x["name"].casefold()].add(key)
                if plugin:
                    self.byname[(plugin + ":" + x["name"]).casefold()].add(key)
            self.alias[norm(f)] = key
            self.alias[key] = key
            self.versions[logical(f)].add(key)
            self.sources[key].add(client)
        except (ValueError, OSError, RuntimeError):
            self.errors += 1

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
                        if stamp(meta.get("timestamp")):
                            self.dates.append(stamp(meta.get("timestamp")))
                        roots = {}
                        available = {}
                        pending = {}
                        start = meta.get("subagent_history_start_ordinal")
                        for l in f:
                            if b'"response_item"' not in l:
                                continue
                            if not (
                                b"SKILL.md" in l
                                or b"skill.md" in l
                                or b"<skill>" in l
                                or (pending and b'call_output"' in l)
                            ):
                                continue
                            try:
                                e = json.loads(l)
                                if e.get("type") != "response_item":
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
                                        for label, alias, part in re.findall(
                                            r"(?m)^- (.+?): \(file: (r\d+)/([^\n]+?/SKILL\.md)\)",
                                            v,
                                        ):
                                            available[(label, alias)] = part
                                        paths = [
                                            Path(roots[a]) / part
                                            for (_, a), part in available.items()
                                            if a in roots
                                        ]
                                        when = str(e.get("timestamp", ""))
                                        if paths and (
                                            not self.desktop[0]
                                            or when > self.desktop[0]
                                        ):
                                            self.desktop = (when, paths)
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
                except (ValueError, OSError, AttributeError, TypeError):
                    st["errors"] += 1

    def discover(self):
        for base, client in [
            (self.home / ".agents/skills", "共享"),
            (self.home / ".config/opencode/skills", "OpenCode"),
            (self.home / ".qwen/skills", "Qwen Code"),
            (self.home / ".kimi/skills", "Kimi CLI"),
            (self.home / ".cursor/skills", "Cursor"),
            (self.home / ".cline/skills", "Cline"),
            (self.home / ".roo/skills", "Roo Code"),
            (self.cod / "skills", "Codex"),
            (self.home / ".claude/skills", "Claude Code"),
            (self.gem / "skills", "Gemini CLI"),
            (self.gem / "config/skills", "Antigravity"),
            (self.agy / "skills", "Antigravity"),
            (self.gem / "antigravity/skills", "Antigravity"),
        ]:
            for f in base.glob("*/SKILL.md"):
                self.add(f, "个人", client)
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
        claude = self.home / ".claude/plugins/installed_plugins.json"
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
            ("Claude Code", self.home / ".claude/projects", "**/*.jsonl"),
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
                            for m in obj.get("messages", []):
                                for tc in m.get("toolCalls", []):
                                    if tc.get("status") in ("success", "completed"):
                                        self.tool(
                                            client,
                                            sid,
                                            stamp(m.get("timestamp")),
                                            tc.get("name"),
                                            tc.get("args", {}),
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
                                sid = event.get("sessionId", f.stem)
                                for part in event.get("message", {}).get("content", []):
                                    if not isinstance(part, dict):
                                        continue
                                    if part.get("type") == "tool_use":
                                        pending[part["id"]] = (
                                            client,
                                            sid,
                                            stamp(event.get("timestamp")),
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
                    for key in signals:
                        self.events.append(("Antigravity", f.stem, "", key, "读取线索"))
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

    def summarize(self):
        hits = defaultdict(set)
        leads = defaultdict(set)
        for i, (client, sid, date, target, kind) in enumerate(self.events):
            keys = set()
            if target in self.alias:
                keys = {self.alias[target]}
            elif "/" in target:
                keys = self.versions.get(logical(target), set())
                if keys:
                    kind = "旧版线索"
            else:
                keys = self.byname.get(target.casefold(), set())
            if len(keys) != 1:
                continue
            key = next(iter(keys))
            store = leads if kind.endswith("线索") else hits
            store[key].add((client, sid, date, kind, i))
        byhash = Counter(r["hash"] for r in self.files.values())
        byname = Counter(r["name"].casefold() for r in self.files.values())
        today = dt.date.today().isoformat()
        recent = (dt.date.today() - dt.timedelta(days=29)).isoformat()
        for k, r in self.files.items():
            events = hits[k]
            r.update(
                clients=sorted(self.sources[k]),
                sessions=len({(v[0], v[1]) for v in events}),
                reads=len(events),
                last=max((v[2] for v in events), default=""),
                recent=len({(v[0], v[1]) for v in events if recent <= v[2] <= today}),
                signals=len(leads[k]),
                evidence=dict(Counter(v[0] + " · " + v[3] for v in events)),
                copies=byhash[r["hash"]],
                namesakes=byname[r["name"].casefold()],
            )
            if r["copies"] > 1:
                r.update(
                    action="核对副本",
                    note="检测到相同的 SKILL.md。关联脚本可能不同，请先核对来源。",
                )
            elif r["group"] == "插件":
                r.update(
                    action="随插件管理",
                    note="按插件整体管理，单独删除文件可能影响插件。",
                )
            elif r["group"] == "系统":
                r.update(
                    action="系统内置",
                    note="由客户端管理，目录中存在不代表当前会话启用。",
                )
            elif r["reads"]:
                r.update(
                    action="有使用记录",
                    note="有可核对的读取或激活记录。历史使用无法证明质量增益。",
                )
            elif r["signals"]:
                r.update(
                    action="有待核实", note="仅找到未确认的路径读取或其他版本的线索。"
                )
            else:
                r.update(
                    action="暂无记录",
                    note="所扫描的历史没有匹配记录，可能受日志保留、版本或工具格式影响。",
                )
        rows = sorted(
            self.files.values(), key=lambda r: (-r["sessions"], -r["reads"], r["name"])
        )
        total = dict(
            entries=len(rows),
            unique_names=len(byname),
            desktop=sum(x["desktop"] for x in rows),
            used=sum(bool(x["reads"]) for x in rows),
            recent=sum(bool(x["recent"]) for x in rows),
            leads=sum(bool(x["signals"]) and not x["reads"] for x in rows),
            no_trace=sum(not x["signals"] and not x["reads"] for x in rows),
            duplicate_groups=sum(n > 1 for n in byhash.values()),
            plugins=len({x["plugin"] for x in rows if x["plugin"]}),
            grouped=dict(Counter(x["group"] for x in rows)),
        )
        return dict(
            date=today,
            rows=rows,
            summary=total,
            clients=self.stats,
            history=dict(
                logs=sum(s["scanned"] for s in self.stats.values()),
                excluded=sum(s["excluded"] for s in self.stats.values()),
                codex_sessions=len(self.sources_by_thread),
                earliest_codex=min(self.dates, default=""),
                catalog_date=stamp(self.desktop[0]) if self.desktop[0] else "",
                catalog_rows=len(self.desktop[1]),
                errors=self.errors + sum(s["errors"] for s in self.stats.values()),
            ),
            source="local",
        )

    def run(self):
        self.codex()
        self.discover()
        self.other()
        return self.summarize()


def scan(dest=None, briefs=None):
    dest = dest or BASE / "health" / (
        dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:5]
    )
    dest.mkdir(parents=True, exist_ok=False)
    audit = Audit().run()
    if briefs:
        keep = {
            r["hash"]: briefs[r["hash"]] for r in audit["rows"] if r["hash"] in briefs
        }
        (dest / "briefs.json").write_text(json.dumps(keep, ensure_ascii=False), "utf8")
    dashboard.build(dest, audit)
    (dest / "audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2), "utf8"
    )
    s = audit["summary"]
    print(
        f"Local skills: {s['entries']} entries, {s['unique_names']} names. Codex snapshot matched {s['desktop']}."
    )
    print(
        f"Recorded activity: {s['used']} (30 days: {s['recent']}). Leads only: {s['leads']}. No evidence: {s['no_trace']}."
    )
    print("Offline report:", dest / "index.html", flush=True)
    return dest
