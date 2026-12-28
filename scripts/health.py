"""Offline inventory and session-level evidence. No client launch, network or generated commands."""

import datetime as dt
import os
import re
import shlex
import unicodedata
import uuid
from collections import Counter, defaultdict
from contextlib import suppress
from pathlib import Path

import dashboard
from agent_metrics import agy_origins, client_metrics, exclusive_surface
from audit_metrics import (
    applicable_clients,
    apply_profile_rules,
    attribute,
    coverage,
    has_history,
    label_plugins,
    supported_sources,
)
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
from local_profile import est_text_tokens, profile
import optimize
from overlap import find_overlap_groups
from platform_utils import scan_path
from scan_history import recent_report as recent_report
from scan_cache import CACHE_VERSION, ScanCache, local_calendar
import skill_match

BASE = Path(__file__).resolve().parents[1]
STALE_DAYS = 90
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
    "contents",
    "diff_audits",
    "disable_guide",
    "estimate_catalog_tokens",
    "export_sanitized",
    "find_overlap_groups",
    "logical",
    "norm",
    "read_only_open",
    "result_ok",
    "row_est_tokens",
    "row_visibility",
    "sanitize_audit",
    "scan",
    "scan_report",
    "stamp",
    "suggest_row",
]


def row_est_tokens(row):
    name = row.get("declared_name") or row["name"]
    prefix = (row.get("plugin_id") or row.get("plugin") or "") + " " + name
    size = row.get("description_tokens")
    if size is None:
        size = est_text_tokens(row.get("description", ""))
    return est_text_tokens(prefix) + size + 6


def estimate_catalog_tokens(rows):
    return sum(
        row_est_tokens(r)
        for r in rows
        if ("Codex" in r["clients"] or "共享" in r["clients"]) and r.get("configured_enabled") is not False
    )


def row_visibility(row, vis, has_codex_snapshot, has_agy_snapshot=False):
    """Retain independent observations. The legacy label favors positive evidence."""
    clients = supported_sources(row["clients"])
    states = {c: "未知" for c in sorted(clients - {"共享"})}
    if row["desktop"]:
        described = vis.get("description_by_path", {}).get(norm(row["path"]))
        if described is None:
            described = not (vis["omit_descriptions"] is True or vis["descriptions_present"] is False)
        states["Codex"] = "可见" if described else "去简介可见"
    elif "Codex" in clients and has_codex_snapshot:
        states["Codex"] = "未在最近清单"
    if row.get("agy_visible"):
        states["Antigravity"] = "可见"
    elif "Antigravity" in clients and has_agy_snapshot:
        states["Antigravity"] = "未在最近清单"
    row["visibility_by_client"] = states
    for label in ("可见", "去简介可见", "未在最近清单"):
        if label in states.values():
            return label, "、".join(f"{c} {v}" for c, v in states.items())
    return "未知", "未获得适用的会话清单。"


def suggest_row(row, earliest_codex, today):
    stale_cutoff = (dt.date.fromisoformat(today) - dt.timedelta(days=STALE_DAYS)).isoformat()
    if row["copies"] > 1 or row["namesakes"] > 1:
        return ("需核实", "检测到同名或内容相同的 SKILL.md，请先核对来源路径后再决定。")
    if row["group"] == "插件":
        return ("按插件管理", "随插件整体提供，不建议单删其中文件；如不需要可停用整个插件。")
    if row["group"] == "项目":
        return ("随项目管理", "随当前代码库提供的项目级 Skill，请按团队规范评估，勿随意单删。")
    if row["group"] == "系统":
        return ("系统内置", "客户端内置条目，由客户端管理。")
    if row["recent"] > 0:
        return ("建议保留", "近 30 天有可核对的读取或激活记录（历史使用不等于质量增益）。")
    if row["reads"] > 0 and row["last"] and row["last"] >= stale_cutoff:
        return ("建议保留", "近 90 天内有读取记录。")
    if row["signals"] > 0:
        return ("需核实", "仅有未确认的读取线索或旧版路径线索，暂不建议停用。")
    mtime = row.get("mtime") or ""
    if mtime and mtime > stale_cutoff:
        return (
            "继续观察",
            "文件修改距今不足 90 天，尚无足够停用依据，暂不建议停用。",
        )
    if (row["visibility"] == "可见" and earliest_codex and earliest_codex <= stale_cutoff
            and row.get("configured_enabled") is not False and not _file_issues(row)
            and mtime and not row.get("single_file") and not row.get("managed")
            and (not row["reads"] or (row["last"] and row["last"] < stale_cutoff))):
        return (
            "可停用观察",
            "模型可见，但已超过 90 天未出现读取或触发记录；可先移出或停用两周观察，若无影响再决定是否删除（可随时恢复）。",
        )
    return (
        "继续观察",
        "暂无足够停用依据（历史跨度不足 90 天或尚未确认模型可见），暂不建议据此停用。",
    )


def _is_long_desc_issue(text):
    return str(text or "").startswith("简介偏长")


def _file_issues(row):
    codes = row.get("issue_codes")
    if codes is not None:
        if not any(c != "long_description" for c in codes):
            return []
    return [iss for iss in (row.get("issues") or ()) if not _is_long_desc_issue(iss)]


def build_headline(rows, summary, visibility_info, plugin_summary):
    items = []
    codex_vis = visibility_info["codex"]
    if codex_vis.get("warning") or codex_vis.get("omitted_count"):
        omitted = codex_vis.get("omitted_count")
        detail = f"省略 {omitted} 条" if omitted else "省略数量未知"
        items.append(dict(kind="visibility", count=omitted,
                          title=f"Codex 会话报告目录超限，{detail}。无法据此确定具体条目。", samples=[]))
    elif summary["no_desc"]:
        n = summary["no_desc"]
        items.append(dict(kind="visibility", count=n,
                          title=f"Codex 清单中 {n} 项仅列名称和位置，可能是默认设置",
                          samples=[r["name"] for r in rows
                                   if r["visibility_by_client"].get("Codex") == "去简介可见"][:5]))
    if summary["disable_candidates"] > 0:
        samples = [r["name"] for r in rows if r["suggestion"] == "可停用观察"][:5]
        items.append(
            dict(
                kind="disable_candidates",
                count=summary["disable_candidates"],
                title=f"{summary['disable_candidates']} 个个人 Skill 超过 {STALE_DAYS} 天无记录，可先停用观察",
                samples=samples,
            )
        )
    dup_rows = [r for r in rows if r["copies"] > 1 or r["namesakes"] > 1]
    if summary["duplicate_groups"] > 0 or dup_rows:
        items.append(
            dict(
                kind="duplicates",
                count=len(dup_rows),
                title=f"{len(dup_rows)} 个条目存在同名或内容重复，建议先核对来源",
                samples=[r["name"] for r in dup_rows[:5]],
            )
        )
    file_issue_rows = [r for r in rows if _file_issues(r)]
    file_issue_count = summary.get("file_issues", len(file_issue_rows))
    if file_issue_count > 0:
        issue_samples = [r["name"] for r in file_issue_rows][:5]
        items.append(
            dict(
                kind="issues",
                count=file_issue_count,
                title=f"{file_issue_count} 个 Skill 存在文件异常（缺格式字段或引用断链）",
                samples=issue_samples,
            )
        )
    if summary["recent"] > 0:
        samples = [r["name"] for r in rows if r["recent"] > 0][:5]
        items.append(
            dict(
                kind="recent",
                count=summary["recent"],
                title=f"近 30 天有 {summary['recent']} 个 Skill 留下可核对的使用记录",
                samples=samples,
            )
        )
    if summary["plugins"] > 0:
        active_plugins = [k for k, v in plugin_summary.items() if v["used"] > 0]
        items.append(
            dict(
                kind="plugins",
                count=summary["plugins"],
                title=f"发现 {summary['plugins']} 个插件来源，其中 {len(active_plugins)} 个插件有使用记录",
                samples=sorted(active_plugins)[:5],
            )
        )
    return items[:3]


def summarize_plugins(rows):
    plugin_summary = {}
    for r in rows:
        pname = r.get("plugin")
        if not pname:
            continue
        ps = plugin_summary.setdefault(
            pname,
            dict(
                count=0, used=0, recent=0, leads=0, no_trace=0, unknown=0,
                est_tokens=0, last="", reviewable=True
            ),
        )
        ps["count"] += 1
        ps["reviewable"] &= (r["observed_90d"] and r["old_enough"]
                              and r["history_status"] == "no_trace"
                              and r["visibility"] == "可见" and r["namesakes"] == 1
                              and r["copies"] == 1 and not _file_issues(r))
        ps["est_tokens"] += r["est_tokens"]
        if r["last"] and r["last"] > ps["last"]:
            ps["last"] = r["last"]
        if r["reads"]:
            ps["used"] += 1
            if r["recent"]:
                ps["recent"] += 1
        elif r["signals"]:
            ps["leads"] += 1
        elif r["history_status"] == "unknown":
            ps["unknown"] += 1
        else:
            ps["no_trace"] += 1
    return plugin_summary


def build_budget(rows, plugin_summary, visibility_info):
    """Keep hypothetical full-description estimates separate from observations."""
    codex_rows = [r for r in rows if "Codex" in supported_sources(r["clients"])
                  and r.get("configured_enabled") is not False]
    estimate = sum(r["est_tokens"] for r in codex_rows)
    by_client = Counter()
    for r in rows:
        for client in r.get("applicable_clients", r["clients"]):
            if (client == "Codex" or client in ("Claude Desktop", "VS Code")) and r.get("configured_enabled") is False:
                continue
            by_client[client] += r["est_tokens"]
    plugin_summary = summarize_plugins(codex_rows)
    plugins = set(plugin_summary)
    top = sorted(plugins, key=lambda p: (-plugin_summary[p]["est_tokens"], p))
    vis = visibility_info["codex"]
    return dict(
        estimated_full_tokens=estimate,
        all_estimated_tokens=sum(r["est_tokens"] for r in rows),
        by_client_tokens=dict(sorted(by_client.items())),
        budget_tokens=vis["budget_tokens"], budget_chars=vis.get("budget_chars"),
        host_tokens=vis["used_tokens"], host_chars=vis["used_chars"],
        overflow_confirmed=bool(vis["warning"] or vis["omitted_count"]),
        estimate_basis="按候选项名称和完整简介模拟，仅供比较文本体量",
        top_skills=[
            {k: r[k] for k in ("name", "group", "plugin", "est_tokens", "reads", "recent")}
            for r in sorted(codex_rows, key=lambda x: (-x["est_tokens"], x["name"]))[:10]
        ],
        top_plugins=[
            dict(plugin=p, **{k: plugin_summary[p][k] for k in
                              ("count", "used", "recent", "last", "est_tokens")},
                 share_pct=round(100 * plugin_summary[p]["est_tokens"] / estimate, 1))
            for p in top[:10]
        ],
        # The host snapshot and shared allowance have different scopes.
        recovery_plan=None,
    )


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
            disable_hint=f"该插件暂无使用记录；可在对应客户端停用整个插件 {row['plugin']}，不要单删内部 SKILL.md。",
            restore_hint=f"重新启用插件 {row['plugin']} 即可恢复。",
        )
    return None


def _ps_quote(value):
    return "'" + str(value).replace("'", "''") + "'"


def build_cleanup_plan(rows, plugin_summary):
    """Build a strictly read-only, reversible cleanup suggestion plan."""
    personal_moves = []
    for r in rows:
        guide = r.get("disable_guide") or {}
        if guide.get("mode") != "move_folder":
            continue
        source = str(Path(r["path"]).parent)
        dest = str(guide["disable_path"])
        dest_parent = str(Path(dest).parent)
        src_parent = str(Path(source).parent)
        personal_moves.append(
            dict(
                name=r["name"],
                source=source,
                destination=dest,
                disable_cmd_ps=(
                    f"New-Item -ItemType Directory -Force -Path {_ps_quote(dest_parent)} | Out-Null; "
                    f"Move-Item -LiteralPath {_ps_quote(source)} -Destination {_ps_quote(dest)}"
                ),
                disable_cmd_sh=(
                    f"mkdir -p {shlex.quote(dest_parent)} && mv {shlex.quote(source)} {shlex.quote(dest)}"
                ),
                restore_cmd_ps=(
                    f"New-Item -ItemType Directory -Force -Path {_ps_quote(src_parent)} | Out-Null; "
                    f"Move-Item -LiteralPath {_ps_quote(dest)} -Destination {_ps_quote(source)}"
                ),
                restore_cmd_sh=(
                    f"mkdir -p {shlex.quote(src_parent)} && mv {shlex.quote(dest)} {shlex.quote(source)}"
                ),
            )
        )
    unused_plugins = [
        dict(
            plugin=pname,
            count=ps["count"],
            est_tokens=ps["est_tokens"],
            hint=f"在对应客户端停用插件 {pname}（不删除内部 SKILL.md），需要时可重新启用。",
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
    account = re.compile(r"(local-agent-mode-sessions[/\\]skills-plugin[/\\])[^/\\]+[/\\][^/\\]+(?=[/\\]|$)", re.I)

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


def _row_diff_key(row):
    if row.get("path"):
        return norm(row["path"])
    return (row.get("name", "").casefold(), row.get("group", ""), row.get("plugin", ""))


def _row_brief(row):
    return dict(
        name=row.get("name", ""),
        group=row.get("group", ""),
        plugin=row.get("plugin", ""),
        est_tokens=row.get("est_tokens", 0),
    )


def diff_audits(old_audit, new_audit):
    old_scope, new_scope = old_audit.get("scope"), new_audit.get("scope")
    incomplete = any(a.get("history", {}).get("discovery_errors") for a in (old_audit, new_audit))
    if incomplete or old_scope != new_scope or old_audit.get("schema") != new_audit.get("schema"):
        return dict(available=True, comparable=False, added=[], removed=[], delta={},
                    newly_used=[], became_disable_candidates=[], visibility_change={},
                    reason=("扫描目录存在异常，不能推断安装或移除。" if incomplete else
                            "扫描根目录、工作区、时区或统计版本不同，不能推断安装或移除。"))
    old_map = {_row_diff_key(r): r for r in old_audit.get("rows", [])}
    new_map = {_row_diff_key(r): r for r in new_audit.get("rows", [])}
    added = [_row_brief(new_map[k]) for k in sorted(new_map.keys() - old_map.keys(), key=str)]
    removed = [_row_brief(old_map[k]) for k in sorted(old_map.keys() - new_map.keys(), key=str)]
    newly_used, newly_observed = [], []
    became_disable = []
    for k in sorted(old_map.keys() & new_map.keys(), key=str):
        o_row, n_row = old_map[k], new_map[k]
        if o_row.get("reads", 0) == 0 and n_row.get("reads", 0) > 0:
            # Undated or previously recorded activity can surface during a backfill.
            old_date = old_audit.get("date")
            backfill = old_scope and (not old_date or (n_row.get("last") or "") <= old_date)
            (newly_observed if backfill else newly_used).append(
                dict(
                    name=n_row.get("name", ""),
                    group=n_row.get("group", ""),
                    plugin=n_row.get("plugin", ""),
                    reads=n_row.get("reads", 0),
                    old_suggestion=o_row.get("suggestion", o_row.get("action", "")),
                )
            )
        if (
            o_row.get("suggestion") != "可停用观察"
            and n_row.get("suggestion") == "可停用观察"
        ):
            became_disable.append(
                dict(
                    name=n_row.get("name", ""),
                    group=n_row.get("group", ""),
                    plugin=n_row.get("plugin", ""),
                )
            )
    old_s = old_audit.get("summary", {})
    new_s = new_audit.get("summary", {})
    old_est = old_audit.get("budget", {}).get(
        "estimated_full_tokens",
        old_audit.get("visibility", {}).get("codex", {}).get("estimated_full_tokens", 0),
    )
    new_est = new_audit.get("budget", {}).get(
        "estimated_full_tokens",
        new_audit.get("visibility", {}).get("codex", {}).get("estimated_full_tokens", 0),
    )
    old_cv = old_audit.get("visibility", {}).get("codex", {})
    new_cv = new_audit.get("visibility", {}).get("codex", {})
    old_omit = old_cv.get("omit_descriptions")
    new_omit = new_cv.get("omit_descriptions")
    return dict(
        available=True, comparable=True,
        old_date=old_audit.get("date", ""),
        new_date=new_audit.get("date", ""),
        added=added,
        removed=removed,
        delta=dict(
            entries=new_s.get("entries", 0) - old_s.get("entries", 0),
            used=new_s.get("used", 0) - old_s.get("used", 0),
            recent=new_s.get("recent", 0) - old_s.get("recent", 0),
            no_trace=new_s.get("no_trace", 0) - old_s.get("no_trace", 0),
            truncated=new_s.get("truncated", 0) - old_s.get("truncated", 0),
            no_desc=new_s.get("no_desc", 0) - old_s.get("no_desc", 0),
            est_tokens=new_est - old_est,
        ),
        visibility_change=dict(
            old_omit_descriptions=old_omit,
            new_omit_descriptions=new_omit,
            restored_descriptions=(old_omit is True and new_omit is False),
            old_used_tokens=old_cv.get("used_tokens"),
            new_used_tokens=new_cv.get("used_tokens"),
        ),
        newly_used=newly_used,
        newly_observed=newly_observed,
        became_disable_candidates=became_disable,
    )


def compare_scans(health_dir=None, old_id=None, new_id=None):
    base = Path(health_dir or (BASE / "health"))
    scans = sorted(
        (p for p in base.iterdir() if p.is_dir() and (p / "audit.json").is_file()),
        key=lambda p: p.name,
    ) if base.is_dir() else []

    def resolve_scan(scan_id):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", scan_id):
            raise ValueError("Unknown scan ID")
        target = base / scan_id
        if target.resolve().parent != base.resolve() or not (target / "audit.json").is_file():
            raise ValueError("Unknown scan ID")
        return target

    if old_id or new_id:
        if not (old_id and new_id):
            raise ValueError("Specify both --old and --new scan IDs")
        old_dir = resolve_scan(old_id)
        new_dir = resolve_scan(new_id)
    else:
        if len(scans) < 2:
            return dict(
                available=False,
                reason="至少需要两次体检记录才能对比",
                scans=[p.name for p in scans],
            )
        old_dir, new_dir = scans[-2], scans[-1]

    old_audit = read_json(old_dir / "audit.json")
    new_audit = read_json(new_dir / "audit.json")
    result = diff_audits(old_audit, new_audit)
    result.update(old_id=old_dir.name, new_id=new_dir.name)
    return result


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
        self.gem_home = Path(os.getenv("GEMINI_CLI_HOME") or self.home) if home is None else self.home
        self.gem = self.gem_home / ".gemini"
        self.agy = self.home / ".gemini/antigravity-cli"
        self._cache = ScanCache(enabled=(home is None) if use_cache is None else bool(use_cache))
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

    def summarize(self):
        now = dt.date.today()
        today = now.isoformat()
        recent = (now - dt.timedelta(days=29)).isoformat()
        stale_cutoff = (now - dt.timedelta(days=STALE_DAYS)).isoformat()
        hits, leads, unresolved = attribute(self, today)
        def namesakes(r):
            return (self.byname[r["name"].casefold()] |
                    self.byname.get((r["declared_name"] or "").casefold(), set()))

        byhash = Counter(r["hash"] for r in self.files.values())
        byname = Counter(r["name"].casefold() for r in self.files.values())
        earliest_codex = min((d for d in self.dates if d and d <= today), default="")
        observed = coverage(self, today, unresolved, STALE_DAYS)
        has_codex_snapshot = bool(self.desktop[1])
        snapshots = getattr(self, "agy_snapshots", {})
        has_agy_snapshot = bool(self.agy_desktop[1] or snapshots)
        agy_keys = {source: {self.path_key(p) for p in paths} - {None}
                    for source, (_, paths) in snapshots.items()}
        agy_visible_keys = {self.path_key(p) for p in self.agy_desktop[1]} - {None}
        for keys in agy_keys.values():
            agy_visible_keys.update(keys)
        origins = agy_origins(self)
        for k, r in self.files.items():
            events = hits.get(k, ())
            clients = sorted(self.sources[k])
            apply_profile_rules(r, clients)
            source = clients[0] if len(clients) == 1 else None
            source_coverage = observed.get(source, {})
            row_earliest = (source_coverage.get("first") if source_coverage.get("state") == "observed_90d"
                            and source == "Codex" and stamp(self.desktop[0]) == today
                            and not self.codex_vis["warning"] and not self.codex_vis["omitted_count"]
                            and r.get("configured_enabled") is not False
                            and all(ev[2] for ev in events) else None)
            relevant = applicable_clients(self, r, clients)
            surface = exclusive_surface(origins, k)
            covered_clients = relevant
            if surface and not getattr(self, "agy_surface_sessions", {}).get(surface):
                covered_clients = relevant - {"Antigravity"}
            covered = has_history(self, r, covered_clients, observed)
            usage = ("confirmed" if events else "lead" if leads[k] else
                     "no_trace" if covered else "unknown")
            recent_events = [ev for ev in events if recent <= ev[2] <= today]
            r.update(
                history_status=usage,
                observed_90d=bool(row_earliest),
                applicable_clients=sorted(relevant),
                old_enough=bool(r.get("mtime") and r["mtime"] <= stale_cutoff),
                agy_sources=[name for name, keys in agy_keys.items() if k in keys],
                clients=clients,
                agy_visible=(k in agy_visible_keys),
                est_tokens=row_est_tokens(r),
                sessions=len({(v[0], v[1]) for v in events}),
                reads=len(events),
                last=max((v[2] for v in events), default=""),
                recent=len({(v[0], v[1]) for v in recent_events}),
                recent_reads=len(recent_events),
                recent_reads_by_client=dict(Counter(ev[0] for ev in recent_events)),
                signals=leads[k],
                evidence=dict(Counter(v[0] + " · " + v[4] for v in events)),
                copies=byhash[r["hash"]],
                namesakes=len(namesakes(r)),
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
            elif r["group"] == "项目":
                r.update(
                    action="随项目管理",
                    note="随当前代码库提供的项目级 Skill，请按团队规范管理。",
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
            elif usage == "unknown":
                r.update(action="历史未知", note="缺少适用的日志或解析覆盖不足。")
            elif r["signals"]:
                r.update(
                    action="有待核实", note="仅找到未确认的路径读取或其他版本的线索。"
                )
            else:
                r.update(
                    action="暂无记录",
                    note="所扫描的历史没有匹配记录，可能受日志保留、版本或工具格式影响。",
                )
            vis_label, vis_note = row_visibility(
                r, self.codex_vis, has_codex_snapshot,
                surface in snapshots if surface else has_agy_snapshot,
            )
            r.update(
                management=r["group"],
                visibility=vis_label,
                visibility_note=vis_note,
            )
            sug_label, sug_note = suggest_row(r, row_earliest, today)
            r.update(
                suggestion=sug_label,
                suggestion_note=sug_note,
                funnel=dict(
                    installed=True,
                    visible=vis_label,
                    read=(
                        "有记录"
                        if r["reads"]
                        else ("仅有线索" if r["signals"] else "历史未知" if usage == "unknown" else "暂无记录")
                    ),
                    followed=None,
                    worth=None,
                ),
            )
        rows = sorted(
            ({k: v for k, v in row.items() if k != "_receipt_prefix"} for row in self.files.values()),
            key=lambda r: (-r["sessions"], -r["reads"], r["name"])
        )
        for r in rows:
            peers = [self.files[k] for k in sorted(namesakes(r))]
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
        label_plugins(rows)
        plugin_summary = summarize_plugins(rows)
        for r in rows:
            guide = disable_guide(r, plugin_summary)
            if guide:
                r["disable_guide"] = guide
            r["bench_match"] = skill_match.match_skill(r)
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
                sources={name: dict(catalog_rows=len(paths), file_date=ts[:10],
                                    matched_entries=len(agy_keys[name]),
                                    **getattr(self, "agy_snapshot_metrics", {}).get(name, {}))
                         for name, (ts, paths) in snapshots.items()},
                catalog_rows=len(agy_visible_keys),
                date=self.agy_desktop[0][:10] if self.agy_desktop[0] else "",
            ),
        )
        budget_info = build_budget(rows, plugin_summary, visibility_info)
        per_agent, session_count = client_metrics(
            self, hits, recent, today, visibility_info, origins
        )
        visibility_info["codex"]["estimated_full_tokens"] = budget_info["estimated_full_tokens"]
        overlap_groups = find_overlap_groups(rows, limit=None)
        cleanup_plan = build_cleanup_plan(rows, plugin_summary)
        total = dict(
            entries=len(rows),
            resolved_files=len(rows) + sum(bool(x.get("builtin_mirror")) for x in rows),
            unique_names=len(byname),
            unique_declared_names=len({(r.get("declared_name") or r["name"]).casefold() for r in rows}),
            desktop=sum(x["desktop"] for x in rows),
            used=sum(bool(x["reads"]) for x in rows),
            recent=sum(bool(x["recent"]) for x in rows),
            recent_reads=sum(x["recent_reads"] for x in rows),
            recent_sessions=session_count,
            leads=sum(bool(x["signals"]) and not x["reads"] for x in rows),
            no_trace=sum(x["history_status"] == "no_trace" for x in rows),
            usage_unknown=sum(x["history_status"] == "unknown" for x in rows),
            listed=sum(x["desktop"] or x["agy_visible"] for x in rows),
            duplicate_groups=sum(n > 1 for n in byhash.values()),
            plugins=len(plugin_summary),
            grouped=dict(Counter(x["group"] for x in rows)),
            visible=sum(x["visibility"] == "可见" and x["visibility_by_client"].get("Codex") != "去简介可见" for x in rows),
            no_desc=sum(x["visibility_by_client"].get("Codex") == "去简介可见" for x in rows),
            truncated=sum(x["visibility"] == "被截断" for x in rows),
            not_in_snapshot=sum(x["visibility"] == "未在最近清单" for x in rows),
            visibility_unknown=sum(x["visibility"] == "未知" for x in rows),
            disable_candidates=sum(x["suggestion"] == "可停用观察" for x in rows),
            fix_visibility=sum(x["suggestion"] == "需先修可见性" for x in rows),
            issues=sum(bool(x.get("issues")) for x in rows),
            file_issues=sum(bool(_file_issues(x)) for x in rows),
            long_desc=sum(any(_is_long_desc_issue(i) for i in (x.get("issues") or ())) for x in rows),
            overlap_groups=len(overlap_groups),
        )
        headline = build_headline(rows, total, visibility_info, plugin_summary)
        audit = dict(
            schema=2,
            scope=dict(workspace=str(self.workspace) if self.workspace else None,
                       parser_version=CACHE_VERSION,
                       compressed_history=not self.stats["Codex"].get("compressed_unavailable"),
                       calendar=local_calendar(),
                       project_roots=[str(root) for root in self.project_roots],
                       roots=[str(p) for p in (self.home, self.cod, self.gem, self.claude_dir, self.xdg)]),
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
                codex_compression={k: v for k, v in self.stats["Codex"].items()
                                   if k.startswith("compressed_")},
                unresolved_events=sum(unresolved.values()),
                unsupported=sum(v.get("unsupported", 0) for v in self.stats.values()),
                logs=sum(s["scanned"] for s in self.stats.values()),
                excluded=sum(s["excluded"] for s in self.stats.values()),
                codex_sessions=len(self.sources_by_thread),
                earliest_codex=earliest_codex,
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


def scan(dest=None, briefs=None, workspace=None, use_cache=None):
    return scan_report(dest, briefs, workspace, use_cache=use_cache)[0]


def scan_report(dest=None, briefs=None, workspace=None, use_cache=None):
    dest = dest or BASE / "health" / (
        dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:5]
    )
    dest.mkdir(parents=True, exist_ok=False)
    try:
        audit = Audit(workspace=workspace, use_cache=use_cache).run()
        if briefs:
            keep = {
                r["hash"]: briefs[r["hash"]] for r in audit["rows"] if r["hash"] in briefs
            }
            write_json(dest / "briefs.json", keep)
        dashboard.build(dest, audit)
        # audit.json is the completion marker used by diff, export and resume.
        write_records(dest / "audit.json", audit)
    except BaseException:
        # The directory was reserved above. Never remove unrecognized files.
        for name in ("index.html", "briefs.json", "briefs-needed.json"):
            with suppress(OSError):
                (dest / name).unlink()
        with suppress(OSError):
            dest.rmdir()
        raise
    s = audit["summary"]
    print(
        f"Local skills: {s['entries']} entries, {s['unique_names']} names. Codex snapshot matched {s['desktop']}."
    )
    print(
        f"Recorded activity: {s['used']} (30 days: {s['recent']}). Leads only: {s['leads']}. No evidence: {s['no_trace']}."
    )
    print(f"History unknown: {s['usage_unknown']}. Unresolved events: {audit['history']['unresolved_events']}.")
    print("Offline report:", dest / "index.html", flush=True)
    return dest, audit
