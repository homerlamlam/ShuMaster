"""Offline inventory and session-level evidence. No client launch, network or
generated commands."""

import datetime as dt
import os
import re
import shlex
import unicodedata
import uuid
from collections import Counter, defaultdict
from contextlib import suppress
from itertools import islice
from pathlib import Path

import dashboard
import optimize
import skill_match
from agent_metrics import agy_origins, client_metrics, exclusive_surface
from audit_metrics import (
    applicable_clients,
    apply_profile_rules,
    attribute,
    coverage,
    has_history,
    label_plugins,
)
from audit_rows import (
    STALE_DAYS,
    build_budget,
    estimate_catalog_tokens,
    inventory_totals,
    label_row,
    row_est_tokens,
    row_visibility,
    stale_date,
    suggest_row,
    summarize_plugins,
    usage_counts,
)
from codex_catalog import annotate_codex_catalog
from health_clients import (
    AGY_SKILL_RE,
    CODEX_BUDGET_RE,
    ClientScannerMixin,
    actions,
    bench,
    contents,
    logical,
    norm,
    read_only_open,
    result_ok,
    stamp,
    visibility_defaults,
)
from local_io import read_json, write_json, write_records
from local_profile import has_file_issue, profile, referenced_skills
from overlap import find_overlap_groups
from platform_utils import scan_path
from scan_cache import CACHE_VERSION, ScanCache, local_calendar
from scan_history import (
    compare_scans,
    completed_scans,
    diff_audits,
    recent_report,
    resolve_scan,
)

BASE = Path(__file__).resolve().parents[1]
USER_HOME_RE = re.compile(
    r"(?i)(?:[A-Za-z]:[/\\]Users[/\\]|/Users/|/home/)"
    r"[^/\\:|<>\x22'\x60\s]+(?:[ \t]+[^/\\:|<>\x22'\x60\s]+)*"
)

__all__ = [
    "AGY_SKILL_RE",
    "Audit",
    "BASE",
    "CODEX_BUDGET_RE",
    "STALE_DAYS",
    "actions",
    "bench",
    "build_budget",
    "build_cleanup_plan",
    "build_headline",
    "compare_scans",
    "completed_scans",
    "contents",
    "diff_audits",
    "disable_guide",
    "estimate_catalog_tokens",
    "export_sanitized",
    "find_overlap_groups",
    "logical",
    "norm",
    "read_only_open",
    "recent_report",
    "resolve_scan",
    "result_ok",
    "row_est_tokens",
    "row_visibility",
    "sanitize_audit",
    "scan",
    "scan_report",
    "stamp",
    "suggest_row",
    "summarize_plugins",
]


def _headline(kind, count, title, names=()):
    return dict(kind=kind, count=count, title=title, samples=list(islice(names, 5)))


def _headlines(rows, summary, codex, plugins):
    omitted = codex.get("omitted_count")
    if codex.get("warning") or omitted:
        detail = f"省略 {omitted} 条" if omitted else "省略数量未知"
        yield _headline(
            "visibility",
            omitted,
            f"Codex 会话报告目录超限，{detail}。无法据此确定具体条目。",
        )
    elif summary["no_desc"]:
        n = summary["no_desc"]
        yield _headline(
            "visibility",
            n,
            f"Codex 清单中 {n} 项仅列名称和位置，可能是默认设置",
            (
                r["name"]
                for r in rows
                if r["visibility_by_client"].get("Codex") == "去简介可见"
            ),
        )
    if (n := summary["disable_candidates"]) > 0:
        yield _headline(
            "disable_candidates",
            n,
            f"{n} 个个人 Skill 超过 {STALE_DAYS} 天无记录，可先停用观察",
            (r["name"] for r in rows if r["suggestion"] == "可停用观察"),
        )
    duplicates = [r["name"] for r in rows if r["copies"] > 1 or r["namesakes"] > 1]
    if summary["duplicate_groups"] > 0 or duplicates:
        n = len(duplicates)
        yield _headline(
            "duplicates", n, f"{n} 个条目存在同名或内容重复，建议先核对来源", duplicates
        )
    issues = [r["name"] for r in rows if has_file_issue(r)]
    if (n := summary.get("file_issues", len(issues))) > 0:
        yield _headline(
            "issues", n, f"{n} 个 Skill 存在文件异常（缺格式字段或引用断链）", issues
        )
    if (n := summary["recent"]) > 0:
        yield _headline(
            "recent",
            n,
            f"近 30 天有 {n} 个 Skill 留下可核对的使用记录",
            (r["name"] for r in rows if r["recent"] > 0),
        )
    if (n := summary["plugins"]) > 0:
        active = sorted(k for k, v in plugins.items() if v["used"] > 0)
        yield _headline(
            "plugins",
            n,
            f"发现 {n} 个插件来源，其中 {len(active)} 个插件有使用记录",
            active,
        )


def build_headline(rows, summary, visibility_info, plugin_summary):
    items = _headlines(rows, summary, visibility_info["codex"], plugin_summary)
    return list(islice(items, 3))


def disable_guide(row, plugin_summary):
    if row["suggestion"] == "可停用观察" and row["group"] == "个人":
        skill_dir = Path(row["path"]).parent
        disabled_dir = (
            skill_dir.parent.parent
            / (skill_dir.parent.name + "-disabled")
            / skill_dir.name
        )
        return dict(
            mode="move_folder",
            disable_path=str(disabled_dir),
            disable_hint="将技能目录移至同级停用文件夹观察两周（勿直接删除），确认无影响再决定去留。",
            restore_hint=f"移回原目录 {skill_dir} 即可恢复。",
        )
    if (
        row["group"] == "插件"
        and row["plugin"]
        and plugin_summary.get(row["plugin"], {}).get("reviewable")
    ):
        return dict(
            mode="disable_plugin",
            plugin=row["plugin"],
            disable_hint=(
                "该插件暂无使用记录；"
                f"可在对应客户端停用整个插件 {row['plugin']}，"
                "不要单删内部 SKILL.md。"
            ),
            restore_hint=f"重新启用插件 {row['plugin']} 即可恢复。",
        )
    return None


def _ps_quote(value):
    return "'" + str(value).replace("'", "''") + "'"


def _move_ps(source, dest):
    return (
        f"New-Item -ItemType Directory -Force -Path {_ps_quote(Path(dest).parent)} "
        f"| Out-Null; Move-Item -LiteralPath {_ps_quote(source)} "
        f"-Destination {_ps_quote(dest)}"
    )


def _move_sh(source, dest):
    return (
        f"mkdir -p {shlex.quote(str(Path(dest).parent))} && "
        f"mv {shlex.quote(source)} {shlex.quote(dest)}"
    )


def build_cleanup_plan(rows, plugin_summary):
    """Build a strictly read-only, reversible cleanup suggestion plan."""
    personal_moves = []
    for r in rows:
        guide = r.get("disable_guide") or {}
        if guide.get("mode") != "move_folder":
            continue
        source = str(Path(r["path"]).parent)
        dest = str(guide["disable_path"])
        personal_moves.append(
            dict(
                name=r["name"],
                source=source,
                destination=dest,
                disable_cmd_ps=_move_ps(source, dest),
                disable_cmd_sh=_move_sh(source, dest),
                restore_cmd_ps=_move_ps(dest, source),
                restore_cmd_sh=_move_sh(dest, source),
            )
        )
    unused_plugins = [
        dict(
            plugin=pname,
            count=ps["count"],
            est_tokens=ps["est_tokens"],
            hint=(
                f"在对应客户端停用插件 {pname}（不删除内部 SKILL.md），"
                "需要时可重新启用。"
            ),
        )
        for pname, ps in sorted(
            plugin_summary.items(), key=lambda kv: (-kv[1]["est_tokens"], kv[0])
        )
        if ps.get("reviewable")
    ]
    return dict(
        read_only=True,
        personal_moves=personal_moves,
        unused_plugins=unused_plugins,
    )


def sanitize_audit(audit, home=None):
    """Minimize shared audit data first, then redact home and account spellings."""
    target = Path(home) if home is not None else Path.home()
    if "rows" in audit:
        from audit_share import share_view
        audit = share_view(audit, target)
    variants = {str(target), target.as_posix(), str(target).replace("/", "\\")}
    names = "|".join(map(re.escape, sorted(variants, key=len, reverse=True)))
    prefix = re.compile(rf"(?:{names})(?=$|[/\\])", re.I)
    account = re.compile(
        r"(local-agent-mode-sessions[/\\]skills-plugin[/\\])[^/\\]+[/\\][^/\\]+(?=[/\\]|$)",
        re.I,
    )

    def clean(value):
        if isinstance(value, str):
            text = USER_HOME_RE.sub("<USER_HOME>", prefix.sub("<USER_HOME>", value))
            return account.sub(r"\g<1><ACCOUNT>/<ORG>", text)
        if isinstance(value, list):
            return [clean(v) for v in value]
        if isinstance(value, dict):
            return {clean(k): clean(v) for k, v in value.items()}
        return value

    safe = dict(clean(audit), sanitized=True)
    # Scope and snapshot location are for local comparisons only.
    safe.pop("scope", None)
    safe.get("visibility", {}).get("codex", {}).pop("cwd", None)
    return safe


def export_sanitized(scan_dir, home=None):
    """Write audit-safe.json and index-safe.html into an existing scan folder."""
    folder = Path(scan_dir)
    raw = read_json(folder / "audit.json")
    safe = sanitize_audit(raw, home=home)
    safe_audit = folder / "audit-safe.json"
    write_records(safe_audit, safe)
    dashboard.build(folder, safe, filename="index-safe.html")
    return dict(audit=safe_audit, report=folder / "index-safe.html")


class Audit(ClientScannerMixin):
    def __init__(self, home=None, workspace=None, use_cache=None):
        self.scan_system_roots = home is None
        self.home = Path(home or Path.home())
        self.workspace = scan_path(workspace).resolve() if workspace else None
        self.xdg = (
            Path(os.getenv("XDG_CONFIG_HOME") or self.home / ".config")
            if home is None
            else self.home / ".config"
        )
        self.cod = (
            Path(os.getenv("CODEX_HOME") or self.home / ".codex")
            if home is None
            else self.home / ".codex"
        )
        self.claude_dir = (
            Path(os.getenv("CLAUDE_CONFIG_DIR") or self.home / ".claude")
            if home is None
            else self.home / ".claude"
        )
        self.gem_home = (
            Path(os.getenv("GEMINI_CLI_HOME") or self.home)
            if home is None
            else self.home
        )
        self.gem = self.gem_home / ".gemini"
        self.agy = self.home / ".gemini/antigravity-cli"
        self._cache = ScanCache(
            enabled=(home is None) if use_cache is None else bool(use_cache)
        )
        self._cache_seen = set()
        self.files = {}
        self.alias = {}
        self._folded_aliases = None
        self.desktop = (0, [])
        self.agy_desktop = ("", [])
        self.codex_vis = visibility_defaults()
        self.events = []
        self.calls = set()
        self.dates = []
        self.client_dates = defaultdict(list)
        self.client_cwds = defaultdict(set)
        self.project_roots = []
        self.stats = {
            k: dict(scanned=0, excluded=0, errors=0)
            for k in ["Codex", "Claude Code", "Gemini CLI", "Antigravity"]
        }
        self.errors = 0
        self.byname = defaultdict(set)
        self.name_origins = defaultdict(set)
        self.versions = defaultdict(set)
        self.sources = defaultdict(set)
        self.seen = set()
        self.sources_by_thread = set()
        self._builtin_mirrors = {}

    def path_key(self, target):
        """Use filesystem identity for spelling variants on POSIX volumes."""
        target = norm(target)
        key = self.alias.get(target)
        if key is not None or not target.startswith("/") or target.startswith("//"):
            return key

        def folded(path):
            return unicodedata.normalize("NFC", path.casefold())

        # Only stat variants of a known local path, never arbitrary log paths.
        if self._folded_aliases is None:
            self._folded_aliases = defaultdict(list)
            for alias in self.alias:
                self._folded_aliases[folded(alias)].append(alias)
        for alias in self._folded_aliases.get(folded(target), ()):
            with suppress(OSError, ValueError):
                if Path(target).samefile(alias):
                    return self.alias[alias]
        return None

    def _builtin_mirror(self, path, row, key):
        # Only the matching CLI and desktop builtins are known mirror roots.
        # An equal document says nothing about adjacent scripts or resources.
        roots = (
            norm(self.agy / "builtin/skills"),
            norm(self.agy.parent / "antigravity/builtin/skills"),
        )
        if norm(path.parent.parent) not in roots or row.get("links"):
            return None
        try:
            if list(path.parent.iterdir()) != [path]:
                return None
        except OSError:
            self.errors += 1
            return None
        identity = (path.parent.name, row["hash"])
        existing = self._builtin_mirrors.setdefault(identity, key)
        return existing if existing != key else None

    def add(self, f, kind, client, plugin="", *, canonical=None, details=None):
        if f.name.lower() != "skill.md" and not (details or {}).get("single_file"):
            return
        try:
            self._folded_aliases = None
            path = canonical or f.resolve()
            key = norm(path)
            if key not in self.files:
                x = details if details is not None else profile(f)
                if kind == "系统" and client == "Antigravity":
                    existing = self._builtin_mirror(f, x, key)
                    if existing is not None:
                        self.alias[norm(f)] = self.alias[key] = existing
                        self.sources[existing].add(client)
                        self.files[existing]["builtin_mirror"] = True
                        return
                x.update(group=kind, plugin=plugin, desktop=False)
                self.files[key] = x
            # A symlink or junction can expose one file under a different name
            # and scope. Register the spelling only against that discovery root.
            row = self.files[key]
            names = {f.stem if row.get("single_file") else f.parent.name,
                     row.get("declared_name")} - {"", None}
            if plugin:
                names.update({plugin + ":" + name for name in names})
            for name in names:
                label = name.casefold()
                self.byname[label].add(key)
                self.name_origins[key, label].add((client, kind, f))
            alias = key if f == path else norm(f)
            self.alias[alias] = self.alias[key] = key
            if "/plugins/cache/" in alias:
                self.versions[logical(alias)].add(key)
            self.sources[key].add(client)
            if kind != "个人" or f != path or len(self.sources[key]) > 1:
                self.files[key]["managed"] = True
        except (ValueError, OSError, RuntimeError, OverflowError):
            self.errors += 1

    def _namesakes(self, row):
        return (self.byname[row["name"].casefold()] |
                self.byname.get((row["declared_name"] or "").casefold(), set()))

    def _catalog_visibility(self):
        has_codex_snapshot = bool(self.desktop[1])
        snapshots = getattr(self, "agy_snapshots", {})
        has_agy_snapshot = bool(self.agy_desktop[1] or snapshots)
        agy_keys = {source: {self.path_key(p) for p in paths} - {None}
                    for source, (_, paths) in snapshots.items()}
        agy_visible_keys = {self.path_key(p) for p in self.agy_desktop[1]} - {None}
        for keys in agy_keys.values():
            agy_visible_keys.update(keys)
        visibility_info = dict(
            codex=dict(
                has_snapshot=has_codex_snapshot,
                catalog_rows=len(self.desktop[1]),
                omit_descriptions=self.codex_vis["omit_descriptions"],
                budget_chars=self.codex_vis.get("budget_chars"),
                cwd=self.codex_vis.get("cwd"),
                budget_tokens=self.codex_vis["budget_tokens"],
                used_tokens=self.codex_vis["used_tokens"],
                used_chars=self.codex_vis["used_chars"],
                omitted_count=self.codex_vis["omitted_count"],
                warning=self.codex_vis["warning"],
                descriptions_present=self.codex_vis["descriptions_present"],
            ),
            antigravity=dict(
                has_snapshot=has_agy_snapshot,
                sources={
                    name: dict(
                        catalog_rows=len(paths),
                        file_date=ts[:10],
                        matched_entries=len(agy_keys[name]),
                        **getattr(self, "agy_snapshot_metrics", {}).get(name, {}),
                    )
                    for name, (ts, paths) in snapshots.items()
                },
                catalog_rows=len(agy_visible_keys),
                date=self.agy_desktop[0][:10] if self.agy_desktop[0] else "",
            ),
        )
        return visibility_info, agy_keys, agy_visible_keys

    def _inventory(self, hits, leads, observed, origins, today, recent):
        visibility, agy_keys, agy_visible_keys = self._catalog_visibility()
        byhash = Counter(r["hash"] for r in self.files.values())
        referenced = referenced_skills(self.files.values())
        stale_cutoff = stale_date(today)
        codex = observed.get("Codex", {})
        eligible_since = None
        if (
            codex.get("state") == "observed_90d"
            and stamp(self.desktop[0]) == today
            and not self.codex_vis["warning"]
            and not self.codex_vis["omitted_count"]
        ):
            eligible_since = codex["first"]
        for k, r in self.files.items():
            events = hits.get(k, ())
            clients = sorted(self.sources[k])
            apply_profile_rules(r, clients)
            row_earliest = (
                eligible_since
                if clients == ["Codex"]
                and r.get("configured_enabled") is not False
                and all(ev[2] for ev in events)
                else None
            )
            relevant = applicable_clients(self, r, clients)
            surface = exclusive_surface(origins, k)
            covered_clients = relevant
            if surface and not getattr(self, "agy_surface_sessions", {}).get(surface):
                covered_clients = relevant - {"Antigravity"}
            covered = has_history(self, r, covered_clients, observed)
            r.update(
                **usage_counts(events, leads[k], covered, recent, today),
                observed_90d=bool(row_earliest),
                applicable_clients=sorted(relevant),
                old_enough=bool(r.get("mtime") and r["mtime"] <= stale_cutoff),
                agy_sources=[name for name, keys in agy_keys.items() if k in keys],
                clients=clients,
                agy_visible=k in agy_visible_keys,
                est_tokens=row_est_tokens(r),
                copies=byhash[r["hash"]],
                namesakes=len(self._namesakes(r)),
            )
            r["visibility"], r["visibility_note"] = row_visibility(
                r,
                self.codex_vis,
                visibility["codex"]["has_snapshot"],
                surface in agy_keys
                if surface
                else visibility["antigravity"]["has_snapshot"],
            )
            label_row(
                r,
                row_earliest,
                today,
                referenced=Path(r["path"]) in referenced,
                cutoff=stale_cutoff,
            )
        if stamp(self.desktop[0]) == today and self.desktop[1]:
            annotate_codex_catalog(
                self.files.values(), self.cod / "plugins/cache", self.desktop[1]
            )
        return self._report_rows(), visibility, byhash

    def _report_rows(self):
        # Hide receipt prefixes. Resolve peers after collecting all clients.
        rows = sorted(
            (
                {k: v for k, v in row.items() if k != "_receipt_prefix"}
                for row in self.files.values()
            ),
            key=lambda r: (-r["sessions"], -r["reads"], r["name"]),
        )
        for r in rows:
            peers = [self.files[k] for k in sorted(self._namesakes(r))]
            if len(peers) > 1:
                r["shadow_peers"] = [
                    dict(
                        path=p["path"],
                        clients=p["clients"],
                        group=p["group"],
                        hash_same=(p["hash"] == r["hash"]),
                        lines=p.get("lines", 0),
                        mtime=p.get("mtime", ""),
                    )
                    for p in peers
                    if p["path"] != r["path"]
                ]
        return rows

    def summarize(self):
        now = dt.date.today()
        today = now.isoformat()
        recent = (now - dt.timedelta(days=29)).isoformat()
        hits, leads, unresolved = attribute(self, today)
        observed = coverage(self, today, unresolved, STALE_DAYS)
        origins = agy_origins(self)
        rows, visibility_info, hashes = self._inventory(
            hits, leads, observed, origins, today, recent
        )
        label_plugins(rows)
        plugin_summary = summarize_plugins(rows)
        for r in rows:
            guide = disable_guide(r, plugin_summary)
            if guide:
                r["disable_guide"] = guide
            r["bench_match"] = skill_match.match_skill(r)
        budget_info = build_budget(rows, plugin_summary, visibility_info)
        per_agent, session_count = client_metrics(
            self, hits, recent, today, visibility_info, origins
        )
        visibility_info["codex"]["estimated_full_tokens"] = budget_info[
            "estimated_full_tokens"
        ]
        overlap_groups = find_overlap_groups(rows, limit=None)
        cleanup_plan = build_cleanup_plan(rows, plugin_summary)
        total = inventory_totals(
            rows, plugin_summary, overlap_groups, session_count, hash_counts=hashes
        )
        headline = build_headline(rows, total, visibility_info, plugin_summary)
        audit = dict(
            schema=2,
            scope=dict(
                workspace=str(self.workspace) if self.workspace else None,
                parser_version=CACHE_VERSION,
                compressed_history=not self.stats["Codex"].get(
                    "compressed_unavailable"
                ),
                calendar=local_calendar(),
                project_roots=[str(root) for root in self.project_roots],
                roots=[
                    str(p)
                    for p in (self.home, self.cod, self.gem, self.claude_dir, self.xdg)
                ],
            ),
            date=today,
            rows=rows,
            summary=total,
            visibility=visibility_info,
            plugins=plugin_summary,
            budget=budget_info,
            overlap_groups=overlap_groups[:15],
            cleanup_plan=cleanup_plan,
            headline=headline,
            clients=self.stats,
            agent_metrics=per_agent,
            history=dict(
                discovery_errors=self.errors,
                coverage=observed,
                codex_compression={
                    k: v
                    for k, v in self.stats["Codex"].items()
                    if k.startswith("compressed_")
                },
                unresolved_events=sum(unresolved.values()),
                unsupported=sum(v.get("unsupported", 0) for v in self.stats.values()),
                logs=sum(s["scanned"] for s in self.stats.values()),
                excluded=sum(s["excluded"] for s in self.stats.values()),
                codex_sessions=len(self.sources_by_thread),
                earliest_codex=min(
                    (d for d in self.dates if d and d <= today), default=""
                ),
                catalog_date=stamp(self.desktop[0]) if self.desktop[0] else "",
                catalog_rows=len(self.desktop[1]),
                errors=self.errors + sum(s["errors"] for s in self.stats.values()),
            ),
            source="local",
        )
        audit["optimization"] = optimize.build_optimization_plan(audit)
        return audit

    def run(self):
        self.codex()
        self.discover(workspace=self.workspace)
        self.other()
        return self.summarize()


def scan(
    dest=None, briefs=None, workspace=None, use_cache=None, *, report_agent="unknown"
):
    return scan_report(
        dest, briefs, workspace, use_cache=use_cache, report_agent=report_agent
    )[0]


def scan_report(
    dest=None, briefs=None, workspace=None, use_cache=None, *, report_agent="unknown"
):
    dest = dest or BASE / "health" / (
        dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:5]
    )
    dest.mkdir(parents=True, exist_ok=False)
    try:
        audit = Audit(workspace=workspace, use_cache=use_cache).run()
        audit["report_agent"] = report_agent or "unknown"
        if briefs:
            keep = {
                r["hash"]: briefs[r["hash"]]
                for r in audit["rows"]
                if r["hash"] in briefs
            }
            write_json(dest / "briefs.json", keep)
        dashboard.build(dest, audit)
        # audit.json is the completion marker used by diff, export and resume.
        write_records(dest / "audit.json", audit)
    except BaseException:
        # The directory was reserved above. Never remove unrecognized files.
        for name in (
            "index.html", "questions.html", "briefs.json", "briefs-needed.json"
        ):
            with suppress(OSError):
                (dest / name).unlink()
        with suppress(OSError):
            dest.rmdir()
        raise
    s = audit["summary"]
    print(f"Local skills: {s['entries']} entries, {s['unique_names']} names.")
    print(
        f"Recorded activity: {s['used']} (30 days: {s['recent']}). "
        f"Leads only: {s['leads']}. No evidence: {s['no_trace']}."
    )
    print(
        f"History unknown: {s['usage_unknown']}. "
        f"Unresolved events: {audit['history']['unresolved_events']}."
    )
    print("Offline report:", dest / "index.html", flush=True)
    return dest, audit
