"""Per-entry labels, evidence counts and inventory aggregates. No discovery or I/O."""

import datetime as dt
from collections import Counter

if __package__:
    from .audit_metrics import supported_sources
    from .health_common import norm
    from .local_profile import est_text_tokens, has_file_issue, has_long_description
else:
    from audit_metrics import supported_sources
    from health_common import norm
    from local_profile import est_text_tokens, has_file_issue, has_long_description

STALE_DAYS = 90


def row_est_tokens(row):
    name = row.get("declared_name") or row["name"]
    prefix = (row.get("plugin_id") or row.get("plugin") or "") + " " + name
    size = row.get("description_tokens")
    if size is None:
        size = est_text_tokens(row.get("description", ""))
    return est_text_tokens(prefix) + size + 6


def _codex_candidate(row):
    return (
        "Codex" in supported_sources(row["clients"])
        and row.get("configured_enabled") is not False
    )


def estimate_catalog_tokens(rows):
    return sum(row_est_tokens(r) for r in rows if _codex_candidate(r))


def row_visibility(row, vis, has_codex_snapshot, has_agy_snapshot=False):
    """Retain independent observations. The legacy label favors positive evidence."""
    clients = supported_sources(row["clients"])
    states = {c: "未知" for c in sorted(clients - {"共享"})}
    if row["desktop"]:
        described = vis.get("description_by_path", {}).get(norm(row["path"]))
        if described is None:
            described = not (
                vis["omit_descriptions"] is True or vis["descriptions_present"] is False
            )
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


def stale_date(today):
    return (dt.date.fromisoformat(today) - dt.timedelta(days=STALE_DAYS)).isoformat()


def suggest_row(row, earliest_codex, today, *, referenced=False, cutoff=None):
    stale_cutoff = cutoff if cutoff is not None else stale_date(today)
    if row["copies"] > 1 or row["namesakes"] > 1:
        return ("需核实", "检测到同名或内容相同的 SKILL.md，请先核对来源路径后再决定。")
    if row["group"] == "插件":
        return (
            "按插件管理",
            "随插件整体提供，不建议单删其中文件；如不需要可停用整个插件。",
        )
    if row["group"] == "项目":
        return (
            "随项目管理",
            "随当前代码库提供的项目级 Skill，请按团队规范评估，勿随意单删。",
        )
    if row["group"] == "系统":
        return ("系统内置", "客户端内置条目，由客户端管理。")
    if row["recent"] > 0:
        return (
            "建议保留",
            "近 30 天有可核对的读取或激活记录（历史使用不等于质量增益）。",
        )
    if row["reads"] > 0 and row["last"] and row["last"] >= stale_cutoff:
        return ("建议保留", "近 90 天内有读取记录。")
    if row["signals"] > 0:
        return ("需核实", "仅有未确认的读取线索或旧版路径线索，暂不建议停用。")
    if referenced:
        return ("需核实", "同目录的其他 Skill 引用了此入口，请先核对依赖关系。")
    mtime = row.get("mtime") or ""
    if mtime and mtime > stale_cutoff:
        return (
            "继续观察",
            "文件修改距今不足 90 天，尚无足够停用依据，暂不建议停用。",
        )
    if (
        row["visibility"] == "可见"
        and earliest_codex
        and earliest_codex <= stale_cutoff
        and row.get("configured_enabled") is not False
        and not has_file_issue(row)
        and mtime
        and not row.get("single_file")
        and not row.get("managed")
        and (not row["reads"] or (row["last"] and row["last"] < stale_cutoff))
    ):
        return (
            "可停用观察",
            "模型可见，但已超过 90 天未出现读取或触发记录；"
            "可先移出或停用两周观察，若无影响再决定是否删除（可随时恢复）。",
        )
    return (
        "继续观察",
        "暂无足够停用依据（历史跨度不足 90 天或尚未确认模型可见），暂不建议据此停用。",
    )


def usage_counts(events, signals, covered, recent, today):
    status = (
        "confirmed"
        if events
        else "lead"
        if signals
        else "no_trace"
        if covered
        else "unknown"
    )
    current = [event for event in events if recent <= event[2] <= today]
    return dict(
        history_status=status,
        sessions=len({(event[0], event[1]) for event in events}),
        reads=len(events),
        last=max((event[2] for event in events), default=""),
        recent=len({(event[0], event[1]) for event in current}),
        recent_reads=len(current),
        recent_reads_by_client=dict(Counter(event[0] for event in current)),
        signals=signals,
        evidence=dict(Counter(event[0] + " · " + event[4] for event in events)),
    )


def _action(row):
    if row["copies"] > 1:
        return "核对副本", "检测到相同的 SKILL.md。关联脚本可能不同，请先核对来源。"
    if row["group"] == "插件":
        return "随插件管理", "按插件整体管理，单独删除文件可能影响插件。"
    if row["group"] == "项目":
        return "随项目管理", "随当前代码库提供的项目级 Skill，请按团队规范管理。"
    if row["group"] == "系统":
        return "系统内置", "由客户端管理，目录中存在不代表当前会话启用。"
    if row["reads"]:
        return "有使用记录", "有可核对的读取或激活记录。历史使用无法证明质量增益。"
    if row["history_status"] == "unknown":
        return "历史未知", "缺少适用的日志或解析覆盖不足。"
    if row["signals"]:
        return "有待核实", "仅找到未确认的路径读取或其他版本的线索。"
    return "暂无记录", "所扫描的历史没有匹配记录，可能受日志保留、版本或工具格式影响。"


_READ_LABELS = {
    "confirmed": "有记录",
    "lead": "仅有线索",
    "unknown": "历史未知",
    "no_trace": "暂无记录",
}


def label_row(row, earliest, today, *, referenced, cutoff=None):
    row["action"], row["note"] = _action(row)
    row["management"] = row["group"]
    row["suggestion"], row["suggestion_note"] = suggest_row(
        row, earliest, today, referenced=referenced, cutoff=cutoff
    )
    row["funnel"] = dict(
        installed=True,
        visible=row["visibility"],
        read=_READ_LABELS[row["history_status"]],
        followed=None,
        worth=None,
    )


def summarize_plugins(rows):
    plugin_summary = {}
    for r in rows:
        pname = r.get("plugin")
        if not pname:
            continue
        ps = plugin_summary.setdefault(
            pname,
            dict(
                count=0,
                used=0,
                recent=0,
                leads=0,
                no_trace=0,
                unknown=0,
                est_tokens=0,
                last="",
                reviewable=True,
            ),
        )
        ps["count"] += 1
        ps["reviewable"] &= (
            r["observed_90d"]
            and r["old_enough"]
            and r["history_status"] == "no_trace"
            and r["visibility"] == "可见"
            and r["namesakes"] == 1
            and r["copies"] == 1
            and not has_file_issue(r)
        )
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
    codex_rows = []
    estimate = all_tokens = 0
    by_client = Counter()
    for r in rows:
        tokens = r["est_tokens"]
        all_tokens += tokens
        if _codex_candidate(r):
            codex_rows.append(r)
            estimate += tokens
        for client in r.get("applicable_clients", r["clients"]):
            if (client == "Codex" or client in ("Claude Desktop", "VS Code")) and r.get(
                "configured_enabled"
            ) is False:
                continue
            by_client[client] += tokens
    # The catalog is a subset on mixed-client installations.
    if len(codex_rows) != len(rows):
        plugin_summary = summarize_plugins(codex_rows)
    top = sorted(plugin_summary, key=lambda p: (-plugin_summary[p]["est_tokens"], p))
    vis = visibility_info["codex"]
    return dict(
        estimated_full_tokens=estimate,
        all_estimated_tokens=all_tokens,
        by_client_tokens=dict(sorted(by_client.items())),
        budget_tokens=vis["budget_tokens"],
        budget_chars=vis.get("budget_chars"),
        host_tokens=vis["used_tokens"],
        host_chars=vis["used_chars"],
        overflow_confirmed=bool(vis["warning"] or vis["omitted_count"]),
        estimate_basis="按候选项名称和完整简介模拟，仅供比较文本体量",
        top_skills=[
            {
                k: r[k]
                for k in ("name", "group", "plugin", "est_tokens", "reads", "recent")
            }
            for r in sorted(codex_rows, key=lambda x: (-x["est_tokens"], x["name"]))[
                :10
            ]
        ],
        top_plugins=[
            dict(
                plugin=p,
                **{
                    k: plugin_summary[p][k]
                    for k in ("count", "used", "recent", "last", "est_tokens")
                },
                share_pct=round(100 * plugin_summary[p]["est_tokens"] / estimate, 1),
            )
            for p in top[:10]
        ],
        # The host snapshot and shared allowance have different scopes.
        recovery_plan=None,
    )


def inventory_totals(rows, plugins, overlap_groups, session_count, *, hash_counts=None):
    """Count each entry once. Keep discovery, visibility and usage independent."""
    names, declared = set(), set()
    hashes = Counter() if hash_counts is None else hash_counts
    grouped = Counter()
    no_trace = unknown = disabled = fix_visibility = 0
    truncated = missing = unseen = 0
    mirrors = desktop = listed = visible = no_desc = 0
    used = recent = recent_reads = leads = 0
    issues = file_issues = long_desc = 0
    for row in rows:
        names.add(row["name"].casefold())
        declared.add((row.get("declared_name") or row["name"]).casefold())
        if hash_counts is None:
            hashes[row["hash"]] += 1
        grouped[row["group"]] += 1
        history = row["history_status"]
        no_trace += history == "no_trace"
        unknown += history == "unknown"
        disabled += row["suggestion"] == "可停用观察"
        fix_visibility += row["suggestion"] == "需先修可见性"

        mirrors += bool(row.get("builtin_mirror"))
        desktop += row["desktop"]
        listed += row["desktop"] or row["agy_visible"]
        omitted = row["visibility_by_client"].get("Codex") == "去简介可见"
        no_desc += omitted
        visibility = row["visibility"]
        visible += visibility == "可见" and not omitted
        truncated += visibility == "被截断"
        missing += visibility == "未在最近清单"
        unseen += visibility == "未知"
        used += bool(row["reads"])
        recent += bool(row["recent"])
        recent_reads += row["recent_reads"]
        leads += bool(row["signals"]) and not row["reads"]

        broken, lengthy = has_file_issue(row), has_long_description(row)
        issues += broken or lengthy
        file_issues += broken
        long_desc += lengthy

    return dict(
        entries=len(rows),
        resolved_files=len(rows) + mirrors,
        unique_names=len(names),
        unique_declared_names=len(declared),
        desktop=desktop,
        used=used,
        recent=recent,
        recent_reads=recent_reads,
        recent_sessions=session_count,
        leads=leads,
        no_trace=no_trace,
        usage_unknown=unknown,
        listed=listed,
        duplicate_groups=sum(n > 1 for n in hashes.values()),
        plugins=len(plugins),
        grouped=dict(grouped),
        visible=visible,
        no_desc=no_desc,
        truncated=truncated,
        not_in_snapshot=missing,
        visibility_unknown=unseen,
        disable_candidates=disabled,
        fix_visibility=fix_visibility,
        issues=issues,
        file_issues=file_issues,
        long_desc=long_desc,
        overlap_groups=len(overlap_groups),
    )
