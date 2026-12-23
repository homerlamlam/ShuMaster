"""Offline inventory and session-level evidence. No client launch, network or generated commands."""

import copy
import datetime as dt
import json
import os
import re
import shlex
import uuid
from collections import Counter, defaultdict
from pathlib import Path

import dashboard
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
)
from local_profile import profile

BASE = Path(__file__).resolve().parents[1]
STALE_DAYS = 90
CJK_RE = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
USER_HOME_RE = re.compile(
    r"(?i)(?:[A-Za-z]:[/\\]Users[/\\][^/\\:\"'`|\s<>]+|/Users/[^/:\"'`|\s<>]+|/home/[^/:\"'`|\s<>]+)"
)
OVERLAP_STOPWORDS = frozenset({
    "the", "and", "for", "with", "use", "when", "user", "skill", "skills",
    "task", "tasks", "help", "from", "that", "this", "into", "your", "using",
    "based", "tool", "tools", "file", "files", "work", "make", "create",
    "build", "run", "check", "can", "will", "should", "must", "any", "all",
    "more", "only", "also", "need", "needs", "want", "wants", "how", "what",
    "about",
})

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
    "stamp",
    "suggest_row",
]


def row_est_tokens(row):
    text = f"{row['name']} {row.get('description', '')}"
    cjk = len(CJK_RE.findall(text))
    non_cjk = len(text) - cjk
    return max(1, int(round(cjk * 1.5 + non_cjk / 4.0)) + 6)


def estimate_catalog_tokens(rows):
    return sum(
        row_est_tokens(r)
        for r in rows
        if "Codex" in r["clients"] or "共享" in r["clients"]
    )


def row_visibility(row, vis, has_codex_snapshot, has_agy_snapshot=False):
    in_codex_scope = "Codex" in row["clients"] or "共享" in row["clients"]
    if row["desktop"]:
        if vis["omit_descriptions"] is True or (
            vis["omit_descriptions"] is None and vis["descriptions_present"] is False
        ):
            return (
                "去简介可见",
                "在最近 Codex 会话清单中，但目录超出上下文预算，简介已被移除，模型仅能看到名称与路径。",
            )
        return ("可见", "已出现在最近一次 Codex 主会话的可见清单中。")
    if in_codex_scope and has_codex_snapshot:
        name_key = row["name"].casefold()
        plugin_key = f"{row['plugin']}:{row['name']}".casefold() if row["plugin"] else ""
        hidden_match = name_key in vis["hidden_names"] or (
            plugin_key and plugin_key in vis["hidden_names"]
        )
        if hidden_match or (
            vis["omitted_count"] is not None and vis["omitted_count"] > 0
        ):
            return (
                "被截断",
                "属于 Codex 范围但未出现在最近可见清单中，且检测到目录超出上下文预算并省略了部分条目。",
            )
        return (
            "未在最近清单",
            "未出现在最近一次 Codex 主会话清单中（可能已停用、仅显式调用或扫描前新安装）。",
        )
    if ("Antigravity" in row["clients"] or "共享" in row["clients"]) and has_agy_snapshot:
        if row.get("agy_visible"):
            return ("可见", "已出现在最近一次 Antigravity 会话的可见清单中。")
        return ("未在最近清单", "未出现在最近一次 Antigravity 会话清单中。")
    return ("未知", "当前未获得该客户端的会话可见清单，不能推定模型可见。")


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
    if row["visibility"] in ("被截断", "去简介可见") and not row["reads"]:
        return (
            "需先修可见性",
            "目录超出上下文预算导致简介被移除或条目被截断，并非确认无用；建议先精简其他条目恢复可见性。",
        )
    if row["recent"] > 0:
        return ("建议保留", "近 30 天有可核对的读取或激活记录（历史使用不等于质量增益）。")
    if row["reads"] > 0 and row["last"] and row["last"] >= stale_cutoff:
        return ("建议保留", "近 90 天内有读取记录。")
    if row["signals"] > 0:
        return ("需核实", "仅有未确认的读取线索或旧版路径线索，暂不建议停用。")
    mtime = row.get("mtime") or ""
    if row["reads"] == 0 and mtime and mtime > stale_cutoff:
        return (
            "继续观察",
            "安装或更新不足 90 天，尚无足够停用依据，暂不建议停用。",
        )
    if row["visibility"] == "可见" and (
        (earliest_codex and earliest_codex <= stale_cutoff)
        or (row["reads"] > 0 and row["last"] and row["last"] < stale_cutoff)
    ):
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
    return [iss for iss in (row.get("issues") or ()) if not _is_long_desc_issue(iss)]


def build_headline(rows, summary, visibility_info, plugin_summary):
    items = []
    codex_vis = visibility_info["codex"]
    if (
        summary["truncated"] > 0
        or codex_vis["omit_descriptions"] is True
        or summary["no_desc"] > 0
    ):
        affected = [r["name"] for r in rows if r["visibility"] in ("被截断", "去简介可见")]
        omitted = codex_vis["omitted_count"]
        parts = []
        if omitted:
            parts.append(f"省略 {omitted} 条")
        elif summary["truncated"]:
            parts.append(f"疑似截断 {summary['truncated']} 条")
        if summary["no_desc"]:
            parts.append(f"{summary['no_desc']} 条简介被移除")
        elif codex_vis["omit_descriptions"] is True:
            parts.append("全部简介被移除")
        detail = "、".join(parts) or "目录超出上下文预算"
        count = max(summary["truncated"] + summary["no_desc"], omitted or 0)
        items.append(
            dict(
                kind="visibility",
                count=count,
                title=f"Codex 目录超出上下文预算：{detail}",
                samples=affected[:5],
            )
        )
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


def build_budget(rows, plugin_summary, visibility_info):
    codex_rows = [r for r in rows if "Codex" in r["clients"] or "共享" in r["clients"]]
    estimated_full_tokens = sum(r["est_tokens"] for r in codex_rows)
    all_estimated_tokens = sum(r["est_tokens"] for r in rows)
    by_client_tokens = defaultdict(int)
    for r in rows:
        for client in r.get("clients") or ():
            by_client_tokens[client] += r["est_tokens"]
    codex_vis = visibility_info["codex"]
    budget_tokens = codex_vis["budget_tokens"]
    top_skills = [
        dict(
            name=r["name"],
            group=r["group"],
            plugin=r["plugin"],
            est_tokens=r["est_tokens"],
            reads=r["reads"],
            recent=r["recent"],
        )
        for r in sorted(codex_rows, key=lambda x: (-x["est_tokens"], x["name"]))[:10]
    ]
    denom = max(1, estimated_full_tokens)
    top_plugins = [
        dict(
            plugin=pname,
            count=ps["count"],
            used=ps["used"],
            recent=ps["recent"],
            last=ps["last"],
            est_tokens=ps["est_tokens"],
            share_pct=round(100 * ps["est_tokens"] / denom, 1),
        )
        for pname, ps in sorted(
            plugin_summary.items(), key=lambda kv: (-kv[1]["est_tokens"], kv[0])
        )[:10]
    ]
    triggered = (
        (budget_tokens is not None and estimated_full_tokens > budget_tokens)
        or codex_vis["omit_descriptions"] is True
        or (codex_vis["omitted_count"] or 0) > 0
    )
    recovery_plan = None
    if triggered:
        candidates = []
        saved = 0
        unused_plugins = sorted(
            ((p, ps) for p, ps in plugin_summary.items() if ps["used"] == 0),
            key=lambda kv: (-kv[1]["est_tokens"], kv[0]),
        )
        for pname, ps in unused_plugins:
            candidates.append(
                dict(plugin=pname, count=ps["count"], est_tokens=ps["est_tokens"])
            )
            saved += ps["est_tokens"]
            if budget_tokens is not None and estimated_full_tokens - saved <= budget_tokens:
                break
            if budget_tokens is None and len(candidates) >= 5:
                break
        recovery_plan = dict(
            target_tokens=budget_tokens,
            current_estimated_tokens=estimated_full_tokens,
            excess_tokens=(
                max(0, estimated_full_tokens - budget_tokens)
                if budget_tokens is not None
                else None
            ),
            candidate_plugins=candidates,
            recoverable_tokens=saved,
            reaches_budget=(
                budget_tokens is not None
                and estimated_full_tokens - saved <= budget_tokens
            ),
        )
    return dict(
        estimated_full_tokens=estimated_full_tokens,
        all_estimated_tokens=all_estimated_tokens,
        by_client_tokens=dict(sorted(by_client_tokens.items())),
        budget_tokens=budget_tokens,
        top_skills=top_skills,
        top_plugins=top_plugins,
        recovery_plan=recovery_plan,
    )


def _overlap_tokens(row):
    text = f"{row['name']} {row.get('description', '')}"
    tokens = {
        w
        for w in re.findall(r"[a-z0-9]{3,}", text.casefold())
        if w not in OVERLAP_STOPWORDS
    }
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        for i in range(len(run) - 1):
            tokens.add(run[i : i + 2])
    return tokens


def find_overlap_groups(rows, threshold=0.45):
    toks = [_overlap_tokens(r) for r in rows]
    n = len(rows)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    edge_sim = {}
    edge_shared = {}
    for i in range(n):
        ti = toks[i]
        if len(ti) < 3:
            continue
        for j in range(i + 1, n):
            tj = toks[j]
            if len(tj) < 3 or rows[i]["hash"] == rows[j]["hash"]:
                continue
            inter = ti & tj
            if len(inter) < 2:
                continue
            sim = len(inter) / len(ti | tj)
            if sim >= threshold:
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[rj] = ri
                key = (min(i, j), max(i, j))
                edge_sim[key] = sim
                edge_shared[key] = inter

    comps = defaultdict(list)
    for i in range(n):
        comps[find(i)].append(i)

    groups = []
    for idxs in comps.values():
        if len(idxs) < 2:
            continue
        idx_set = set(idxs)
        max_sim = 0.0
        shared = set()
        for (i, j), sim in edge_sim.items():
            if i in idx_set and j in idx_set:
                if sim > max_sim:
                    max_sim = sim
                shared |= edge_shared[(i, j)]
        members = [rows[i] for i in idxs]
        used_count = sum(bool(m["reads"]) for m in members)
        groups.append(
            dict(
                members=[
                    dict(
                        name=m["name"],
                        group=m["group"],
                        plugin=m["plugin"],
                        reads=m["reads"],
                        recent=m["recent"],
                        est_tokens=m["est_tokens"],
                    )
                    for m in members
                ],
                max_similarity=round(max_sim, 2),
                used_count=used_count,
                unused_count=len(members) - used_count,
                shared_terms=sorted(shared)[:5],
            )
        )
    groups.sort(key=lambda g: (-len(g["members"]), -g["max_similarity"]))
    return groups[:15]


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
        and plugin_summary.get(row["plugin"], {}).get("used", 0) == 0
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
        if ps.get("used", 0) == 0
    ]
    return dict(
        read_only=True,
        personal_moves=personal_moves,
        unused_plugins=unused_plugins,
    )


def _redact_text(value, home_variants):
    if not isinstance(value, str) or not value:
        return value
    out = value
    for prefix in home_variants:
        if prefix:
            out = re.sub(re.escape(prefix), "<USER_HOME>", out, flags=re.IGNORECASE)
    return USER_HOME_RE.sub("<USER_HOME>", out)


def sanitize_audit(audit, home=None):
    """Return a deep-copied audit dict with user home directory paths redacted."""
    target_home = Path(home) if home is not None else Path.home()
    variants = sorted(
        {
            str(target_home),
            target_home.as_posix(),
            str(target_home).replace("/", "\\"),
        },
        key=len,
        reverse=True,
    )
    cleaned = copy.deepcopy(audit)
    cleaned["sanitized"] = True
    for r in cleaned.get("rows", []):
        if "path" in r:
            r["path"] = _redact_text(r["path"], variants)
        if r.get("disable_guide"):
            for k in ("disable_path", "disable_hint", "restore_hint"):
                if k in r["disable_guide"]:
                    r["disable_guide"][k] = _redact_text(r["disable_guide"][k], variants)
        for peer in r.get("shadow_peers") or ():
            if "path" in peer:
                peer["path"] = _redact_text(peer["path"], variants)
    cp = cleaned.get("cleanup_plan") or {}
    for mv in cp.get("personal_moves") or ():
        for k in ("source", "destination", "disable_cmd_ps", "disable_cmd_sh", "restore_cmd_ps", "restore_cmd_sh"):
            if k in mv:
                mv[k] = _redact_text(mv[k], variants)
    codex_vis = (cleaned.get("visibility") or {}).get("codex") or {}
    if codex_vis.get("warning"):
        codex_vis["warning"] = _redact_text(codex_vis["warning"], variants)
    return cleaned


def export_sanitized(scan_dir, home=None):
    """Write audit-safe.json and index-safe.html into an existing scan folder."""
    folder = Path(scan_dir)
    raw = json.loads((folder / "audit.json").read_bytes())
    safe = sanitize_audit(raw, home=home)
    safe_audit = folder / "audit-safe.json"
    safe_audit.write_text(json.dumps(safe, ensure_ascii=False, indent=2), "utf8")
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
    old_map = {_row_diff_key(r): r for r in old_audit.get("rows", [])}
    new_map = {_row_diff_key(r): r for r in new_audit.get("rows", [])}
    added = [_row_brief(new_map[k]) for k in sorted(new_map.keys() - old_map.keys(), key=str)]
    removed = [_row_brief(old_map[k]) for k in sorted(old_map.keys() - new_map.keys(), key=str)]
    newly_used = []
    became_disable = []
    for k in sorted(old_map.keys() & new_map.keys(), key=str):
        o_row, n_row = old_map[k], new_map[k]
        if o_row.get("reads", 0) == 0 and n_row.get("reads", 0) > 0:
            newly_used.append(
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
        available=True,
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

    old_audit = json.loads((old_dir / "audit.json").read_bytes())
    new_audit = json.loads((new_dir / "audit.json").read_bytes())
    result = diff_audits(old_audit, new_audit)
    result.update(old_id=old_dir.name, new_id=new_dir.name)
    return result


class Audit(ClientScannerMixin):
    def __init__(self, home=None, workspace=None):
        self.home = Path(home or Path.home())
        self.workspace = Path(workspace).resolve() if workspace else None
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
        self.gem = self.home / ".gemini"
        self.agy = self.gem / "antigravity-cli"
        self.files = {}
        self.alias = {}
        self.desktop = (0, [])
        self.agy_desktop = ("", [])
        self.codex_vis = dict(
            timestamp="",
            omit_descriptions=None,
            budget_tokens=None,
            used_tokens=None,
            used_chars=None,
            omitted_count=None,
            warning="",
            descriptions_present=None,
            hidden_names=set(),
        )
        self.events = []
        self.calls = set()
        self.dates = []
        self.client_dates = defaultdict(list)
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
        earliest_codex = min(self.dates, default="")
        all_client_dates = [d for ds in self.client_dates.values() for d in ds]
        has_codex_snapshot = bool(self.desktop[1])
        has_agy_snapshot = bool(self.agy_desktop[1])
        agy_visible_keys = set()
        for p in self.agy_desktop[1]:
            nk = norm(p)
            if nk in self.alias:
                agy_visible_keys.add(self.alias[nk])
        for k, r in self.files.items():
            events = hits[k]
            clients = sorted(self.sources[k])
            if "共享" in clients:
                row_earliest = min(all_client_dates, default=earliest_codex)
            else:
                cd = [d for c in clients for d in self.client_dates.get(c, ())]
                row_earliest = min(cd, default=earliest_codex)
            r.update(
                clients=clients,
                agy_visible=(k in agy_visible_keys),
                est_tokens=row_est_tokens(r),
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
                r, self.codex_vis, has_codex_snapshot, has_agy_snapshot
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
                        else ("仅有线索" if r["signals"] else "暂无记录")
                    ),
                    followed=None,
                    worth=None,
                ),
            )
        rows = sorted(
            self.files.values(), key=lambda r: (-r["sessions"], -r["reads"], r["name"])
        )
        by_name_rows = defaultdict(list)
        for r in rows:
            by_name_rows[r["name"].casefold()].append(r)
        for r in rows:
            peers = by_name_rows[r["name"].casefold()]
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
        plugin_summary = {}
        for r in rows:
            pname = r.get("plugin")
            if not pname:
                continue
            ps = plugin_summary.setdefault(
                pname,
                dict(
                    count=0, used=0, recent=0, leads=0, no_trace=0, est_tokens=0, last=""
                ),
            )
            ps["count"] += 1
            ps["est_tokens"] += r["est_tokens"]
            if r["last"] and r["last"] > ps["last"]:
                ps["last"] = r["last"]
            if r["reads"]:
                ps["used"] += 1
                if r["recent"]:
                    ps["recent"] += 1
            elif r["signals"]:
                ps["leads"] += 1
            else:
                ps["no_trace"] += 1
        for r in rows:
            guide = disable_guide(r, plugin_summary)
            if guide:
                r["disable_guide"] = guide
        visibility_info = dict(
            codex=dict(
                has_snapshot=has_codex_snapshot,
                catalog_rows=len(self.desktop[1]),
                omit_descriptions=self.codex_vis["omit_descriptions"],
                budget_tokens=self.codex_vis["budget_tokens"],
                used_tokens=self.codex_vis["used_tokens"],
                used_chars=self.codex_vis["used_chars"],
                estimated_full_tokens=estimate_catalog_tokens(rows),
                omitted_count=self.codex_vis["omitted_count"],
                warning=self.codex_vis["warning"],
                descriptions_present=self.codex_vis["descriptions_present"],
            ),
            antigravity=dict(
                has_snapshot=has_agy_snapshot,
                catalog_rows=len(self.agy_desktop[1]),
                date=self.agy_desktop[0][:10] if self.agy_desktop[0] else "",
            ),
        )
        budget_info = build_budget(rows, plugin_summary, visibility_info)
        overlap_groups = find_overlap_groups(rows)
        cleanup_plan = build_cleanup_plan(rows, plugin_summary)
        total = dict(
            entries=len(rows),
            unique_names=len(byname),
            desktop=sum(x["desktop"] for x in rows),
            used=sum(bool(x["reads"]) for x in rows),
            recent=sum(bool(x["recent"]) for x in rows),
            leads=sum(bool(x["signals"]) and not x["reads"] for x in rows),
            no_trace=sum(not x["signals"] and not x["reads"] for x in rows),
            duplicate_groups=sum(n > 1 for n in byhash.values()),
            plugins=len(plugin_summary),
            grouped=dict(Counter(x["group"] for x in rows)),
            visible=sum(x["visibility"] == "可见" for x in rows),
            no_desc=sum(x["visibility"] == "去简介可见" for x in rows),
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
        return dict(
            date=today,
            rows=rows,
            summary=total,
            visibility=visibility_info,
            plugins=plugin_summary,
            budget=budget_info,
            overlap_groups=overlap_groups,
            cleanup_plan=cleanup_plan,
            headline=headline,
            clients=self.stats,
            history=dict(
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

    def run(self):
        self.codex()
        self.discover(workspace=self.workspace)
        self.other()
        return self.summarize()


def scan(dest=None, briefs=None, workspace=None):
    dest = dest or BASE / "health" / (
        dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:5]
    )
    dest.mkdir(parents=True, exist_ok=False)
    audit = Audit(workspace=workspace).run()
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
