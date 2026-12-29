"""Render a self-contained comparison without mixing in private review files."""

from html import escape

import papers
import question_page
from check_details import STATES, paired_checks
from local_io import write_text
from report_values import (
    ARMS,
    NETWORK_TASKS,
    delta_label,
    direction,
    duration,
    on_evidence,
    percent_change,
    score_delta,
    skill_records,
    token_label,
    topic_scores,
)

TONE = {"up": "good", "down": "bad", "tie": "plain"}


def pill(value):
    return f'<span class="dpill {TONE[direction(value)]}">{delta_label(value)}</span>'


def topic_table(rows, spec):
    lines = []
    for name, tasks, off, on in topic_scores(rows, spec["topics"]):
        lines.append(
            f"<tr><td>{escape(name)}</td><td>{len(tasks)}</td><td>{off:.2f}</td>"
            f"<td>{on:.2f}</td><td>{pill(on - off)}</td></tr>"
        )
    return (
        '<section class="block topics"><h2>专项成绩</h2>'
        '<div class="tbl-wrap sheet"><table><thead><tr><th>专项</th><th>题数</th>'
        "<th>关闭</th><th>开启</th><th>分差</th></tr></thead><tbody>"
        + "".join(lines)
        + '</tbody></table></div><p class="note-line">'
        "每题等权。未测专项不计零分。</p></section>"
    )


def check_row(task, label, checks, contribution):
    if checks is None:
        return ""
    start = f'<tr class="check-row" data-parent="{escape(task)}"><td colspan="5">'
    if not checks:
        return (
            start
            + '<p class="check-note">两组检查记录不完整或不一致，'
            '无法逐项核对。</p></td></tr>'
        )
    changed = sum(c["off"] != c["on"] for c in checks)
    summary = f"{changed} 项变化" if changed else "各项判定相同"
    lines = [
        start,
        '<details class="check-detail">',
        f'<summary><span class="check-link"><i class="chevron" aria-hidden="true"></i>'
        f'<span class="check-context">{escape(label)}，</span>'
        f'查看 {len(checks)} 项检查</span>'
        f'<span>{summary}</span>'
        '<span class="contribution">计入均分 '
        f'{delta_label(contribution)} 分</span>'
        "</summary><ul>",
    ]
    notes = []
    for check in checks:
        differs = check["off"] != check["on"]
        states = {check["off"], check["on"]}
        title = f"<b>{escape(check['label'])}</b>" if check.get("label") else ""
        lines.append(
            f'<li class="{"changed" if differs else "same"}">'
            f'<span class="check-name">{title}'
            f'<code>{escape(check["name"])}</code></span>'
        )
        for arm, group in (("off", "关闭"), ("on", "开启")):
            state = check[arm]
            lines.append(
                f'<span class="outcome {state}"><small>{group}</small>'
                f'{STATES[state]}</span>'
            )
        for arm, value in check.get("speed", {}).items():
            group = "关闭" if arm == "off" else "开启"
            lines.append(
                f'<span class="speed">{group}组内，串行用时 ÷ 并行用时为 '
                f"<span>{value['shown']}×，</span>"
                f"<span>门槛 {value['required']}×。</span></span>"
            )
            if float(value["shown"]) == float(value["required"]):
                notes.append("显示的倍率已取两位小数，是否通过以判分器的原始判断为准。")
        lines.append("</li>")
        if "error" in states:
            notes.append("检查报错，需核对交付物和判分环境。")
        if "skipped" in states:
            notes.append(
                "单边跳过按未通过计。" if differs else "共同跳过的检查不计入分母。"
            )
    lines.append("</ul>")
    if notes:
        lines.append('<p class="check-note">' + "".join(dict.fromkeys(notes)) + "</p>")
    lines.append("</details></td></tr>")
    return "".join(lines)


def _evidence_badge(on, records, rich):
    names = escape(", ".join(records) or "无记录")
    if rich:
        status = escape(on["assignment_status"])
        return (
            f'<span class="rbadge">{status}</span><small class="rsub">{names}</small>'
        )
    tone = "good" if records else "plain"
    return f'<span class="rbadge {tone}">{names}</span>'


def _score_cells(row, checks, rich):
    # Only legacy non-quality rows can show raw counts without paired checks.
    counted = bool(checks) or (
        checks is None
        and not rich
        and not any("metrics" in row[a] or "local_fraction" in row[a] for a in ARMS)
    )
    for arm in ARMS:
        stats = row[arm]
        passed = ""
        if counted:
            passed = (
                f'<small class="passed">通过 {stats["passed"]}'
                f" / {stats['tests']}</small>"
            )
        yield f"<td>{stats['continuous']:.2f}{passed}</td>"


def _metric_rows(task, metrics):
    for key in dict.fromkeys(k for group in metrics for k in group):
        cells = "".join(
            "<td>" + (f"{m[key]:.2f}" if key in m else "—") + "</td>" for m in metrics
        )
        yield (
            f'<tr class="metric" data-parent="{escape(task)}">'
            f"<td>{escape(key)}</td>"
            f"{cells}<td></td><td></td></tr>"
        )


def tasks_table(rows, spec, links, rich, *, records_by_task=None):
    labels = dict(zip(spec.get("chosen", []), spec.get("labels", []), strict=False))
    lines = []
    for row in sorted(rows, key=lambda r: -abs(score_delta(r))):
        task = row["task"]
        label = labels.get(task, papers.FIELD_TASKS.get(task, task))
        delta = score_delta(row)
        checks = paired_checks(row)
        metrics = [row[arm].get("metrics", {}) for arm in ARMS]
        if task == "field-privacy" and any(
            values.get("最弱帧", 0) < 90 for values in metrics
        ):
            label += "（可能有漏遮，请复核）"
        records = (
            records_by_task[task]
            if records_by_task is not None
            else skill_records(row["on"])
        )
        origin = question_page.source_html(task)
        attribution = f'<small class="task-source">{origin}</small>' if origin else ""
        search = " ".join([label, task, *records]).lower()
        evidence = _evidence_badge(row["on"], records, rich)
        lines.append(
            f'<tr class="task-row" data-task="{escape(task)}" '
            f'data-dir="{direction(delta)}" '
            f'data-read="{int(bool(records))}" data-q="{escape(search)}">'
            f'<td><span class="tname" title="{escape(task)}">'
            f"{escape(label)}</span>{links.get(task, '')}{attribution}</td>"
        )
        lines.extend(_score_cells(row, checks, rich))
        # The zero line is centered. Both directions keep the same 100-point scale.
        width = min(100, abs(round(delta, 2))) / 2
        lines.append(
            '<td><span class="spread" aria-hidden="true">'
            f'<i style="width:{width:g}%"></i></span>'
            f"{pill(delta)}</td><td>{evidence}</td></tr>"
        )
        lines.extend(_metric_rows(task, metrics))
        lines.append(check_row(task, label, checks, delta / len(rows)))
    return "".join(lines)


def score_table(m, fields):
    result = []
    for label, key, fmt in fields:
        values = [m[arm].get(key) for arm in ARMS]
        cells = "".join(
            "<td>" + ("—" if v is None else format(v, fmt)) + "</td>" for v in values
        )
        change = "—"
        if None not in values:
            delta = values[1] - values[0]
            # Reuse the mean of paired deltas to match the headline at rounding
            # boundaries.
            if key in ("continuous", "score"):
                delta = (m.get(key) or {}).get("delta", delta)
            amount = format(abs(delta), fmt)
            sign = "" if amount == format(0, fmt) else "+" if delta > 0 else "−"
            change = sign + amount
        result.append(f"<tr><td>{label}</td>{cells}<td>{change}</td></tr>")
    return "".join(result)


def bar(label, value, arm):
    size = max(0, min(100, value))
    return (
        f'<div class="bar {arm}"><span>{label}</span>'
        f'<div class="track"><i style="width:{size:.4f}%"></i></div>'
        f"<b>{value:.2f}</b></div>"
    )


def _introduction(profile, size, is_rich, skill, regraded):
    if papers.question_bank.is_local(profile):
        title = papers.title(profile)
        explain = "这套自选题仅反映所选任务的表现，各题等权计分。"
    elif profile in papers.SPECIAL:
        title = papers.title(profile)
        explain = (
            "本卷覆盖全部工作类型。"
            if profile == "all"
            else "本卷仅测所选工作类型，不能外推到其他工作。"
        )
        if is_rich:
            explain = (
                "本卷仅反映所选任务。新增任务按整题记录通过，"
                "连续分取实际检查比例或原评分器奖励。"
            )
        explain += "两组比较整套 Skill 的开关效果。"
    else:
        # Old reports can omit the standard profile. Identify it by size.
        by_size = {count: name for name, count in papers.STANDARD.items()}
        title = papers.title(by_size[size])
        explain = {
            3: (
                "这三题用于定位值得复查的任务。单题占三分之一，"
                "请勿据此推断全卷涨跌或决定删除 Skill。"
            ),
            23: (
                "题目选自 30 题专业卷，仅按本卷 23 题等权计分。"
                "成绩不折算为专业卷或全题库得分。"
            ),
            30: "本卷包含完整的本地 30 题。",
        }[size]
    if skill:
        explain += (
            f" 开启组整卷指定 {escape(skill)}。读取证据不计分，也不能证明实际应用。"
        )
    else:
        explain += " 开启组由模型自主选择 Skill。"
    if regraded:
        explain = "离线复判 · 沿用原作答、用量和耗时，未重新调用模型。" + explain
    return title, explain


def _score_notes(rows, m, skill, recorded):
    notes = []
    clean = m.get("continuous_offline") or m.get("continuous_28")
    if clean:
        excluded = sum(row["task"] in NETWORK_TASKS for row in rows)
        notes.append(
            f'<p class="note-line">排除 {excluded} 道依赖联网取数的供需题后，'
            f"余下 {len(rows) - excluded} 题的连续分为"
            f"关闭组 {clean['off']:.2f} 分，开启组 {clean['on']:.2f} 分。</p>"
        )
    if recorded == 0:
        if skill:
            notes.append(
                '<p class="note-line caution">零触发提示：'
                '开启组全程未检测到指定 Skill'
                f'（{escape(skill)}）的读取或激活记录，'
                "无法将分差归因于指定项。"
                "请核对可见性、其他 Skill 的参与情况和日志完整性。</p>"
            )
        else:
            notes.append(
                '<p class="note-line caution">零触发提示：'
                '开启组未检测到 Skill 读取或激活记录'
                f'（0 / {len(rows)} 题）。'
                "目录差异、日志覆盖和采样波动都可能影响判断，无法据此推断 Skill 无效。"
                "核对客户端清单后，可用 --skill 指定名称定向复测。</p>"
            )
    if len(rows) <= 5:
        notes.append(
            '<p class="note-line caution">短卷波动提示：'
            f'本卷仅 {len(rows)} 题且每组单次采样，'
            "模型自身随机波动可能较大，请结合逐题交付物与读取记录复核，勿仅凭单次总分差决定删留。</p>"
        )
    if m["off"]["continuous"] >= 95.0:
        notes.append(
            '<p class="note-line caution">高分天花板提示：'
            f'关闭组连续分已达 {m["off"]["continuous"]:.2f} 分，'
            "剩余提分空间有限，较难测出正向增益。</p>"
        )
    return "".join(notes)


def _method(profile, provider, skill_count, is_rich, field):
    if type(skill_count) is not int or skill_count < 0:
        skill_count = "—"
    if is_rich:
        return (
            "<p>本卷使用第三方原题和本地判分适配。每题等权，连续分按各题测试通过比例或原始质量奖励计算。"
            "工程项目在断网 Linux 运行，仓库任务按补丁回归判分。"
            "办公协作仅比较模拟终态，"
            "部分任务增加交付完整性检查。结果只用于同卷对比，不代表官方榜单分数。</p>"
        )
    if field:
        return (
            f"<p>开启组清单 {skill_count} 条，关闭组 0 条。"
            "每题等权。视频实战题按实测质量计 0–100 分，"
            "其他题按有效测试通过比例计分。子项为诊断值，非简单平均。"
            "遮挡分仅反映测试画面中的文字残留，发布前仍需人工检查。"
            "同卷比较时请核对指定模式和读取证据。</p>"
        )
    if papers.question_bank.is_local(profile):
        source = "自选卷按逐题列出的题源与本地判分规则计分。"
    elif profile in papers.PUBLIC_FORMS:
        source = "本卷使用仓库内的八领域公开题目。"
    elif profile == "all":
        source = "本卷包含综合题与视频任务。"
    else:
        source = "本卷题目选自冻结的 30 道 SkillsBench 题。"
    inv_text = (
        f"Antigravity 探针自报开启组 {skill_count} 条，关闭组 0 条。"
        if provider == "agy"
        else f"开启组清单 {skill_count} 条，关闭组 0 条。"
    )
    ctrl_text = (
        "关闭组通过同名禁用条目和读取限制屏蔽 Skill。"
        "清单由模型在探针中自报，"
        "正式任务检查屏蔽文件和工具事件，无法独立核验每轮完整上下文。"
        if provider == "agy"
        else "关闭组禁用原生技能入口，无法证明所有文件都不可读。"
    )
    return (
        f"<p>{source}{inv_text} Skill 名称来自文件读取或激活记录。{ctrl_text}</p>"
        "<p>整题奖励遵循各题脚本。连续分按各题测试通过率等权平均乘 100。"
        "两组共同跳过的检查不计入分母，单边跳过不算通过。"
        "Windows 本地移植，调整容器路径，两题用 IronCalc 代替 ssconvert。"
        "结果仅适用于这套本地试卷，不能当作官方榜单成绩。</p>"
    )


def _display_summary(m, rows, provider, evidence):
    # Re-render older results without labelling mixed fields as verified counts.
    m = {**m, **{arm: m[arm].copy() for arm in ARMS}}
    provider_note = ""
    if provider != "codex":
        provider_note = "推理强度按请求设置。DEFAULT 表示使用客户端默认值。"
    if provider == "gemini":
        for arm in ARMS:
            if "unclassified_tokens" not in m[arm]:
                m[arm].update(output_tokens=None, uncached_plus_output=None)
        if any(m[a].get("output_tokens") is None for a in ARMS):
            provider_note += (
                "旧版记录未区分 Gemini 输出与总量中的其他部分，无法还原原始输出。"
            )
        else:
            provider_note += (
                "Gemini 输出按客户端原始字段统计，"
                "总量与输入、输出之和的差额单列为未细分。"
            )
    if provider == "agy" and any(m[a].get("activations") is None for a in ARMS):
        provider_note += (
            "旧版 Antigravity 的文件读取与激活记录无法拆分，合计题数仍可使用。"
        )
        for arm in ARMS:
            if "activations" not in m[arm]:
                m[arm].update(reads=None, activations=None)
    if "recorded" not in m["off"]:
        m["off"]["recorded"] = sum(bool(skill_records(row["off"])) for row in rows)
    m["on"].setdefault("recorded", evidence.recorded)
    return m, provider_note


def _score_tables(m, provider, field, assigned, size):
    agy = provider == "agy"
    core = [("逐题等权连续分", "continuous", ".2f")]
    detail = []
    if not field:
        core.append(("测试全部通过的题数", "full", "d"))
        detail.append(("按原题奖励计分", "score", ".2f"))
    core.extend([("累计作答秒数", "seconds", ",.1f"), ("总 Token", "total", ",d")])
    detail.extend(
        [
            ("读过 Skill 文件的题数", "reads", "d"),
            ("激活或注入 Skill 的题数", "activations", "d"),
            ("读取或激活的题数（去重）", "recorded", "d"),
            ("单题中位秒数", "median_seconds", ".1f"),
            ("客户端报告输入" if agy else "输入（含缓存）", "input_tokens", ",d"),
            (
                "缓存读取（单列）" if agy else "其中缓存命中",
                "cached_input_tokens",
                ",d",
            ),
            ("输出", "output_tokens", ",d"),
            ("未缓存输入 + 输出", "uncached_plus_output", ",d"),
        ]
    )
    if provider == "gemini":
        detail.append(("未细分 Token", "unclassified_tokens", ",d"))
    core_html = score_table(m, core)
    if assigned is not None:
        core_html += (
            f"<tr><td>指定项有记录的题数</td>"
            f"<td>—</td><td>{assigned} / {size}</td><td>—</td></tr>"
        )
    return core_html, score_table(m, detail)


def _token_note(m, provider):
    if provider == "agy":
        return "。Antigravity 按客户端原始总量统计，缓存读取单列，无法推算未缓存用量。"
    cost = percent_change(*(m[a].get("uncached_plus_output") for a in ARMS))
    return "。" if cost == "—" else f"，未缓存输入加输出变化 {cost}。"


def _headline(m, model, provider):
    off, on = m["off"], m["on"]
    paired = m["continuous"]
    delta = paired["delta"]
    meta = " · ".join(
        escape(str(x)) for x in (provider, model["model"], model["effort"])
    )
    return dict(
        run_meta=meta,
        delta=delta_label(delta),
        tone=TONE[direction(delta)],
        win=paired["win"],
        tie=paired["tie"],
        loss=paired["loss"],
        bars=bar("关闭", off["continuous"], "off")
        + bar("开启", on["continuous"], "on"),
        tok_pct=percent_change(off.get("total"), on.get("total")),
        tokens=" → ".join(token_label(m[a].get("total")) for a in ARMS),
        off_time=duration(off.get("seconds")),
        on_time=duration(on.get("seconds")),
        sign_p=f"{paired['sign_p']:.3f}",
    )


def _task_sections(rows, profile, rich, links, evidence):
    spec = (papers.read(profile) if papers.question_bank.is_local(profile)
            else papers.SPECIAL.get(profile, {}))
    hint = (
        '<p class="note-line">逐题明细含本机提示词、回复与交付物，请勿直接外发。</p>'
        if links
        else ""
    )
    return dict(
        review_hint=hint,
        topics=topic_table(rows, spec) if profile in papers.DOMAINS else "",
        tasks_title="逐题交付分与 Skill 记录" if rich else "逐题成绩与 Skill 记录",
        task_body=tasks_table(
            rows, spec, links or {}, rich, records_by_task=evidence.by_task
        ),
    )


def _asset(name):
    return (papers.BASE / "assets" / name).read_text("utf8")


def render(out, rows, m, config, links=None):
    profile = config.get("profile", "pro")
    skill = config.get("skill", "")
    provider = config["provider"]
    is_rich = profile in papers.EXTERNAL_FORMS
    field = any(row["task"] in papers.FIELD_TASKS for row in rows)
    evidence = on_evidence(rows)
    recorded = evidence.for_target(skill)
    title, explain = _introduction(
        profile, len(rows), is_rich, skill, config.get("regraded")
    )
    m, provider_note = _display_summary(m, rows, provider, evidence)
    core, detail = _score_tables(
        m, provider, field, recorded if skill else None, len(rows)
    )
    model = rows[0]["on"]
    html = _asset("results.html").format(
        theme=_asset("theme.css"),
        style=_asset("results.css"),
        icons=_asset("icons.html"),
        script=_asset("results.js"),
        title=escape(title),
        size=len(rows),
        recorded=recorded,
        mode="指定 " + escape(skill) if skill else "由模型自主选择",
        explain=explain,
        network=_score_notes(rows, m, skill, recorded),
        core=core,
        detail=detail,
        workers=int(config["workers"]),
        wall=f"{m['wall'] / 60:.1f}",
        graded=f"{m['with_grading'] / 60:.1f}",
        provider_note=provider_note,
        token_note=_token_note(m, provider),
        method=_method(profile, provider, model.get("skill_count"), is_rich, field),
        **_headline(m, model, provider),
        **_task_sections(
            rows, profile, field or bool(skill) or is_rich, links, evidence
        ),
    )
    write_text(out / "index.html", html)
