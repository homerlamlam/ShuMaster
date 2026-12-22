"""Audit a paired native run, then publish aggregate metrics and per-task evidence."""

import papers
import csv
import re
import json
import math
import sys
import xml.etree.ElementTree as ET
from html import escape
from pathlib import Path
from statistics import mean, median
from advanced import read, save

ARMS = ("off", "on")


def paired(values):
    win = sum(v > 0 for v in values)
    loss = sum(v < 0 for v in values)
    n = win + loss
    p = min(1, 2 * sum(math.comb(n, i) for i in range(min(win, loss) + 1)) / 2**n)
    return dict(delta=mean(values), win=win, tie=len(values) - n, loss=loss, sign_p=p)


def read_names(ev, trace):
    if "confirmed" in ev:
        return ",".join(ev["confirmed"])
    names = {Path(p).parent.name for p in ev["read_paths"]}
    if any("$" in name for name in names):
        names = {name for name in names if "$" not in name}
        catalog = {n.lower() for n in ev["names"]}
        for line in trace.read_text("utf8", errors="replace").splitlines():
            if not line.startswith("{") or "skill.md" not in line.lower():
                continue
            item = json.loads(line).get("item", {})
            if (
                item.get("exit_code") != 0
                or "skill.md" not in item.get("command", "").lower()
            ):
                continue
            for n in re.findall(
                r'(?im)^name: *["\x27]?([\w.-]+)', item.get("aggregated_output", "")
            ):
                if n.lower() in catalog:
                    names.add(n.lower())
    return ",".join(sorted(names))


def token_metrics(run, agy):
    data = {}
    for key in ("input_tokens", "cached_input_tokens", "output_tokens"):
        values = [u[key] for u in run["usage"]]
        data[key] = None if None in values else sum(values)
    cache = data["cached_input_tokens"]
    data["uncached_plus_output"] = (
        None if agy or cache is None else run["total"] - cache
    )
    return data


def collect(root, arm, k):
    file = k + ".json"
    run = read(root / "runs" / arm / file)
    ev = read(root / "evidence" / arm / file)
    dest = root / "verify" / arm / "checks" / k
    grade = read(dest / "score.json")
    probe = read(root / "evidence" / ("probe" + arm + ".json"))
    if not (
        (
            ev.get("path_hashes_verified")
            or ev.get("native_inventory_verified")
            or (
                ev.get("agy_mask_checked")
                and probe.get("agy_mask_checked")
                and ev.get("agy_permissions_checked")
                and probe.get("agy_permissions_checked")
            )
        )
        and ev["count"] == run["skill_count"] == probe["count"]
        and sorted(ev["names"]) == sorted(probe["names"])
        and (arm != "off" or ev["count"] == 0)
    ):
        raise ValueError(("visibility", arm, k))
    if (
        run["exit_code"]
        or not run["usage"]
        or (arm == "off" and (ev["injected"] or ev["read_paths"]))
    ):
        raise ValueError(("session", arm, k))
    tests = list(ET.parse(dest / "tests.xml").iter("testcase"))
    if len(tests) != grade["tests"]:
        raise ValueError(k)
    result = {
        c.get("classname", "") + "::" + c.get("name"): next(
            (t for t in ("failure", "error", "skipped") if c.find(t) is not None),
            "pass",
        )
        for c in tests
    }
    if (
        len(result) != len(tests)
        or list(result.values()).count("pass") != grade["passed"]
    ):
        raise ValueError(k)
    data = {
        key: run[key]
        for key in (
            "model",
            "effort",
            "prompt_hash",
            "seconds",
            "start",
            "end",
            "total",
            "commands",
            "skill_count",
        )
    }
    data.update(token_metrics(run, ev.get("agy_mask_checked")))
    data["reads"] = read_names(ev, root / "trace" / arm / (k + ".jsonl"))
    data["injected"] = str(ev["injected"]) if ev["injected"] else ""
    data.update(
        passed=grade["passed"],
        tests=len(tests),
        score=100 * grade["score"],
        continuous=100 * grade["passed"] / len(tests),
        verifier=grade["verifier"],
        verified=grade["end"],
        cases=result,
    )
    if "fraction" in grade:
        data["local_fraction"] = grade["fraction"]
    if k in papers.FIELD_TASKS:
        field = grade["field"]
        values = ET.parse(dest / "tests.xml").findall(".//property[@name='field']")
        if (len(values) != 1 or json.loads(values[0].attrib["value"]) != field
                or not 0 <= field["points"] <= 100 or grade["score"] != field["points"] / 100):
            raise ValueError("Invalid field score: " + k)
        data.update(metrics=field["metrics"], continuous=field["points"])
    reads = set(data["reads"].split(",")) | set(ev.get("injected", []))
    if arm == "off" and reads - {""}:
        raise ValueError("Unexpected control skill access")
    return data


def skill_records(item):
    import ast
    values = item.get("injected") or []
    if isinstance(values, str):
        values = ast.literal_eval(values)
    return sorted({name.strip() for name in [*item["reads"].split(","), *values] if name.strip()})


def assignment(row, skill):
    for arm in ARMS:
        item = row[arm]
        status = "关闭" if arm == "off" else "自主选择"
        if arm == "on" and skill:
            seen = skill_records(item)
            status = "有读取或激活记录" if skill in seen else "未检测到指定项读取"
        item.update(assigned=skill, assignment_status=status, skill_records=", ".join(skill_records(item)))


def normalize(row):
    left, right = [row[a]["cases"] for a in ARMS]
    if left.keys() != right.keys():
        raise ValueError(("test IDs", row["task"]))
    shared = sum(left[k] == right[k] == "skipped" for k in left)
    for a in ARMS:
        item = row[a]
        item["raw_tests"] = len(left)
        item["tests"] = len(left) - shared
        if "local_fraction" in item:
            item["continuous"] = 100 * item["local_fraction"]
        elif "metrics" not in item:
            item["continuous"] = 100 * item["passed"] / item["tests"]


def build(root):
    freeze = read(root / "frozen.json")
    keys = freeze["chosen"]
    profile = freeze.get("profile", "pro")
    spec = papers.path(profile)
    if len(set(keys)) != len(keys) or freeze != read(spec):
        raise ValueError("manifest")
    skill = read(root / "config.json").get("skill", "") if (root / "config.json").exists() else ""
    rows = []
    for k in keys:
        row = dict(task=k, **{a: collect(root, a, k) for a in ARMS})
        for field in ("model", "effort", "prompt_hash", "verifier"):
            if row["on"][field] != row["off"][field]:
                raise ValueError((k, field))
        normalize(row)
        assignment(row, skill)
        rows.append(row)
    metrics = {}
    for a in ARMS:
        group = [r[a] for r in rows]
        m = {
            key: None
            if any(x[key] is None for x in group)
            else sum(x[key] for x in group)
            for key in (
                "seconds",
                "commands",
                "total",
                "input_tokens",
                "cached_input_tokens",
                "output_tokens",
                "uncached_plus_output",
                "passed",
                "tests",
            )
        }
        m.update({key: mean(x[key] for x in group) for key in ("score", "continuous")})
        m.update(
            median_seconds=median(x["seconds"] for x in group),
            reads=sum(bool(x["reads"]) for x in group),
            full=sum(x["passed"] == x["tests"] for x in group),
        )
        metrics[a] = m
    for key in ("score", "continuous"):
        metrics[key] = paired([r["on"][key] - r["off"][key] for r in rows])
    for key in ("score", "continuous"):
        clean = [
            r
            for r in rows
            if r["task"] not in ("shock-analysis-demand", "shock-analysis-supply")
        ]
        if len(clean) != len(keys):
            metrics[key + ("_28" if profile == "pro" else "_offline")] = {a: mean(r[a][key] for r in clean) for a in ARMS}
    allruns = [r[a] for r in rows for a in ARMS]
    start = min(x["start"] for x in allruns)
    metrics["wall"] = max(x["end"] for x in allruns) - start
    metrics["with_grading"] = max(x["verified"] for x in allruns) - start
    out = root / "report"
    out.mkdir(exist_ok=True)
    agent = (
        read(root / "config.json").get("provider", "codex")
        if (root / "config.json").exists()
        else "codex"
    )
    save(
        out / "results.json",
        dict(agent=agent, skill=skill, selection=freeze, summary=metrics, rows=rows),
    )
    with (out / "pairs.csv").open("w", encoding="utf-8-sig", newline="") as f:
        flat = [
            dict(
                task=r["task"],
                delta=r["on"]["continuous"] - r["off"]["continuous"],
                **{
                    a + "_" + k: json.dumps(v, ensure_ascii=False) if k == "metrics" else v
                    for a in ARMS
                    for k, v in r[a].items()
                    if k != "cases"
                },
            )
            for r in rows
        ]
        writer = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for row in flat for k in row)))
        writer.writeheader()
        writer.writerows(flat)
    if profile in papers.DOMAINS:
        with (out / "topics.csv").open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["专项", "题数", "关闭均分", "开启均分", "题号"])
            topics = freeze["topics"]
            for topic in dict.fromkeys(topics):
                subset = [r for r, tag in zip(rows, topics, strict=True) if tag == topic]
                writer.writerow([topic, len(subset), *[
                    round(mean(r[arm]["continuous"] for r in subset), 3) for arm in ARMS
                ], " | ".join(r["task"] for r in subset)])
    render(
        out,
        rows,
        metrics,
        read(root / "config.json")
        if (root / "config.json").exists()
        else dict(provider="codex", workers=6),
    )
    print(json.dumps(metrics, indent=2))


def local_review(root):
    import review

    out = root / "report"
    result = read(out / "results.json")
    selection = result["selection"]
    labels = dict(zip(selection["chosen"], selection.get("labels", [])))
    links = review.build(root, result["rows"], labels)
    render(out, result["rows"], result["summary"], read(root / "config.json"), links)


def render(out, rows, m, config, links=None):
    profile = config.get("profile", "pro")
    is_rich = profile in papers.LOCAL or profile in papers.DOMAINS
    if profile in papers.SPECIAL:
        title = papers.SPECIAL[profile]["title"]
        explain = "本卷覆盖全部工作类型。" if profile == "all" else "本卷仅测所选工作类型，不能外推到其他工作。"
        if is_rich:
            explain = "本卷仅反映所选任务。新增任务按整题记录通过，连续分取实际检查比例或原评分器奖励。"
        explain += "两组比较整套 Skill 的开关效果。"
    else:
        title = {3: "极速体检", 23: "快速跑分", 30: "专业测评"}[len(rows)]
        explain = {
            3: "这三题用于定位值得复查的任务。单题占三分之一，请勿据此推断全卷涨跌或决定删除 Skill。",
            23: "题目选自 30 题专业卷，仅按本卷 23 题等权计分。成绩不折算为专业卷或全题库得分。",
            30: "本卷包含完整的本地 30 题。",
        }[len(rows)]
    field = any(r["task"] in papers.FIELD_TASKS for r in rows)
    skill = config.get("skill", "")
    if skill:
        explain += f" 开启组整卷指定 {escape(skill)}。读取证据不计分，也不能证明实际应用。"
    else:
        explain += " 开启组由模型自主选择 Skill。"
    recorded = sum(bool(skill_records(row["on"])) for row in rows)
    if config.get("regraded"):
        explain = "离线复判 · 沿用原作答、用量和耗时，未重新调用模型。" + explain

    network = ""
    clean = m.get("continuous_offline") or m.get("continuous_28")
    if clean:
        network = (
            f'<p class="note-line">排除两道依赖联网取数的供需题后，余下 {len(rows) - 2} 题的连续分为'
            f'关闭组 {clean["off"]:.2f} 分，开启组 {clean["on"]:.2f} 分。</p>'
        )

    def fmt_dur(sec):
        if sec is None:
            return "—"
        return f"{sec / 60:.1f} 分钟" if sec >= 60 else f"{sec:.1f} 秒"

    def delta_pill(v):
        if v > 0.0049:
            return f'<span class="dpill good">{v:+.2f}</span>'
        if v < -0.0049:
            return f'<span class="dpill bad">{v:+.2f}</span>'
        return f'<span class="dpill plain">{v:+.2f}</span>'

    def stat(k, fmt):
        return "".join(
            "<td>" + ("—" if m[a][k] is None else format(m[a][k], fmt)) + "</td>"
            for a in ARMS
        )

    c = m["continuous"]
    diff_val = c["delta"]
    if diff_val >= 0.005:
        verdict = f"开启 Skill 后，平均提升 {diff_val:+.2f} 分"
        hero_tone = "var(--positive)"
    elif diff_val <= -0.005:
        verdict = f"开启 Skill 后，平均下降 {diff_val:+.2f} 分"
        hero_tone = "var(--negative)"
    else:
        verdict = f"开启 Skill 后，平均分基本持平（{diff_val:+.2f}）"
        hero_tone = "var(--ink)"

    off_tot, on_tot = m["off"].get("total"), m["on"].get("total")
    if off_tot and on_tot is not None:
        tok_pct = f"{100 * (on_tot / off_tot - 1):+.1f}%"
    else:
        tok_pct = "—"

    agy = config["provider"] == "agy"
    note = "。agy 按客户端原始总量统计，缓存读取单列，无法推算未缓存用量。"
    if (
        not agy
        and m["off"]["uncached_plus_output"]
        and m["on"]["uncached_plus_output"] is not None
    ):
        note = f"，未缓存输入加输出变化 {100 * (m['on']['uncached_plus_output'] / m['off']['uncached_plus_output'] - 1):+.1f}%。"
    elif not agy:
        note = "。"

    # Core vs detail rows for Metrics section (progressive disclosure)
    core_rows = [("逐题等权连续分", "continuous", ".2f")]
    if skill:
        n_assigned = sum(row["on"]["assignment_status"] == "有读取或激活记录" for row in rows)
        assigned_row = f"<tr><td>指定项有记录的题数</td><td>—</td><td>{n_assigned} / {len(rows)}</td></tr>"
    else:
        assigned_row = ""
    if not field:
        core_rows.append(("测试全部通过的题数", "full", "d"))
    core_rows.extend([
        ("累计作答秒数", "seconds", ",.1f"),
        ("总 Token", "total", ",d"),
    ])
    detail_rows = []
    if not field:
        detail_rows.append(("按原题奖励计分", "score", ".2f"))
    detail_rows.extend([
        ("读过 Skill 文件的题数", "reads", "d"),
        ("单题中位秒数", "median_seconds", ".1f"),
        ("客户端报告输入" if agy else "输入（含缓存）", "input_tokens", ",d"),
        ("缓存读取（单列）" if agy else "其中缓存命中", "cached_input_tokens", ",d"),
        ("输出", "output_tokens", ",d"),
        ("未缓存输入 + 输出", "uncached_plus_output", ",d"),
    ])
    core_html = "".join(f"<tr><td>{lbl}</td>{stat(k, fmt)}</tr>" for lbl, k, fmt in core_rows)
    if assigned_row:
        core_html += assigned_row
    detail_html = "".join(f"<tr><td>{lbl}</td>{stat(k, fmt)}</tr>" for lbl, k, fmt in detail_rows)

    # Topics summary table (domain banks only)
    topics_html = ""
    if profile in papers.DOMAINS:
        spec = papers.SPECIAL[profile]
        trows = []
        for tag in dict.fromkeys(spec["topics"]):
            grp = [r for r, topic in zip(rows, spec["topics"], strict=True) if topic == tag]
            off_avg = mean(r["off"]["continuous"] for r in grp)
            on_avg = mean(r["on"]["continuous"] for r in grp)
            trows.append(
                f"<tr><td>{escape(tag)}</td><td>{len(grp)}</td>"
                f"<td>{off_avg:.2f}</td><td>{on_avg:.2f}</td><td>{delta_pill(on_avg - off_avg)}</td></tr>"
            )
        topics_html = (
            '<section class="block"><h2>专项成绩</h2>'
            '<div class="tbl-wrap"><table><thead><tr><th>专项</th><th>题数</th>'
            '<th>关闭</th><th>开启</th><th>分差</th></tr></thead><tbody>'
            + "".join(trows)
            + '</tbody></table></div>'
            '<p class="note-line">按不同任务等权平均。单题成绩仅代表本次交付，未测专项不计零分。</p></section>'
        )

    # Per-task breakdown rows
    tasks_title = "逐题交付分与 Skill 记录" if (field or skill or is_rich) else "逐题成绩与 Skill 记录"
    review_hint = (
        '<p class="note-line">点击「查看明细 →」可并排对照题面、提示词、回复与交付物，明细仅保存在本机。</p>'
        if links else ""
    )
    task_body = []
    for r in sorted(rows, key=lambda item: -abs(item["on"]["continuous"] - item["off"]["continuous"])):
        tname = r["task"]
        link = (links or {}).get(tname, "")
        dval = r["on"]["continuous"] - r["off"]["continuous"]
        direction = "up" if dval > 0.0049 else ("down" if dval < -0.0049 else "tie")
        recs = skill_records(r["on"])
        has_read = "1" if recs else "0"
        if field or skill or is_rich:
            spec = papers.SPECIAL.get(profile, {})
            label = papers.FIELD_TASKS.get(tname, tname)
            if spec.get("labels"):
                label = spec["labels"][spec["chosen"].index(tname)]
            if tname == "field-privacy" and any(r[a]["metrics"].get("最弱帧", 0) < 90 for a in ARMS):
                label += "（可能有漏遮，请复核）"
            detail = r["on"]
            ev_status = escape(detail["assignment_status"])
            reads_txt = escape(", ".join(recs) or "无记录")
            ev_cls = "good" if recs else "plain"
            search_key = escape(f"{label} {tname} {' '.join(recs)}".lower())
            task_body.append(
                f'<tr class="task-row" data-task="{escape(tname)}" data-dir="{direction}" data-read="{has_read}" data-q="{search_key}">'
                f'<td><span class="tname">{escape(label)}</span>{link}</td>'
                f'<td>{r["off"]["continuous"]:.2f}</td>'
                f'<td>{detail["continuous"]:.2f}</td>'
                f'<td>{delta_pill(dval)}</td>'
                f'<td><span class="rbadge {ev_cls}">{ev_status}</span><small class="rsub">{reads_txt}</small></td></tr>'
            )
            metrics_list = [r[a].get("metrics", {}) for a in ARMS]
            for mname in dict.fromkeys(k for grp in metrics_list for k in grp):
                vals = "".join("<td>" + (f"{grp[mname]:.2f}" if mname in grp else "—") + "</td>" for grp in metrics_list)
                task_body.append(
                    f'<tr class="metric" data-parent="{escape(tname)}"><td>　{escape(mname)}</td>{vals}<td></td><td></td></tr>'
                )
        else:
            reads_txt = escape(", ".join(recs) or "无记录")
            ev_cls = "good" if recs else "plain"
            search_key = escape(f"{tname} {' '.join(recs)}".lower())
            task_body.append(
                f'<tr class="task-row" data-task="{escape(tname)}" data-dir="{direction}" data-read="{has_read}" data-q="{search_key}">'
                f'<td><span class="tname">{escape(tname)}</span>{link}</td>'
                f'<td>{r["off"]["passed"]} / {r["off"]["tests"]}</td>'
                f'<td>{r["on"]["passed"]} / {r["on"]["tests"]}</td>'
                f'<td>{delta_pill(dval)}</td>'
                f'<td><span class="rbadge {ev_cls}">{reads_txt}</span></td></tr>'
            )

    # Methodology footer text (computed cleanly instead of slicing HTML)
    if is_rich:
        method_html = (
            "<p>本卷使用第三方原题和本地判分适配。每题等权，连续分按各题测试通过比例或原始质量奖励计算。"
            "工程项目在断网 Linux 运行，仓库任务按补丁回归判分。办公协作仅比较模拟终态，"
            "部分任务增加交付完整性检查。结果只用于同卷对比，不代表官方榜单分数。</p>"
        )
    elif field:
        method_html = (
            f"<p>开启组清单 {rows[0]['on']['skill_count']} 条，关闭组 0 条。"
            "每题等权。视频实战题按实测质量计 0–100 分，其他题按有效测试通过比例计分。子项为诊断值，非简单平均。"
            "遮挡分仅反映测试画面中的文字残留，发布前仍需人工检查。"
            "同卷比较时请核对指定模式和读取证据。</p>"
        )
    else:
        inv_text = (
            f"Antigravity 探针自报开启组 {rows[0]['on']['skill_count']} 条，关闭组 0 条。"
            if config["provider"] == "agy"
            else f"开启组清单 {rows[0]['on']['skill_count']} 条，关闭组 0 条。"
        )
        ctrl_text = (
            "关闭组通过同名禁用条目和读取限制屏蔽 Skill。清单由模型在探针中自报，正式任务检查屏蔽文件和工具事件，无法独立核验每轮完整上下文。"
            if config["provider"] == "agy"
            else "关闭组禁用原生技能入口，无法证明所有文件都不可读。"
        )
        method_html = (
            f"<p>综合卷来自冻结的 30 道 SkillsBench 题。{inv_text} Skill 名称来自文件读取或激活记录。{ctrl_text}</p>"
            "<p>整题奖励遵循各题脚本。连续分先计算每题通过测试的比例，再等权平均乘 100。两组共同跳过的检查不计入分母，单边跳过不算通过。"
            "Windows 本地移植，调整容器路径，两题用 IronCalc 代替 ssconvert。结果仅适用于这套本地试卷，不能当作官方榜单成绩。</p>"
        )

    provider_note = (
        "推理强度按请求设置。DEFAULT 表示使用客户端默认值。缓存明细缺失时按零计。"
        if config["provider"] != "codex" else ""
    )
    theme = (papers.BASE / "assets/theme.css").read_text("utf8")
    on_bar_color = "var(--positive)" if diff_val >= 0.005 else ("var(--negative)" if diff_val <= -0.005 else "var(--ink)")
    bars = (
        f'<span>关闭</span><div class="track"><i style="width:{max(0, min(100, m["off"]["continuous"])):.4f}%;background:#7b8ca4"></i></div><b>{m["off"]["continuous"]:.2f}</b>'
        f'<span>开启</span><div class="track"><i style="width:{max(0, min(100, m["on"]["continuous"])):.4f}%;background:{on_bar_color}"></i></div><b>{m["on"]["continuous"]:.2f}</b>'
    )
    head_meta = f'{title} · {len(rows)} 题 · {escape(config["provider"])} · {escape(rows[0]["on"]["model"])} · {escape(rows[0]["on"]["effort"])}'
    html = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; connect-src 'self'; media-src data:; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>{title} · {len(rows)} 题对照 · 薯大师</title><style>
{theme}
main {{max-width:1120px;margin:auto;padding:0 32px 60px}}
.meta-line {{font-size:13.5px;color:var(--muted);background:var(--wash);padding:5px 12px;border-radius:999px}}
header a {{color:var(--accent);padding:8px 0;font-size:14px}}
.hero {{padding:28px 34px 24px}}
.hero-top {{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,1fr);gap:20px 36px;align-items:center}}
.hero h1 {{font-size:24px;font-weight:800;color:var(--ink);line-height:1.3}}
.hero-delta {{font:800 52px/1.12 var(--digits);letter-spacing:-1.2px;margin:8px 0 10px;color:{hero_tone}}}
.pills {{display:flex;flex-wrap:wrap;gap:8px}}
.dpill,.rbadge {{display:inline-block;font-size:12.5px;font-weight:700;padding:3px 10px;border-radius:999px;white-space:nowrap}}
.good {{background:#e2f6ee;color:var(--positive)}}
.bad {{background:#fdece9;color:var(--negative)}}
.plain {{background:var(--wash);color:var(--muted)}}
.compare {{display:grid;grid-template-columns:auto 1fr auto;align-items:center;gap:12px 14px}}
.compare span {{font-size:14px;font-weight:600;color:var(--muted)}}
.compare b {{font:700 20px/1 var(--digits);color:var(--ink)}}
.track {{background:#e7e0d3;border-radius:999px;overflow:hidden;height:14px}}
.track i {{display:block;height:14px;border-radius:999px}}
.kpi-row {{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin-top:20px;padding-top:18px;border-top:1px solid #eadcc0}}
.kpi {{background:var(--paper);border:1px solid #eadcc0;border-radius:12px;padding:12px 15px}}
.kpi small {{display:block;font-size:12.5px;color:var(--muted)}}
.kpi b {{display:block;font-size:18px;font-weight:700;color:var(--ink);margin-top:2px;font-family:var(--digits)}}
.kpi span {{display:block;font-size:12.5px;color:var(--muted);margin-top:2px}}
.note-line {{font-size:13.5px;color:var(--muted);margin:10px 0 0;line-height:1.65}}
.block {{margin-top:28px}}
h2 {{font-size:20px;font-weight:700;margin:0 0 12px;scroll-margin-top:16px}}
.toolbar {{display:flex;align-items:center;flex-wrap:wrap;gap:10px 12px;margin-bottom:12px}}
#task-q {{flex:1;min-width:200px;max-width:340px;font:inherit;min-height:38px;padding:6px 12px 6px 36px;border:1px solid var(--border);border-radius:10px;background:var(--paper) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%2350617a' stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M10 3a7 7 0 1 0 0 14 7 7 0 1 0 0-14ZM15 15l6 6'/%3E%3C/svg%3E") no-repeat 11px center/15px;color:var(--ink)}}
.qfilters {{display:flex;flex-wrap:wrap;gap:6px}}
.qfilters button {{font:inherit;font-size:13px;font-weight:600;min-height:34px;padding:4px 13px;border-radius:999px;border:1px solid var(--line);background:var(--paper);color:var(--muted);cursor:pointer}}
.qfilters button.on {{background:var(--ink);color:var(--paper);border-color:var(--ink)}}
.tbl-wrap {{overflow:auto;border:1px solid var(--line);border-radius:14px;background:var(--paper)}}
table {{border-collapse:collapse;width:100%;font-size:14.5px}}
th,td {{padding:12px 16px;text-align:right;overflow-wrap:anywhere;vertical-align:middle}}
th {{color:var(--muted);font-size:13px;font-weight:600;background:var(--wash);white-space:nowrap}}
td {{border-top:1px solid var(--line)}}
td:not(:first-child):not(:last-child) {{font-family:var(--digits);white-space:nowrap}}
:is(th,td):first-child {{text-align:left}}
.tbl-wrap.tasks :is(th,td):last-child {{text-align:left;min-width:150px}}
.tname {{font-weight:600;color:var(--ink)}}
.rsub {{display:block;font-size:12.5px;color:var(--muted);margin-top:2px}}
tr.metric td {{background:var(--wash);font-size:13px;color:var(--muted);padding-block:6px}}
tr.task-row:hover td {{background:var(--wash)}}
tr:has(:target) td {{background:var(--sand)}}
details.more-metrics {{margin-top:12px;border:1px solid var(--line);border-radius:12px;padding:0 16px;background:var(--paper)}}
details.more-metrics>summary {{font-size:14px;font-weight:600;color:var(--accent);padding:12px 0;min-height:42px}}
details.more-metrics .tbl-wrap {{margin-bottom:12px;border:none;border-top:1px solid var(--line);border-radius:0}}
details.more-metrics p {{font-size:13px;color:var(--muted);margin:0 0 12px;line-height:1.65}}
#exports {{display:flex;flex-wrap:wrap;gap:10px;margin-top:28px;padding-top:18px;border-top:1px solid var(--line)}}
#exports a {{display:inline-flex;align-items:center;padding:8px 15px;border-radius:999px;border:1px solid var(--border);background:var(--paper);color:var(--ink);font-size:13.5px;font-weight:600}}
#exports a:hover {{border-color:var(--accent);background:var(--wash);text-decoration:none}}
#exports a.primary-link {{background:var(--ink);color:var(--paper);border-color:var(--ink)}}
#exports a.primary-link:hover {{background:var(--accent)}}
footer {{margin-top:18px;padding-top:8px;border-top:1px solid var(--line);font-size:13.5px}}
footer p {{margin:6px 0;line-height:1.65}}
[hidden] {{display:none!important}}
@media(max-width:760px){{
 main {{padding:0 14px 40px}}
 .meta-line {{order:3;width:100%;border-radius:10px}}
 .hero {{padding:20px 18px 18px}}
 .hero-top {{grid-template-columns:1fr;gap:16px}}
 .hero h1 {{font-size:20px}}
 .hero-delta {{font-size:40px}}
 .kpi-row {{grid-template-columns:1fr;gap:8px}}
 #task-q {{max-width:none;width:100%;font-size:16px}}
 th,td {{padding:10px 8px;font-size:13.5px}}
 .tbl-wrap.tasks table,.tbl-wrap.tasks thead,.tbl-wrap.tasks tbody {{display:block}}
 .tbl-wrap.tasks thead tr {{display:none}}
 .tbl-wrap.tasks tr.task-row {{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;padding:12px}}
 .tbl-wrap.tasks tr.task-row td {{border:none;padding:0;text-align:left}}
 .tbl-wrap.tasks tr.task-row td:first-child,.tbl-wrap.tasks tr.task-row td:last-child {{grid-column:1/-1}}
 .tbl-wrap.tasks tr.task-row td:nth-child(2)::before {{content:"关闭 ";color:var(--muted);font-size:12px}}
 .tbl-wrap.tasks tr.task-row td:nth-child(3)::before {{content:"开启 ";color:var(--muted);font-size:12px}}
 .tbl-wrap.tasks tr.task-row td:nth-child(4)::before {{content:"分差 ";color:var(--muted);font-size:12px}}
 .tbl-wrap.tasks tr.metric {{display:grid;grid-template-columns:1.4fr 1fr 1fr;padding:6px 12px}}
 .tbl-wrap.tasks tr.metric td {{border:none;padding:2px 0;text-align:left}}
 .tbl-wrap.tasks tr.metric td:nth-child(n+4) {{display:none}}
}}
</style>
<main>
<header><b class="brand">薯大师</b><span class="meta-line">{head_meta}</span><nav class="row"><a href="#tasks">逐题成绩</a><a href="#metrics">成绩与用量</a><a href="#exports">导出</a></nav></header>
<section class="band hero">
 <div class="hero-top">
  <div>
   <h1>{verdict}</h1>
   <div class="hero-delta">{diff_val:+.2f}</div>
   <div class="pills"><span class="dpill good">{c["win"]} 题上升</span><span class="dpill {"bad" if c["loss"] else "plain"}">{c["loss"]} 题下降</span><span class="dpill plain">{c["tie"]} 题持平</span></div>
  </div>
  <div class="compare">{bars}</div>
 </div>
 <div class="kpi-row">
  <div class="kpi"><small>关闭 → 开启均分</small><b>{m["off"]["continuous"]:.2f} → {m["on"]["continuous"]:.2f}</b><span>每题等权连续分（0–100）</span></div>
  <div class="kpi"><small>Token 变化与总耗时</small><b>{tok_pct}</b><span>关闭 {fmt_dur(m["off"]["seconds"])} · 开启 {fmt_dur(m["on"]["seconds"])}</span></div>
  <div class="kpi"><small>Skill 读取或激活</small><b>{recorded} / {len(rows)} 题</b><span>无记录题仍参与配对，不可归因到单个 Skill</span></div>
 </div>
</section>
<p class="note-line">{explain}</p>{network}
{topics_html}
<section class="block">
 <h2 id="tasks">{tasks_title}</h2>
 {review_hint}
 <div class="toolbar">
  <input type="search" id="task-q" placeholder="搜索题名或 Skill" aria-label="搜索题名或 Skill">
  <div class="qfilters" id="task-filters" role="group" aria-label="筛选题目">
   <button type="button" data-f="all" class="on">全部</button>
   <button type="button" data-f="up">上升</button>
   <button type="button" data-f="down">下降</button>
   <button type="button" data-f="read">有读取记录</button>
  </div>
 </div>
 <div class="tbl-wrap tasks"><table><thead><tr><th>按分差绝对值排序</th><th>关闭</th><th>开启</th><th>连续分差</th><th>读取或注入记录</th></tr></thead><tbody>{"".join(task_body)}</tbody></table></div>
</section>
<section class="block">
 <h2 id="metrics">成绩与用量</h2>
 <div class="tbl-wrap"><table><thead><tr><th>同一套试题</th><th>关闭</th><th>开启</th></tr></thead><tbody>{core_html}</tbody></table></div>
 <details class="more-metrics"><summary>展开完整 Token 与耗时明细</summary>
  <div class="tbl-wrap"><table><tbody>{detail_html}</tbody></table></div>
  <p>两组交错运行，最多 {config["workers"]} 路并发。首次启动到最后交卷 {m["wall"] / 60:.1f} 分钟，到判分结束 {m["with_grading"] / 60:.1f} 分钟。Token 取自正式会话，未计准备与探针。缓存量不能直接换算为账单。{provider_note}</p>
  <p>每题等权。开启后总 Token 变化 {tok_pct}{note} 分差按未舍入成绩计算再保留两位小数；每组每题只跑一次，双侧符号检验 p = {c["sign_p"]:.3f}，仅作方向参考。</p>
 </details>
</section>
<nav id="exports" aria-label="导出报告">
 <a class="primary-link" href="share.png">查看一图流 (share.png)</a>
 <a href="pairs.csv">下载逐题 CSV</a>
 <a href="selection.csv">选题指标 CSV</a>
 <a href="results.json">查看测试明细 JSON</a>
</nav>
<footer><details><summary>如何解读与统计说明</summary>{method_html}</details></footer>
</main>
<script>
const qInput=document.getElementById('task-q'),fBox=document.getElementById('task-filters')
let curFilter='all'
function filterTasks(){{
 const q=(qInput.value||'').trim().toLowerCase()
 const visible=new Set()
 for(const tr of document.querySelectorAll('tr.task-row')){{
  const okF=curFilter==='all'||(curFilter==='up'&&tr.dataset.dir==='up')||(curFilter==='down'&&tr.dataset.dir==='down')||(curFilter==='read'&&tr.dataset.read==='1')
  const okQ=!q||(tr.dataset.q||'').includes(q)
  tr.hidden=!(okF&&okQ)
  if(!tr.hidden)visible.add(tr.dataset.task)
 }}
 for(const mr of document.querySelectorAll('tr.metric')){{
  mr.hidden=!visible.has(mr.dataset.parent)
 }}
}}
qInput.oninput=filterTasks
for(const b of fBox.querySelectorAll('button')){{
 b.onclick=()=>{{curFilter=b.dataset.f;for(const x of fBox.querySelectorAll('button'))x.classList.toggle('on',x===b);filterTasks()}}
}}
</script></html>"""
    (out / "index.html").write_text(html, encoding="utf8")


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
