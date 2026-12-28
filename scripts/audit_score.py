"""Score an original schema 2 inventory without I/O or changing cleanup decisions."""

import unicodedata
from collections import Counter, defaultdict
from datetime import date, timedelta
from fractions import Fraction

_ERRORS = {
    "missing_frontmatter": "缺少文件头",
    "missing_name": "缺少名称",
    "missing_description": "缺少简介",
    "broken_reference": "引用的文件不存在",
}


def _count(n):
    return type(n) is int and n >= 0


def _day(value):
    if isinstance(value, str):
        try:
            return date.fromisoformat(value).isoformat() == value
        except ValueError:
            pass
    return False


def _exclusion(row):
    """Assign at most one reason so the scope reconciles with the inventory."""
    if row["group"] == "系统":
        return "系统内置"
    if row.get("configured_enabled") is False:
        return "明确禁用"
    if row.get("conditional"):
        return "有条件"
    return None


def _clients(row):
    return row.get("applicable_clients", row["clients"])


def _errors(row):
    return [_ERRORS[k] for k in dict.fromkeys(row["issue_codes"]) if k in _ERRORS]


def _label(row):
    if row["group"] == "插件" and row.get("plugin"):
        return f"{row['plugin']} / {row['name']}"
    return row["name"]


def _round_score(value):
    """Round one non-negative rational to a tenth, with ties rounded up."""
    tenths = Fraction(value) * 10
    return (
        (2 * tenths.numerator + tenths.denominator) // (2 * tenths.denominator)
    ) / 10


def _section(
    key,
    title,
    weight,
    hits,
    n,
    summary,
    rule,
    action,
    evidence,
    skip="",
    *,
    formula="",
    targets=None,
):
    points = None
    if n:
        points = _round_score(weight * Fraction(hits) / n)
        if not formula:
            formula = f"{weight} × {hits} ÷ {n} = {{points}} 分"
        formula = formula.replace("{points}", f"{points:g}")
    else:
        summary = skip
        formula = f"未评，本次满分不含这 {weight} 分。"
    return dict(
        id=key,
        title=title,
        max=weight,
        points=points,
        summary=summary,
        formula=formula,
        rule=rule,
        action=action,
        evidence=evidence,
        targets=(targets or [])[:3],
    )


def _sizes(row):
    if not all(_count(row.get(k)) for k in ("desc_chars", "lines", "body_tokens")):
        return None
    notes = []
    if row["desc_chars"] > 300 or "long_description" in row["issue_codes"]:
        notes.append(f"简介 {row['desc_chars']} 字符")
    if row["lines"] > 500:
        notes.append(f"文件 {row['lines']} 行")
    if row["body_tokens"] > 4500:
        notes.append(f"全文约 {row['body_tokens']} Token")
    return notes


def _reminder(key, title, status, summary, rule, action, evidence, targets=None):
    """Reminder data has no score budget, even when the evidence is complete."""
    return dict(
        id=key,
        title=title,
        status=status,
        points=None,
        summary=summary,
        rule=rule,
        action=action,
        evidence=evidence,
        targets=(targets or [])[:3],
    )


def _sources(rows):
    personal = []
    plugins = defaultdict(list)
    for i, row in enumerate(rows):
        if row["group"] == "插件":
            package = row.get("plugin") or row.get("plugin_id") or i
            plugins[package].append(row)
        else:
            personal.append(row)
    return personal, list(plugins.values())


def _files(personal, plugins):
    evidence = []
    targets = []

    def passed_count(members, own=False):
        passed = 0
        for row in members:
            notes = _errors(row)
            if not notes:
                passed += 1
                continue
            evidence.append(_label(row) + "　" + "、".join(notes))
            if own and not row.get("managed"):
                targets.append(dict(name=row["name"]))
        return passed

    # Preserve the 2:1 source split without rounding fractional point budgets.
    weight = 35
    if personal:
        passed = passed_count(personal, own=True)
        own_rate = Fraction(passed, len(personal))
        own_term = f"{passed} ÷ {len(personal)}"
    if plugins:
        rates = [Fraction(passed_count(pack), len(pack)) for pack in plugins]
        plugin_rate = sum(rates) / len(rates)
        plugin_term = f"插件包平均通过率（约 {float(plugin_rate):.2%}）"

    if personal and plugins:
        total_ratio = (2 * own_rate + plugin_rate) / 3
        formula = f"{weight} × (2 × {own_term} + {plugin_term}) ÷ 3"
        rule = "个人和项目合并计算通过率，各插件包的通过率取平均，两组按 2∶1 计分。"
    elif personal:
        total_ratio = own_rate
        formula = f"{weight} × {own_term}"
        rule = "仅有个人和项目，按文件通过率计分。"
    else:
        total_ratio = plugin_rate
        formula = f"{weight} × {plugin_term}"
        rule = "仅有插件，各插件包的通过率等权计分。"
    count = len(personal) + sum(map(len, plugins))
    summary = f"{count} 个候选 Skill " + (
        f"中有 {len(evidence)} 个文件异常。" if evidence else "的文件与引用全部通过。"
    )
    if personal and plugins:
        summary += f"个人和项目 {len(personal)} 份，插件 {len(plugins)} 包。"
    item = _section(
        "files",
        "文件与引用",
        weight,
        total_ratio,
        1,
        summary,
        rule + "检查客户端要求的文件头、名称、简介和引用。每个文件最多扣一次。",
        "核对缺失字段和引用，排除文档示例。插件问题交由维护者处理。"
        if evidence else "更新入口或移动文件后，再核对引用。",
        evidence,
        formula=formula + " = {points} 分",
        targets=targets,
    )
    item["problem_count"] = len(evidence)
    return item


def _length(personal, plugins):
    evidence = []
    targets = []
    missing = copies = failures = docs = own_docs = 0
    for members in [personal, *plugins]:
        # Only merge identical documents within one source or plugin package.
        groups = defaultdict(list)
        for index, row in enumerate(members):
            digest = row.get("hash")
            key = digest if isinstance(digest, str) and digest.strip() else index
            groups[key].append(row)
        docs += len(groups)
        copies += len(members) - len(groups)
        if members is personal:
            own_docs = len(groups)
        for versions in groups.values():
            for row in versions:
                notes = _sizes(row)
                if notes is not None:
                    break
            if notes is None:
                missing += 1
                notes = ["缺少篇幅数据"]
            elif notes:
                failures += 1
                if members is personal and not row.get("managed"):
                    targets.append(dict(name=row["name"]))
            else:
                continue
            evidence.append(_label(row) + "　" + "、".join(notes))

    summary = (f"合并 {copies} 份副本后，" if copies else "") + (
        f"{docs} 份文档中有 {failures} 份偏长。"
    )
    if personal and plugins:
        summary += f"个人和项目 {own_docs} 份，插件 {docs - own_docs} 份。"
    if missing:
        summary += f"{missing} 份缺少篇幅数据。"
    return _reminder(
        "length",
        "文档篇幅",
        f"{failures} 份偏长" if failures else "数据不全" if missing else "未发现偏长",
        summary,
        "个人和项目合并去重，插件包内去重。简介超过 300 字符、主文件超过 500 行"
        "或全文估算超过 4,500 Token 时提醒。行数和全文估算包含文件头。",
        "把用途放在简介开头，保留必要步骤和验收方法，长示例可移入参考文件。"
        "篇幅本身不能证明读取失败。",
        evidence,
        targets,
    )


def _score_clients(row):
    # Respect the scanner's actual applicability, including a custom Gemini home.
    clients = _clients(row)
    if "共享" in clients and "applicable_clients" not in row:
        if __package__:
            from .audit_metrics import supported_sources
        else:
            from audit_metrics import supported_sources
        clients = sorted(supported_sources(clients))
    return [c for c in dict.fromkeys(clients) if c and c != "共享"]


_CATALOG_REASONS = {
    "local_curated": "来自当前会话未加载的本地插件",
    "explicit_only": "需显式指定",
    "unverified_cache": "仅有缓存、启用状态待核实",
}


def codex_catalog_note(row):
    if (row.get("visibility_by_client") or {}).get("Codex") != "未在最近清单":
        return ""
    reason = row.get("codex_catalog_exclusion")
    if reason != "explicit_only" and row.get("group") != "插件":
        return ""
    return _CATALOG_REASONS.get(reason, "") if isinstance(reason, str) else ""


def _explain_exclusions(item, skipped):
    counts = Counter()
    packages = Counter()
    for row in skipped:
        reason = row["codex_catalog_exclusion"]
        counts[reason] += 1
        label = row.get("plugin") or row.get("plugin_id") or row["name"]
        packages[reason, label] += 1
    item["excluded"] = dict(counts)
    item["scope_note"] = ""
    if not counts:
        return
    detail = "，".join(
        f"{counts[k]} 项{label}" for k, label in _CATALOG_REASONS.items() if counts[k]
    )
    item["scope_note"] = f"另有 {detail}，不计入清单覆盖。"
    item["summary"] += item["scope_note"]
    item["evidence"].extend(
        f"{label}　Codex · {_CATALOG_REASONS[reason]}（{n} 项，不计分）"
        for (reason, label), n in sorted(packages.items())
    )


def _catalog_sections(rows, current, unresolved):
    pairs = recent_pairs = names_only = unpaired = 0
    misses = []
    recent_misses = []
    skipped = []
    recent_skipped = []
    for row in rows:
        if row["group"] == "项目":
            continue
        states = row.get("visibility_by_client") or {}
        reads = row.get("recent_reads_by_client") or {}
        for client in _score_clients(row):
            recent = _count(reads.get(client)) and reads[client] > 0
            state = states.get(client)
            if not current.get(client) or state not in (
                "可见",
                "去简介可见",
                "未在最近清单",
            ):
                unpaired += recent
                continue
            if client == "Codex" and codex_catalog_note(row):
                skipped.append(row)
                if recent:
                    recent_skipped.append(row)
                continue
            pairs += 1
            recent_pairs += recent
            names_only += state == "去简介可见"
            if state == "未在最近清单":
                misses.append((client, row))
                if recent:
                    recent_misses.append((client, row))

    def section(key, title, weight, count, missing, excluded, rule, skip):
        listed = count - len(missing)
        summary = (
            f"当日可核对 {count} 项，已列出 {listed} 项，未列出 {len(missing)} 项。"
        )
        if missing:
            advice = "核对未匹配条目的来源和启用范围。未匹配无法单独证明截断或失效。"
        elif excluded:
            advice = "使用前可核对插件来源、启用状态和显式调用方式。"
        else:
            advice = "清单只能确认入口是否列出，实际效果需另行验证。"
        item = _section(
            key,
            title,
            weight,
            listed,
            count,
            summary,
            rule + "仅列名称也算列出。跳过项目项、未知状态和过期清单。"
            "Codex 只统计应自动列出的入口。",
            advice,
            [f"{_label(row)}　在 {c} 当日清单未匹配" for c, row in missing],
            skip,
            targets=[dict(name=r["name"], client=c) for c, r in missing[:3]],
        )
        item.update(pairs=count, listed=listed, problem_count=len(missing))
        _explain_exclusions(item, excluded)
        return item

    overall = section(
        "listed", "整体清单覆盖", 30, pairs, misses, skipped,
        "按条目和客户端配对，计算当日清单列出的比例。",
        "没有可与当日清单配对的同端候选。",
    )
    overall["names_only"] = names_only
    recent = section(
        "recent", "近期清单覆盖", 20, recent_pairs, recent_misses, recent_skipped,
        "取近 30 天读过的条目，计算同一客户端当日清单列出的比例。"
        "这些条目也计入整体清单覆盖，重复读取只算一次。",
        "近 30 天没有可与当日清单配对的同端读取记录。",
    )
    if unpaired:
        recent["summary"] += f"另有 {unpaired} 项近期记录缺少可比清单。"
    if _count(unresolved) and unresolved:
        recent["rule"] += f"扫描期内 {unresolved} 条未归属事件不计入近期读取。"
    return overall, recent


def _name_key(text):
    return unicodedata.normalize("NFC", text.strip().casefold())


def _names(rows):
    groups = defaultdict(list)
    for row in rows:
        scope = ""
        if row["group"] == "项目":
            scope = row.get("project_root")
            if not scope:
                continue
        namespace = ""
        if row["group"] == "插件":
            namespace = _name_key(row.get("plugin_id") or row.get("plugin") or "")
            if not namespace:
                continue
        name = _name_key(row.get("declared_name") or "") or _name_key(row["name"])
        for client in _score_clients(row):
            # Like audit_metrics.resolve_name, Gemini gives the shared tier priority.
            shared_tier = client == "Gemini CLI" and "共享" in row["clients"]
            groups[client, scope, namespace, shared_tier, name].append(row)
    evidence = []
    targets = []
    count = sum(map(len, groups.values()))
    for (client, _, plugin, _, name), members in groups.items():
        if len(members) < 2:
            continue
        qualified = f"{plugin}:{name}" if plugin else name
        note = f"{client} 中有 {len(members)} 项同名「{qualified}」"
        hashes = [r.get("hash") for r in members]
        if all(hashes):
            note += (
                "，SKILL.md 内容相同"
                if len(set(hashes)) == 1
                else "，SKILL.md 内容存在差异"
            )
        evidence.append(note)
        targets.append(dict(name=qualified, client=client, count=len(members)))
    item = _section(
        "names",
        "名称区分",
        15,
        len(groups),
        count,
        f"核对 {count} 个入口，多出 {count - len(groups)} 个同名入口。",
        "同一客户端、范围和优先级内，按不同名称的占比计分。优先用声明名，忽略大小写。"
        "插件名作为前缀，跳过范围不明的项目。"
        "共享入口分端统计，Gemini CLI 另区分共享和本地。",
        "核对同名入口的来源、触发条件和附属脚本。"
        "即使 SKILL.md 相同，也不能推断可以删除。",
        evidence,
        "没有可区分客户端和来源的入口",
        targets=targets[:3],
    )
    item.update(
        entries=count, distinct=len(groups), collisions=len(evidence),
        problem_count=len(evidence),
    )
    return item


def _confirmed_overflow(codex, budget, observed):
    overflow = budget.get("overflow_confirmed")
    omitted = codex.get("omitted_count")
    if omitted is not None and not _count(omitted):
        return None
    if overflow is True:
        return True
    if overflow is not False or omitted or codex.get("warning"):
        return None
    # Only measured host data can corroborate a negative result in a partial scan.
    host = (
        codex.get("used_tokens"),
        codex.get("used_chars"),
        budget.get("host_tokens"),
        budget.get("host_chars"),
    )
    if observed or any(_count(n) and n > 0 for n in host):
        return False
    return None


def _measurement(*values):
    return next((v for v in values if _count(v)), None)


def _directory_agent(audit):
    name = audit.get("report_agent")
    if "report_agent" not in audit:
        # Legacy reports always used the Codex directory, irrespective of
        # installed clients. Only a genuine snapshot identifies that source.
        codex = (audit.get("visibility") or {}).get("codex") or {}
        if codex.get("has_snapshot") is True:
            return "Codex"
        return None
    if not isinstance(name, str) or name.strip().casefold() in ("", "unknown"):
        return None
    return name.strip()


def _source_metrics(snapshot):
    sources = {}
    for source in ("desktop", "cli"):
        record = (snapshot.get("sources") or {}).get(source)
        if not isinstance(record, dict):
            continue
        stamp = record.get("file_date")
        origin = record.get("timestamp_source")
        sources[source] = dict(
            file_date=stamp if _day(stamp) else None,
            timestamp_source=origin if origin in ("file", "event") else None,
            catalog_rows=_measurement(record.get("catalog_rows")),
            matched_entries=_measurement(record.get("matched_entries")),
            catalog_chars=_measurement(record.get("catalog_chars")),
        )
    return sources


def _directory_info(audit, rows):
    agent = _directory_agent(audit)
    label = agent or "当前客户端"
    counts = (audit.get("agent_metrics") or {}).get(agent) or {}
    candidates = sum(agent in _score_clients(row) for row in rows) if agent else None
    vis = audit.get("visibility") or {}
    key = {"Codex": "codex", "Antigravity": "antigravity"}.get(agent)
    snapshot = (vis.get(key) or {}) if key else {}
    has_snapshot = snapshot.get("has_snapshot") is True
    history = audit.get("history") or {}
    date_key = history.get("catalog_date") if agent == "Codex" else snapshot.get("date")
    stamp = date_key if has_snapshot and _day(date_key) else None
    sources = (
        _source_metrics(snapshot) if has_snapshot and agent == "Antigravity" else {}
    )
    current = (
        stamp is not None
        and stamp == audit.get("date")
        and all(s["file_date"] == stamp for s in sources.values())
    )
    listed = catalog_rows = None
    if has_snapshot:
        listed = _measurement(counts.get("listed"))
        catalog_rows = _measurement(snapshot.get("catalog_rows"))
        if agent == "Codex":
            listed = _measurement(listed, (audit.get("summary") or {}).get("desktop"))
            catalog_rows = _measurement(catalog_rows, history.get("catalog_rows"))
    info = dict(
        agent=agent,
        label=label,
        candidates=candidates,
        used=_measurement(counts.get("used")),
        reads=_measurement(counts.get("reads")),
        recent=_measurement(counts.get("recent")),
        recent_reads=_measurement(counts.get("recent_reads")),
        has_snapshot=has_snapshot,
        current=current,
        date=stamp,
        catalog_rows=catalog_rows,
        listed=listed,
        sources=sources,
        used_tokens=None,
        used_chars=None,
        budget_tokens=None,
        budget_chars=None,
        overflow_confirmed=None,
        omitted_count=None,
    )
    if agent == "Codex" and has_snapshot:
        budget = audit.get("budget") or {}
        state = ((history.get("coverage") or {}).get(agent) or {}).get("state")
        observed = state in ("observed", "observed_90d")
        warning = (
            _confirmed_overflow(snapshot, budget, observed)
            if current and candidates else None
        )
        info.update(
            used_tokens=_measurement(
                snapshot.get("used_tokens"), budget.get("host_tokens")
            ),
            used_chars=_measurement(
                snapshot.get("used_chars"), budget.get("host_chars")
            ),
            budget_tokens=_measurement(
                snapshot.get("budget_tokens"), budget.get("budget_tokens")
            ),
            budget_chars=_measurement(
                snapshot.get("budget_chars"), budget.get("budget_chars")
            ),
            overflow_confirmed=warning,
            omitted_count=(snapshot.get("omitted_count") or None) if warning else None,
        )
    if not agent:
        note = "未记录体检客户端，无法确定目录来源。"
    elif not has_snapshot:
        note = f"未获得 {agent} 的目录快照。"
    elif not current:
        note = "清单日期缺失或不全是体检当日，快照仅供参考。"
    elif agent == "Antigravity":
        note = "清单记录了路径，无法核实简介展示或超限状态。"
    elif not candidates:
        note = "没有适用的候选条目。"
    else:
        note = "本机目录用量与共享预算范围不同，无法推算剩余容量。"
    info["note"] = note
    return info


def directory_info(audit):
    """Project only the selected reader's aggregate evidence for the dashboard."""
    rows = [
        r
        for r in audit.get("rows", [])
        if isinstance(r, dict)
        and r.get("group")
        and isinstance(r.get("clients"), list)
        and not _exclusion(r)
    ]
    return _directory_info(audit, rows)


def _budget(rows, info):
    agent = info["agent"]
    title = f"{agent} 目录状态" if agent else "目录状态"
    warning = info["overflow_confirmed"]
    omitted = info["omitted_count"]
    status = "证据不足"
    described = listed = None
    evidence = []
    rule = "只核对发起体检的客户端当日目录，无法确认的状态留空。"
    if agent != "Codex" or not info["current"] or not info["candidates"]:
        summary = info["note"]
        if info["candidates"] is not None:
            summary += f"适用候选 {info['candidates']} 项。"
        if info["reads"] is not None:
            summary += f"该端共确认 {info['reads']} 次读取。"
        if info["has_snapshot"] and info["listed"] is not None:
            summary += f"快照与本机匹配 {info['listed']} 项。"
    else:
        if omitted:
            status = f"省略 {omitted} 项"
            summary = f"会话报告超限，明确省略 {omitted} 项。"
        elif warning:
            status = "有超限告警"
            summary = "有超限告警，未确认省略数量。"
        elif warning is False:
            status = "未见超限告警"
            summary = "当日未见超限告警。"
        else:
            summary = "告警证据不足或记录矛盾。"

        rule += "仅列名称也算可见，可能源于默认设置，不能据此判定超限。"
        described = 0
        names_only = []
        for row in rows:
            if agent not in _score_clients(row):
                continue
            state = (row.get("visibility_by_client") or {}).get(agent)
            if state == "可见":
                described += 1
            elif state == "去简介可见":
                names_only.append(row)
        listed = described + len(names_only)
        if not listed:
            summary += "没有可核对简介状态的已列出条目。"
        elif not described:
            summary += f"已列出的 {listed} 项均只显示名称。"
        else:
            summary += (
                f"列出 {listed} 项，{described} 项有简介，"
                f"{len(names_only)} 项仅有名称。"
            )
        if names_only:
            examples = "、".join(_label(r) for r in names_only[:3])
            evidence.append(f"仅列名称的条目示例包括 {examples}。")

    item = _reminder(
        "budget", title, status, summary,
        rule,
        "核对客户端版本与简介展示设置。没有具体条目的证据时，请勿据此删减 Skill。",
        evidence,
    )
    item.update(
        overflow_confirmed=warning,
        omitted_count=omitted,
        described=described,
        listed=listed,
    )
    return item


def _usage(audit, rows, exclusions):
    today = audit["date"]
    start = (date.fromisoformat(today) - timedelta(days=89)).isoformat()
    counts = dict(
        total=len(rows), confirmed=0, older=0, invalid=0, no_trace=0, lead=0, unknown=0
    )
    for row in rows:
        reads, last = row.get("reads"), row.get("last")
        if _count(reads) and reads:
            if not _day(last) or last > today:
                category = "invalid"
            else:
                category = "confirmed" if last >= start else "older"
        else:
            status = row.get("history_status")
            category = status if status in ("lead", "no_trace") else "unknown"
        counts[category] += 1
    # A partial scan with no observations (e.g. only parse errors) has no
    # defensible zero. A dated hit or a covered no-trace row is direct evidence.
    coverage = audit["history"].get("coverage") or {}
    applicable = {c for row in rows for c in _score_clients(row)}
    observed = any(
        client.get("state") in ("observed", "observed_90d")
        or (
            client.get("state") == "partial"
            and _count(client.get("days"))
            and client["days"] > 0
        )
        for name, client in coverage.items()
        if name in applicable
    )
    usable = observed or counts["confirmed"] or counts["older"] or counts["no_trace"]
    hits = counts["confirmed"]
    n = counts["total"]
    scope = ""
    if exclusions:
        skipped = "、".join(
            f"{reason} {exclusions[reason]} 项"
            for reason in ("系统内置", "明确禁用", "有条件")
            if exclusions[reason]
        )
        scope = f"从 {len(audit['rows'])} 项中排除{skipped}。"
    item = _reminder(
        "usage",
        "90 天记录覆盖",
        f"{hits / n:.1%} 有记录" if usable else "证据不足",
        (
            f"{start} 至 {today}，{n} 项中有 {hits} 项有读取记录"
            f"（{hits / n:.1%}），{n - hits} 项未确认。"
            if usable else "没有可核对的客户端历史记录。"
        ),
        f"{scope}按全部候选统计近 90 个自然日有确认记录的比例。"
        "共享和插件条目逐项统计，重复读取只算一次。",
        "核对客户端历史是否完整。未见记录不能证明未使用，请勿据此停用或删除。",
        [
            f"仅有线索 {counts['lead']} 项，历史未知 {counts['unknown']} 项",
            f"记录过早 {counts['older']} 项，日期缺失或异常 {counts['invalid']} 项",
            f"已观察但未见记录 {counts['no_trace']} 项",
        ],
    )
    item["coverage"] = counts
    return item


def _score(audit):
    history = audit["history"]
    rows = audit["rows"]
    today = audit["date"]
    if (
        audit.get("sanitized")
        or audit["schema"] != 2
        or not _day(today)
        or not isinstance(rows, list)
        or not _count(audit["summary"]["entries"])
        or audit["summary"]["entries"] != len(rows)
        or not _count(history["discovery_errors"])
        or history["discovery_errors"]
    ):
        return None
    for row in rows:
        if (
            row["group"] not in ("个人", "项目", "插件", "系统")
            or not isinstance(row["name"], str)
            or not row["name"].strip()
            or not isinstance(row["clients"], list)
            or not row["clients"]
            or not all(isinstance(c, str) and c for c in row["clients"])
            or not isinstance(_clients(row), list)
        ):
            return None
    exclusions = Counter()
    candidates = []
    for row in rows:
        if reason := _exclusion(row):
            exclusions[reason] += 1
        else:
            candidates.append(row)
    rows = candidates
    if not rows or any(
        not isinstance(r["issue_codes"], list)
        or any(c not in _ERRORS and c != "long_description" for c in r["issue_codes"])
        for r in rows
    ):
        return None
    vis = audit.get("visibility") or {}
    codex = vis.get("codex") or {}
    agy = vis.get("antigravity") or {}
    current_codex = (
        codex.get("has_snapshot") is True and history.get("catalog_date") == today
    )
    current = {
        "Codex": current_codex,
        "Antigravity": agy.get("has_snapshot") is True
        and agy.get("date") == today
        and all(
            s.get("file_date") == today for s in (agy.get("sources") or {}).values()
        ),
    }
    personal, plugins = _sources(rows)
    sections = [
        _files(personal, plugins),
        *_catalog_sections(rows, current, history.get("unresolved_events")),
        _names(rows),
    ]
    reminders = [
        _budget(rows, _directory_info(audit, rows)),
        _length(personal, plugins),
        _usage(audit, rows, exclusions),
    ]
    scored = [s for s in sections if s["points"] is not None]
    return dict(
        version="0.5.1",
        total=sum(round(s["points"] * 10) for s in scored) / 10,
        maximum=sum(s["max"] for s in scored),
        count=len(rows),
        sections=sections,
        reminders=reminders,
    )


def score_audit(audit):
    """Return a per-dimension breakdown, or None for unsafe/incomplete input."""
    try:
        return _score(audit)
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        return None
