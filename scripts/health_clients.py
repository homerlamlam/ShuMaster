"""Multi-ecosystem skill discovery and offline client log coordination."""

import json
import os
import re
import stat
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
    from .health_sessions import claude_session, collect_json_sessions, gemini_session, log_files, project_index
    from .local_profile import claude_installs, folder_profiles, profile
    from .platform_utils import scan_path, workspace_roots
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
    from health_sessions import claude_session, collect_json_sessions, gemini_session, log_files, project_index
    from local_profile import claude_installs, folder_profiles, profile
    from platform_utils import scan_path, workspace_roots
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
    (".clinerules/skills", "Cline"),
    (".roo/skills", "Roo Code"),
    (".opencode/skills", "OpenCode"),
    (".trae/skills", "Trae"),
    (".kiro/skills", "Kiro"),
)


def _scan_subdir(path):
    """Don't recurse into parked skill trees or junctions (including Python 3.11)."""
    if path.name.lower().endswith("-disabled") or path.is_symlink():
        return False
    try:
        return os.name != "nt" or not path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    except OSError:
        return False


class ClientScannerMixin:
    def _roots(self, ws):
        try:
            yield from workspace_roots(ws)
        except OSError:
            self.errors += 1  # Unknown repository boundary. Do not try ancestors.

    def _available(self, path, mode=stat.S_ISREG):
        try:
            return mode(scan_path(path).stat().st_mode)
        except (FileNotFoundError, NotADirectoryError):
            return False
        except OSError:
            self.errors += 1
            return False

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
        stats.setdefault("unsupported", 0)
        cache = self._get_cache()
        seen_keys = self._seen_cache_keys()
        latest = None
        identified_calls = {}
        all_paths = []
        for folder in ("sessions", "archived_sessions"):
            root_dir = self.cod / folder
            all_paths.extend(log_files(root_dir, "**/*.jsonl*", stats))
        # Prefer live data when both roots contain a copy of the same thread.
        all_paths.sort(key=lambda p: (p.is_relative_to(self.cod / "archived_sessions"), str(p)))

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

        for (path, st), rec in zip(to_parse, parsed, strict=True):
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
            if rec.get("unsupported"):
                stats["unsupported"] += 1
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
            cwd = rec["cwd"] if isinstance(rec.get("cwd"), str) else ""
            if cwd:
                self.client_cwds["Codex"].add(cwd)
            ids = rec.get("event_ids") or ()
            for i, event in enumerate(rec.get("events") or ()):
                current = (*event, cwd) if cwd and len(event) == 5 else tuple(event)
                cid = ids[i] if i < len(ids) else None
                if (isinstance(cid, str) and cid) or type(cid) is int:
                    identity = sid, cid, event[3]
                    if identity in identified_calls:
                        stats["duplicate_calls"] = stats.get("duplicate_calls", 0) + 1
                        pos = identified_calls[identity]
                        if self.events[pos][4].endswith("线索") and not current[4].endswith("线索"):
                            self.events[pos] = current
                        continue
                    identified_calls[identity] = len(self.events)
                self.events.append(current)
            if not rec.get("has_signal"):
                continue
            # A newer warning without a catalog cannot describe an older thread.
            vis = _deserialize_vis(rec["visibility"])
            vis["cwd"] = cwd
            if self.workspace and norm(cwd) != norm(self.workspace):
                continue
            paths_list = [Path(p) for p in rec.get("paths") or ()]
            rank = bool(paths_list), vis["timestamp"], str(thread)
            if latest is None or rank > latest:
                latest = rank
                self.codex_vis = vis
                if paths_list:
                    self.desktop = vis["timestamp"], paths_list

    def _add_folder(self, base, kind, client, plugin=""):
        try:
            for entry in folder_profiles(scan_path(base)):
                if entry is None:
                    self.errors += 1
                    continue
                path, canonical, details = entry
                self.add(path, kind, client, plugin, canonical=canonical, details=details)
        except (OSError, RuntimeError):
            self.errors += 1

    def _add_agy_plugins(self, base, kind):
        if not self._available(base, stat.S_ISDIR):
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
        ws = scan_path(workspace).resolve() if workspace is not None else self.workspace
        xdg = getattr(self, "xdg", self.home / ".config")
        ag = self.home / ".gemini"
        for base, client in [
            (self.home / ".agents/skills", "共享"),
            (xdg / "agents/skills", "Amp"),
            (xdg / "agents/skills", "Kimi CLI"),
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
            (ag / "skills", "Antigravity"),
            (ag / "config/skills", "Antigravity"),
            (self.agy / "skills", "Antigravity"),
            (ag / "antigravity/skills", "Antigravity"),
        ]:
            self._add_folder(base, "个人", client)
        if self.gem_home != self.home:
            self._add_folder(self.gem_home / ".agents/skills", "个人", "Gemini CLI")
        self._extra_locations(self.home, "个人", xdg / "opencode/skills", ag / "config")
        for ext in (self.gem / "extensions").glob("*/skills"):
            self._add_folder(ext, "插件", "Gemini CLI", ext.parent.name)
        if ws is not None and self._available(ws, stat.S_ISDIR):
            self.project_roots = list(self._roots(ws))
            for root in self.project_roots:
                for rel, client in WORKSPACE_SKILL_DIRS:
                    self._add_folder(root / rel, "项目", client)
                self._extra_locations(root, "项目", root / ".opencode/skills", root / ".agents")
                for rel in (".agents/plugins", "_agents/plugins"):
                    self._add_agy_plugins(root / rel, "项目")
        for base, client in [
            (self.cod / "skills/.system", "Codex"),
            (self.agy / "builtin/skills", "Antigravity"),
            (ag / "antigravity/builtin/skills", "Antigravity"),
            (self.home / ".cursor/skills-cursor", "Cursor"),
        ]:
            self._add_folder(base, "系统", client)
        for base in (
            self.agy / "builtin/plugins",
            ag / "antigravity/builtin/plugins",
        ):
            self._add_agy_plugins(base, "系统")
        for base in (
            ag / "config/plugins",
            self.agy / "plugins",
            ag / "antigravity/plugins",
        ):
            self._add_agy_plugins(base, "插件")
        if getattr(self, "scan_system_roots", False) and os.name == "posix":
            self._add_folder(Path("/etc/codex/skills"), "系统", "Codex")
        cache = self.cod / "plugins/cache"
        configured = self._codex_settings(cache)
        prefix = norm(cache) + "/"
        for f in self.desktop[1]:
            name = norm(f)
            if name.startswith(prefix) and f.is_relative_to(cache):
                rel = f.relative_to(cache).parts
                if (len(rel) >= 5 and ".." not in rel and norm(cache.joinpath(*rel[:2])) not in configured
                        and self._available(f)):
                    self.add(f, "插件", "Codex", rel[1])
            key = self.path_key(name)
            if key:
                self.files[key]["desktop"] = True
                descriptions = self.codex_vis.get("description_by_path", {})
                if name in descriptions:
                    descriptions[norm(self.files[key]["path"])] = descriptions[name]
        claude = self.claude_dir / "plugins/installed_plugins.json"
        if self._available(claude):
            try:
                for entry in claude_installs(claude):
                    if entry is None:
                        self.errors += 1
                        continue
                    folder, name = entry
                    if self._available(folder / "SKILL.md"):
                        self.add(folder / "SKILL.md", "插件", "Claude Code", name)
                    self._add_folder(folder / "skills", "插件", "Claude Code", name)
            except (*LOG_ERRORS, OSError):
                self.errors += 1

    def _codex_settings(self, cache):
        states = {}
        if self._available(self.cod / "config.toml"):
            import tomllib

            try:
                with (self.cod / "config.toml").open("rb") as f:
                    config = tomllib.load(f)
                plugins = config.get("plugins", {})
                for pid, opts in plugins.items():
                    name, _, registry = pid.partition("@")
                    if not isinstance(opts, dict) or not isinstance(opts.get("enabled"), bool) or not re.fullmatch(
                        r"[\w-][\w.-]*@[\w-][\w.-]*", pid
                    ):
                        continue
                    p = cache / registry / name
                    states[norm(p)] = opts["enabled"]
                    versions = [v for v in p.glob("*/skills") if v.is_dir()]
                    if versions:
                        newest = max(versions, key=lambda v: (v.stat().st_mtime_ns, str(v)))
                        self._add_folder(newest, "插件", "Codex", name)
                rules = config.get("skills", {}).get("config", [])
                for key, row in self.files.items():
                    if not self.sources[key].intersection(("Codex", "共享")):
                        continue
                    path = Path(row["path"])
                    state = None
                    if path.is_relative_to(cache):
                        state = states.get(norm(cache.joinpath(*path.relative_to(cache).parts[:2])))
                    # Only one selector is valid per rule. Later matching rules override earlier ones.
                    enabled = None
                    for rule in rules:
                        if not isinstance(rule, dict) or not isinstance(rule.get("enabled"), bool):
                            continue
                        if ("path" in rule) == ("name" in rule):
                            continue
                        if (rule.get("name") == (row.get("declared_name") or row["name"])
                                or self.path_key(rule.get("path", "")) == key):
                            enabled = rule["enabled"]
                    if state is not None:
                        row["plugin_configured_enabled"] = state
                    if enabled is not None or state is not None:
                        row["configured_enabled"] = state if enabled is None else enabled and state is not False
            except (*LOG_ERRORS, OSError):
                self.errors += 1
        return states

    def _extra_locations(self, root, kind, opencode, ag_config):
        for vendor in (".roo", ".agents"):
            for mode in (root / vendor).glob("skills-?*"):
                if _scan_subdir(mode):
                    self._add_folder(mode, kind, "Roo Code")
        # Only OpenCode supports these layouts. Don't recurse through directory links.
        if self._available(opencode, stat.S_ISDIR):
            for folder, dirs, names in os.walk(opencode):
                base = Path(folder)
                dirs[:] = [n for n in dirs if _scan_subdir(base / n)]
                if base == opencode:
                    for name in names:
                        if not name.endswith(".md") or name == "SKILL.md":
                            continue
                        f = base / name
                        try:
                            self.add(f, kind, "OpenCode", details=profile(f, single_file=True))
                        except (OSError, ValueError, RuntimeError, OverflowError):
                            self.errors += 1
                elif base.parent != opencode and "SKILL.md" in names:
                    self.add(base / "SKILL.md", kind, "OpenCode")
        manifest = ag_config / "skills.json"
        if self._available(manifest):
            try:
                # A project manifest must not redirect a local audit outside that project.
                base = root if kind == "项目" else ag_config
                data = json.loads(manifest.read_bytes())
                entries = data.get("entries", [])
                if not isinstance(entries, list):
                    raise ValueError("Invalid entries")
            except (*LOG_ERRORS, OSError):
                self.errors += 1
                return
            for item in entries:
                try:
                    raw = item["path"]
                    if not isinstance(raw, str) or Path(raw).anchor or ".." in Path(raw).parts:
                        self.errors += 1
                        continue
                    folder = base / raw
                    if not folder.resolve().is_relative_to(root.resolve()):
                        self.errors += 1
                        continue
                    only = item.get("include_only")
                    blocked = set(item.get("exclude", [])) | set(data.get("exclude", []))
                    if folder.name == "SKILL.md":
                        folder = folder.parent
                    if (folder / "SKILL.md").is_file():
                        names = ["."]
                    elif isinstance(only, list):
                        names = only
                    else:
                        names = [p.name for p in folder.iterdir() if p.is_dir()]
                    for name in names:
                        if Path(name).anchor or ".." in Path(name).parts:
                            continue
                        file = folder / name / "SKILL.md"
                        if any(p.lower().endswith("-disabled") for p in file.relative_to(base).parts):
                            continue
                        if name in blocked or file.parent.name in blocked:
                            continue
                        if file.is_file() and file.resolve().is_relative_to(root.resolve()):
                            self.add(file, kind, "Antigravity")
                except (*LOG_ERRORS, OSError, RuntimeError):
                    self.errors += 1

    def _record(self, path, stats, parser):
        if bench(path):
            stats["excluded"] += 1
            return None
        try:
            cache = self._get_cache()
            st = path.stat()
            self._seen_cache_keys().add(file_key(path))
            rec = cache.get(path, st)
            if rec is None:
                if parser in (claude_session, gemini_session):
                    with path.open("rb") as stream:
                        rec = parser(stream, path)
                else:
                    rec = parser(path)
                if rec.get("ok", True):
                    cache.put(path, st, rec)
            if not rec.get("ok", True):
                stats["errors"] += 1
                return None
            if rec.get("excluded"):
                stats["excluded"] += 1
                return None
            stats["errors"] += rec.get("errors", 0)
            if rec.get("unsupported"):
                stats["unsupported"] += 1
                return None
            return rec
        except (*LOG_ERRORS, OSError, OverflowError):
            stats["errors"] += 1
            return None

    def other(self):
        claude, gemini, agy = "Claude Code", "Gemini CLI", "Antigravity"
        for client in (claude, gemini, agy):
            self.stats[client].setdefault("unsupported", 0)
        roots = self.project_roots
        if not roots and self.workspace:
            roots = self._roots(self.workspace)
        collect_json_sessions(self, project_index(roots))

        stats = self.stats[agy]
        self.agy_snapshots = {}
        brain = self.home / ".gemini/antigravity/brain"
        for surface, base, pattern, parser in (
            ("cli", self.agy / "conversations", "*.db*", _parse_agy_db_file),
            ("desktop", brain, "*/.system_generated/logs/transcript.jsonl*", _parse_agy_transcript),
        ):
            for path in log_files(base, pattern, stats):
                rec = self._record(path, stats, parser)
                if not rec:
                    continue
                stats["scanned"] += 1
                dates = rec.get("read_dates") or {}
                if rec.get("first_date"):
                    self.client_dates[agy].append(rec["first_date"])
                for target, date in rec.get("read_events", []):
                    self.events.append((agy, rec["conv_id"], date, target, "读取成功"))
                for key in ("signals", "candidate_paths"):
                    for target in rec.get(key) or ():
                        self.events.append((agy, rec["conv_id"], dates.get(target, ""), target, "读取线索"))
                paths = [Path(m) for m in rec.get("agy_paths") or ()]
                if paths:
                    stamp = rec["conv_mtime"]
                    if stamp >= self.agy_snapshots.get(surface, ("",))[0]:
                        self.agy_snapshots[surface] = (stamp, paths)
                    if not self.agy_desktop[0] or stamp >= self.agy_desktop[0]:
                        self.agy_desktop = (stamp, paths)

        cache = self._get_cache()
        cache.prune(self._seen_cache_keys())
        cache.save()
