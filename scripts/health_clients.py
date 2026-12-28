"""Multi-ecosystem skill discovery and offline client log coordination."""

import json
import os
import re
import stat
from pathlib import Path

if __package__:
    from . import skill_locations
    from .health_agy import (
        _SKILL_PATH_EXTRACT_RE,
        AGY_SKILL_RE,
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
    from .health_sessions import (
        claude_session,
        collect_json_sessions,
        gemini_session,
        project_index,
    )
    from .local_profile import claude_installs, folder_profiles, profile
    from .platform_utils import scan_path, workspace_roots
    from .scan_cache import ScanCache, file_key
else:
    import skill_locations
    from health_agy import (
        _SKILL_PATH_EXTRACT_RE,
        AGY_SKILL_RE,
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
    from health_sessions import (
        claude_session,
        collect_json_sessions,
        gemini_session,
        project_index,
    )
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

WORKSPACE_SKILL_DIRS = skill_locations.WORKSPACE_SKILL_DIRS


def _accept_rollout(rec, seen_pages, stats, compressed):
    """Count a stored page at most once, keeping continuations of one thread."""
    if not rec or not rec.get("ok"):
        stats["errors"] += 1
        return False
    if rec.get("excluded"):
        stats["excluded"] += 1
        return False
    if rec.get("unsupported"):
        stats["unsupported"] += 1
        if compressed:
            stats["compressed_unreadable"] = stats.get("compressed_unreadable", 0) + 1
        return False
    page = rec["thread"], tuple(rec.get("page", ()))
    if page in seen_pages:
        stats["duplicates"] = stats.get("duplicates", 0) + 1
        return False
    seen_pages.add(page)
    return True


def _merge_call(previous, current):
    """A receipt outranks a hint. Combine the candidates of unresolved hints."""
    if not previous[4].endswith("线索"):
        return previous
    if not current[4].endswith("线索"):
        return current
    if len(current) <= 6:
        return previous
    prior = previous[6] if len(previous) > 6 else []
    merged = sorted(set(prior).union(current[6]))
    return (*current[:6], merged, *current[7:])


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
        if __package__:
            from . import rollout_io, rollout_runtime
        else:
            import rollout_io
            import rollout_runtime
        stats = self.stats["Codex"]
        stats.setdefault("unsupported", 0)
        cache = self._get_cache()
        seen_keys = self._seen_cache_keys()
        latest = None
        identified_calls = {}
        seen_pages = set()
        for path, rec in rollout_io.iter_records(
            self.cod,
            self.home,
            stats,
            cache,
            seen_keys,
            _parse_codex_file,
            runtime=rollout_runtime,
        ):
            compressed = rollout_io.compressed(path)
            if not _accept_rollout(rec, seen_pages, stats, compressed):
                continue
            cwd = self._codex_source(rec, stats, compressed)
            self._codex_events(rec, cwd, identified_calls, stats)
            if rec.get("has_signal"):
                latest = self._codex_catalog(rec, cwd, latest)

    def _codex_source(self, rec, stats, compressed):
        self.seen.add(rec["thread"])
        if rec.get("page"):
            stats["continuations"] = stats.get("continuations", 0) + 1
        self.sources_by_thread.add(rec["sid"])
        stats["scanned"] += 1
        if compressed:
            stats["compressed_scanned"] = stats.get("compressed_scanned", 0) + 1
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
        return cwd

    def _codex_events(self, rec, cwd, identified_calls, stats):
        ids = rec.get("event_ids") or ()
        for i, event in enumerate(rec.get("events") or ()):
            current = (*event, cwd) if cwd and len(event) == 5 else tuple(event)
            cid = ids[i] if i < len(ids) else None
            if (isinstance(cid, str) and cid) or type(cid) is int:
                identity = rec["sid"], cid, event[3]
                if identity in identified_calls:
                    stats["duplicate_calls"] = stats.get("duplicate_calls", 0) + 1
                    pos = identified_calls[identity]
                    self.events[pos] = _merge_call(self.events[pos], current)
                    continue
                identified_calls[identity] = len(self.events)
            self.events.append(current)

    def _codex_catalog(self, rec, cwd, latest):
        # A newer warning without a catalog cannot describe an older thread.
        if self.workspace and norm(cwd) != norm(self.workspace):
            return latest
        paths = [Path(p) for p in rec.get("paths") or ()]
        vis = _deserialize_vis(rec["visibility"])
        rank = bool(paths), vis["timestamp"], str(rec["thread"])
        if latest is None or rank > latest:
            vis["cwd"] = cwd
            self.codex_vis = vis
            if paths:
                self.desktop = vis["timestamp"], paths
            return rank
        return latest

    def _add_folder(self, base, kind, client, plugin=""):
        clients = (client,) if isinstance(client, str) else client
        try:
            for entry in folder_profiles(scan_path(base)):
                if entry is None:
                    self.errors += len(clients)
                    continue
                path, canonical, details = entry
                for source in clients:
                    self.add(
                        path, kind, source, plugin, canonical=canonical, details=details
                    )
        except (OSError, RuntimeError):
            self.errors += len(clients)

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
        ag = self.home / ".gemini"
        self._personal_folders(ag)
        self._project_folders(ws)
        self._bundled_folders(ag)
        self._codex_desktop_entries()
        self._claude_plugins()

        if __package__:
            from .health_desktop import discover_desktop
        else:
            from health_desktop import discover_desktop

        discover_desktop(self)

    def _personal_folders(self, ag):
        xdg = getattr(self, "xdg", self.home / ".config")
        for base, clients in skill_locations.personal_folders(
            self.home, xdg, self.cod, self.claude_dir, self.gem, self.agy
        ):
            self._add_folder(base, "个人", clients)
        if self.gem_home != self.home:
            self._add_folder(self.gem_home / ".agents/skills", "个人", "Gemini CLI")
        self._extra_locations(self.home, "个人", xdg / "opencode/skills", ag / "config")
        for ext in (self.gem / "extensions").glob("*/skills"):
            self._add_folder(ext, "插件", "Gemini CLI", ext.parent.name)

    def _project_folders(self, ws):
        if ws is not None and self._available(ws, stat.S_ISDIR):
            self.project_roots = list(self._roots(ws))
            for root in self.project_roots:
                for rel, client in WORKSPACE_SKILL_DIRS:
                    self._add_folder(root / rel, "项目", client)
                self._extra_locations(
                    root, "项目", root / ".opencode/skills", root / ".agents"
                )
                for rel in (".agents/plugins", "_agents/plugins"):
                    self._add_agy_plugins(root / rel, "项目")

    def _bundled_folders(self, ag):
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

    def _codex_desktop_entries(self):
        cache = self.cod / "plugins/cache"
        configured = self._codex_settings(cache)
        prefix = norm(cache) + "/"
        for f in self.desktop[1]:
            name = norm(f)
            if name.startswith(prefix) and f.is_relative_to(cache):
                rel = f.relative_to(cache).parts
                if (
                    len(rel) >= 5
                    and ".." not in rel
                    and norm(cache.joinpath(*rel[:2])) not in configured
                    and self._available(f)
                ):
                    self.add(f, "插件", "Codex", rel[1])
            key = self.path_key(name)
            if key:
                self.files[key]["desktop"] = True
                descriptions = self.codex_vis.get("description_by_path", {})
                if name in descriptions:
                    descriptions[norm(self.files[key]["path"])] = descriptions[name]

    def _claude_plugins(self):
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
                    if (
                        not isinstance(opts, dict)
                        or not isinstance(opts.get("enabled"), bool)
                        or not re.fullmatch(r"[\w-][\w.-]*@[\w-][\w.-]*", pid)
                    ):
                        continue
                    p = cache / registry / name
                    states[norm(p)] = opts["enabled"]
                    versions = [v for v in p.glob("*/skills") if v.is_dir()]
                    if versions:
                        newest = max(
                            versions, key=lambda v: (v.stat().st_mtime_ns, str(v))
                        )
                        self._add_folder(newest, "插件", "Codex", name)
                rules = config.get("skills", {}).get("config", [])
                for key, row in self.files.items():
                    if not self.sources[key].intersection(("Codex", "共享")):
                        continue
                    path = Path(row["path"])
                    state = None
                    if path.is_relative_to(cache):
                        state = states.get(
                            norm(cache.joinpath(*path.relative_to(cache).parts[:2]))
                        )
                    # Only one selector is valid per rule. Later matching rules
                    # override earlier ones.
                    enabled = None
                    for rule in rules:
                        if not isinstance(rule, dict) or not isinstance(
                            rule.get("enabled"), bool
                        ):
                            continue
                        if ("path" in rule) == ("name" in rule):
                            continue
                        if (
                            rule.get("name")
                            == (row.get("declared_name") or row["name"])
                            or self.path_key(rule.get("path", "")) == key
                        ):
                            enabled = rule["enabled"]
                    if state is not None:
                        row["plugin_configured_enabled"] = state
                    if enabled is not None or state is not None:
                        row["configured_enabled"] = (
                            state if enabled is None else enabled and state is not False
                        )
            except (*LOG_ERRORS, OSError):
                self.errors += 1
        return states

    def _extra_locations(self, root, kind, opencode, ag_config):
        for vendor in (".roo", ".agents"):
            for mode in (root / vendor).glob("skills-?*"):
                if skill_locations.scan_subdir(mode):
                    self._add_folder(mode, kind, "Roo Code")
        self._opencode_files(opencode, kind)
        self._agy_manifest(root, kind, ag_config)

    def _opencode_files(self, opencode, kind):
        # Only OpenCode supports these layouts. Don't recurse through directory links.
        if self._available(opencode, stat.S_ISDIR):
            for folder, dirs, names in os.walk(opencode):
                base = Path(folder)
                dirs[:] = [n for n in dirs if skill_locations.scan_subdir(base / n)]
                if base == opencode:
                    for name in names:
                        if not name.endswith(".md") or name == "SKILL.md":
                            continue
                        f = base / name
                        try:
                            self.add(
                                f,
                                kind,
                                "OpenCode",
                                details=profile(f, single_file=True),
                            )
                        except (OSError, ValueError, RuntimeError, OverflowError):
                            self.errors += 1
                elif base.parent != opencode and "SKILL.md" in names:
                    self.add(base / "SKILL.md", kind, "OpenCode")

    def _agy_manifest(self, root, kind, ag_config):
        manifest = ag_config / "skills.json"
        if not self._available(manifest):
            return
        try:
            data = json.loads(manifest.read_bytes())
            entries = data.get("entries", [])
            if not isinstance(entries, list):
                raise ValueError("Invalid entries")
            blocked = set(skill_locations.manifest_list(data.get("exclude", [])))
            boundary = root.resolve()
        except (*LOG_ERRORS, OSError, RuntimeError):
            self.errors += 1
            return

        base = root if kind == "项目" else ag_config
        for item in entries:
            try:
                for file in skill_locations.manifest_files(
                    base, boundary, item, blocked
                ):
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
                if rec.get("ok", True) and not rec.get("unsupported"):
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

        if __package__:
            from .health_agy import collect_antigravity
        else:
            from health_agy import collect_antigravity
        collect_antigravity(self)

        cache = self._get_cache()
        cache.prune(self._seen_cache_keys())
        cache.save()
