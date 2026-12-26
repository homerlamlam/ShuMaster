"""Render a self-contained comparison without mixing in private review files."""

from html import escape

import papers
from local_io import write_text
from report_values import (
    ARMS,
    NETWORK_TASKS,
    delta_label,
    direction,
    duration,
    percent_change,
    skill_records,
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


def tasks_table(rows, spec, links, rich):
    labels = dict(zip(spec.get("chosen", []), spec.get("labels", []), strict=False))
    lines = []

    def change(row):
        return row["on"]["continuous"] - row["off"]["continuous"]

    for row in sorted(rows, key=lambda r: -abs(change(r))):
        task = row["task"]
        label = labels.get(task, papers.FIELD_TASKS.get(task, task))
        delta = change(row)
        metrics = [row[arm].get("metrics", {}) for arm in ARMS]
        if task == "field-privacy" and any(
            values.get("最弱帧", 0) < 90 for values in metrics
        ):
            label += "（可能有漏遮，请复核）"
        records = skill_records(row["on"])
        search = " ".join([label, task, *records]).lower()
        names = escape(", ".join(records) or "无记录")
        if rich:
            status = escape(row["on"]["assignment_status"])
            evidence = (
                f'<span class="rbadge">{status}</span>'
                f'<small class="rsub">{names}</small>'
            )
        else:
            evidence = (
                f'<span class="rbadge {"good" if records else "plain"}">{names}</span>'
            )
        lines.append(
            f'<tr class="task-row" data-task="{escape(task)}" '
            f'data-dir="{direction(delta)}" '
            f'data-read="{int(bool(records))}" data-q="{escape(search)}">'
            f'<td><span class="tname" title="{escape(task)}">'
            f"{escape(label)}</span>{links.get(task, '')}</td>"
        )
        for arm in ARMS:
            stats = row[arm]
            passed = (
                ""
                if rich
                else f'<small class="passed">通过 {stats["passed"]}'
                f" / {stats['tests']}</small>"
            )
            lines.append(f"<td>{stats['continuous']:.2f}{passed}</td>")
        lines.append(f"<td>{pill(delta)}</td><td>{evidence}</td></tr>")
        for key in dict.fromkeys(k for group in metrics for k in group):
            cells = "".join(
                "<td>" + (f"{m[key]:.2f}" if key in m else "—") + "</td>"
                for m in metrics
            )
            lines.append(
                f'<tr class="metric" data-parent="{escape(task)}">'
                f"<td>{escape(key)}</td>"
                f"{cells}<td></td><td></td></tr>"
            )
    return "".join(lines)


def score_table(m, fields):
    result = []
    for label, key, fmt in fields:
        values = [m[arm].get(key) for arm in ARMS]
        cells = "".join(
            "<td>" + ("—" if v is None else format(v, fmt)) + "</td>" for v in values
        )
        result.append(f"<tr><td>{label}</td>{cells}</tr>")
    return "".join(result)


def bar(label, value, arm):
    size = max(0, min(100, value))
    return (
        f'<div class="bar {arm}"><span>{label}</span>'
        f'<div class="track"><i style="width:{size:.4f}%"></i></div>'
        f"<b>{value:.2f}</b></div>"
    )


def render(out, rows, m, config, links=None):
    profile = config.get("profile", "pro")
    spec = papers.SPECIAL.get(profile, {})
    is_rich = profile in papers.LOCAL or profile in papers.DOMAINS
    if profile in papers.SPECIAL:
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
        title = {3: "极速体检", 23: "快速跑分", 30: "专业测评"}[len(rows)]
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
        }[len(rows)]
    field = any(r["task"] in papers.FIELD_TASKS for r in rows)
    skill = config.get("skill", "")
    if skill:
        explain += (
            f" 开启组整卷指定 {escape(skill)}。读取证据不计分，也不能证明实际应用。"
        )
    else:
        explain += " 开启组由模型自主选择 Skill。"
    on_records = [skill_records(row["on"]) for row in rows]
    recorded = sum(bool(names) for names in on_records)
    assigned = sum(skill in names for names in on_records) if skill else None
    if config.get("regraded"):
        explain = "离线复判 · 沿用原作答、用量和耗时，未重新调用模型。" + explain

    notes = []
    clean = m.get("continuous_offline") or m.get("continuous_28")
    if clean:
        excluded = sum(row["task"] in NETWORK_TASKS for row in rows)
        notes.append(
            f'<p class="note-line">排除 {excluded} 道依赖联网取数的供需题后，'
            f"余下 {len(rows) - excluded} 题的连续分为"
            f"关闭组 {clean['off']:.2f} 分，开启组 {clean['on']:.2f} 分。</p>"
        )
    if (assigned if skill else recorded) == 0:
        if skill:
            notes.append(
                f'<p class="note-line">零触发提示：开启组全程未检测到指定 Skill（{escape(skill)}）的读取或激活记录，'
                "无法将分差归因于指定项。请核对可见性、其他 Skill 的参与情况和日志完整性。</p>"
            )
        else:
            notes.append(
                f'<p class="note-line">零触发提示：开启组未检测到 Skill 读取或激活记录（0 / {len(rows)} 题）。'
                "目录差异、日志覆盖和采样波动都可能影响判断，无法据此推断 Skill 无效。"
                "核对客户端清单后，可用 --skill 指定名称定向复测。</p>"
            )
    if len(rows) <= 5:
        notes.append(
            f'<p class="note-line">短卷波动提示：本卷仅 {len(rows)} 题且每组单次采样，'
            "模型自身随机波动可能较大，请结合逐题交付物与读取记录复核，勿仅凭单次总分差决定删留。</p>"
        )
    if m["off"]["continuous"] >= 95.0:
        notes.append(
            f'<p class="note-line">高分天花板提示：关闭组连续分已达 {m["off"]["continuous"]:.2f} 分，'
            "剩余提分空间有限，较难测出正向增益。</p>"
        )
    network = "".join(notes)

    if is_rich:
        method_html = (
            "<p>本卷使用第三方原题和本地判分适配。每题等权，连续分按各题测试通过比例或原始质量奖励计算。"
            "工程项目在断网 Linux 运行，仓库任务按补丁回归判分。"
            "办公协作仅比较模拟终态，"
            "部分任务增加交付完整性检查。结果只用于同卷对比，不代表官方榜单分数。</p>"
        )
    elif field:
        method_html = (
            f"<p>开启组清单 {rows[0]['on']['skill_count']} 条，关闭组 0 条。"
            "每题等权。视频实战题按实测质量计 0–100 分，"
            "其他题按有效测试通过比例计分。子项为诊断值，非简单平均。"
            "遮挡分仅反映测试画面中的文字残留，发布前仍需人工检查。"
            "同卷比较时请核对指定模式和读取证据。</p>"
        )
    else:
        if profile in (*papers.PUBLIC_DOMAINS, "domains-all"):
            source = "本卷使用仓库内的八领域公开题目。"
        elif profile == "all":
            source = "本卷包含综合题与视频任务。"
        else:
            source = "本卷题目选自冻结的 30 道 SkillsBench 题。"
        inv_text = (
            f"Antigravity 探针自报开启组 {rows[0]['on']['skill_count']}"
            " 条，关闭组 0 条。"
            if config["provider"] == "agy"
            else f"开启组清单 {rows[0]['on']['skill_count']} 条，关闭组 0 条。"
        )
        ctrl_text = (
            "关闭组通过同名禁用条目和读取限制屏蔽 Skill。"
            "清单由模型在探针中自报，"
            "正式任务检查屏蔽文件和工具事件，无法独立核验每轮完整上下文。"
            if config["provider"] == "agy"
            else "关闭组禁用原生技能入口，无法证明所有文件都不可读。"
        )
        method_html = (
            f"<p>{source}{inv_text} Skill 名称来自文件读取或激活记录。{ctrl_text}</p>"
            "<p>整题奖励遵循各题脚本。连续分按各题测试通过率等权平均乘 100。"
            "两组共同跳过的检查不计入分母，单边跳过不算通过。"
            "Windows 本地移植，调整容器路径，两题用 IronCalc 代替 ssconvert。"
            "结果仅适用于这套本地试卷，不能当作官方榜单成绩。</p>"
        )

    # Re-render older results without labelling mixed fields as verified counts.
    m = {**m, **{arm: m[arm].copy() for arm in ARMS}}
    provider_note = ""
    if config["provider"] != "codex":
        provider_note = "推理强度按请求设置。DEFAULT 表示使用客户端默认值。"
    if config["provider"] == "gemini":
        for arm in ARMS:
            if "unclassified_tokens" not in m[arm]:
                m[arm].update(output_tokens=None, uncached_plus_output=None)
        if any(m[a].get("output_tokens") is None for a in ARMS):
            provider_note += "旧版记录未区分 Gemini 输出与总量中的其他部分，无法还原原始输出。"
        else:
            provider_note += "Gemini 输出按客户端原始字段统计，总量与输入、输出之和的差额单列为未细分。"
    if config["provider"] == "agy" and any(m[a].get("activations") is None for a in ARMS):
        provider_note += "旧版 Antigravity 的文件读取与激活记录无法拆分，合计题数仍可使用。"
        for arm in ARMS:
            if "activations" not in m[arm]:
                m[arm].update(reads=None, activations=None)
    for arm in ARMS:
        if "recorded" not in m[arm]:
            m[arm]["recorded"] = sum(bool(skill_records(row[arm])) for row in rows)

    agy = config["provider"] == "agy"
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
    if config["provider"] == "gemini":
        detail.append(("未细分 Token", "unclassified_tokens", ",d"))
    core_html = score_table(m, core)
    if skill:
        core_html += (
            f"<tr><td>指定项有记录的题数</td>"
            f"<td>—</td><td>{assigned} / {len(rows)}</td></tr>"
        )

    off, on = m["off"], m["on"]
    cost = percent_change(off["uncached_plus_output"], on["uncached_plus_output"])
    if agy:
        note = "。Antigravity 按客户端原始总量统计，缓存读取单列，无法推算未缓存用量。"
    elif cost != "—":
        note = f"，未缓存输入加输出变化 {cost}。"
    else:
        note = "。"
    hint = (
        '<p class="note-line">逐题明细含本机提示词、回复与交付物，请勿直接外发。</p>'
        if links
        else ""
    )
    paired = m["continuous"]
    delta = paired["delta"]
    show_metrics = field or skill or is_rich
    model = rows[0]["on"]
    meta = " · ".join(
        escape(str(x)) for x in (config["provider"], model["model"], model["effort"])
    )
    assets = papers.BASE / "assets"

    def asset(name):
        return (assets / name).read_text("utf8")

    html = asset("results.html").format(
        theme=asset("theme.css"),
        style=asset("results.css"),
        icons=asset("icons.html"),
        script=asset("results.js"),
        title=escape(title),
        size=len(rows),
        run_meta=meta,
        delta=delta_label(delta),
        tone=TONE[direction(delta)],
        win=paired["win"],
        tie=paired["tie"],
        loss=paired["loss"],
        bars=bar("关闭", off["continuous"], "off")
        + bar("开启", on["continuous"], "on"),
        tok_pct=percent_change(off["total"], on["total"]),
        tokens=" → ".join(
            f"{m[a]['total']:,}" if m[a]["total"] is not None else "—" for a in ARMS
        ),
        off_time=duration(off["seconds"]),
        on_time=duration(on["seconds"]),
        recorded=assigned if skill else recorded,
        mode="指定 " + escape(skill) if skill else "由模型自主选择",
        explain=explain,
        network=network,
        review_hint=hint,
        topics=topic_table(rows, spec) if profile in papers.DOMAINS else "",
        tasks_title="逐题交付分与 Skill 记录"
        if show_metrics
        else "逐题成绩与 Skill 记录",
        task_body=tasks_table(rows, spec, links or {}, show_metrics),
        core=core_html,
        detail=score_table(m, detail),
        workers=int(config["workers"]),
        wall=f"{m['wall'] / 60:.1f}",
        graded=f"{m['with_grading'] / 60:.1f}",
        provider_note=provider_note,
        token_note=note,
        sign_p=f"{paired['sign_p']:.3f}",
        method=method_html,
    )
    write_text(out / "index.html", html)
