"""Multi-ecosystem skill discovery and offline client log coordination."""

import datetime as dt
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

if __package__:
    from .health_agy import (
        AGY_SKILL_RE,
        _SKILL_PATH_EXTRACT_RE,
        _parse_agy_db_file,
        _parse_agy_transcript,
    )
    from .health_codex import (
        CATALOG_ENTRY,
        CODEX_BUDGET_RE,
        CodexSession,
        _deserialize_vis,
        _parse_codex_file,
        _serialize_vis,
        visibility_defaults,
    )
    from .health_common import (
        LOG_ERRORS,
        actions,
        bench,
        contents,
        logical,
        norm,
        read_only_open,
        result_ok,
        stamp,
    )
    from .local_profile import folder_profiles
    from .scan_cache import ScanCache, file_key
else:
    from health_agy import (
        AGY_SKILL_RE,
        _SKILL_PATH_EXTRACT_RE,
        _parse_agy_db_file,
        _parse_agy_transcript,
    )
    from health_codex import (
        CATALOG_ENTRY,
        CODEX_BUDGET_RE,
        CodexSession,
        _deserialize_vis,
        _parse_codex_file,
        _serialize_vis,
        visibility_defaults,
    )
    from health_common import (
        LOG_ERRORS,
        actions,
        bench,
        contents,
        logical,
        norm,
        read_only_open,
        result_ok,
        stamp,
    )
    from local_profile import folder_profiles
    from scan_cache import ScanCache, file_key

__all__ = [
    "AGY_SKILL_RE",
    "CATALOG_ENTRY",
    "CODEX_BUDGET_RE",
    "ClientScannerMixin",
    "CodexSession",
    "LOG_ERRORS",
    "WORKSPACE_SKILL_DIRS",
    "_SKILL_PATH_EXTRACT_RE",
    "_deserialize_vis",
    "_parse_agy_db_file",
    "_parse_agy_transcript",
    "_parse_codex_file",
    "_serialize_vis",
    "actions",
    "bench",
    "contents",
    "logical",
    "norm",
    "read_only_open",
    "result_ok",
    "stamp",
    "visibility_defaults",
]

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
            day = rec["day"]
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
                    else (
                        raw_name.strip()
                        if isinstance(raw_name, str) and raw_name.strip()
                        else plugin_dir.name
                    )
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
                            self._add_folder(
                                p / "skills", "插件", "Claude Code", k.split("@")[0]
                            )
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
            if not isinstance(message, dict) or not isinstance(
                message.get("toolCalls", []), list
            ):
                stats["errors"] += 1
                continue
            date = stamp(message.get("timestamp"))
            if date and (not first or date < first):
                first = date
            for call in message.get("toolCalls", []):
                if not isinstance(call, dict):
                    stats["errors"] += 1
                elif call.get("status") in ("success", "completed"):
                    self.tool(
                        "Gemini CLI", sid, date, call.get("name"), call.get("args")
                    )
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
                    cache.put(
                        path,
                        st,
                        {
                            "excluded": not included,
                            "events": new_events,
                            "first": new_dates[0] if new_dates else "",
                            "errors": stats["errors"] - err_start,
                        },
                    )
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
