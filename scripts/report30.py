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
        if "metrics" not in item:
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
    if profile in papers.SPECIAL:
        title = papers.SPECIAL[profile]["title"]
        explain = "本卷覆盖全部工作类型。" if profile == "all" else "本卷仅测所选工作类型，不能外推到其他工作。"
        explain += "两组比较整套 Skill 的开关效果。"
    else:
        title = {3: "极速体检", 23: "快速跑分", 30: "专业测评"}[len(rows)]
        explain = {
            3: "这三题用于定位值得复查的任务。单题占三分之一，请勿据此推断全卷涨跌或决定删除 Skill。",
            23: "本卷保留全部七个领域，按 23 题实测等权计算。分数不会换算为 30 题成绩。",
            30: "本卷包含完整的本地 30 题。",
        }[len(rows)]
    field = any(r["task"] in papers.FIELD_TASKS for r in rows)
    skill = config.get("skill", "")
    if skill:
        explain += f" 开启组整卷指定 {escape(skill)}。读取证据不计分，也不能证明实际应用。"
    else:
        explain += " 开启组由模型自主选择 Skill。"
    recorded = sum(bool(skill_records(row["on"])) for row in rows)
    explain += (f" 开启组 {recorded}/{len(rows)} 题有读取或注入记录。"
                "无记录的题仍参与配对，分差不能归因于某个 Skill。")
    if config.get("regraded"):
        explain = "离线复判 · 沿用原作答、用量和耗时，未重新调用模型。" + explain
    network = ""
    if "continuous_offline" in m:
        clean = m["continuous_offline"]
        network = f"排除两道联网供需题后，关闭组 {clean['off']:.2f} 分，开启组 {clean['on']:.2f} 分。"
    elif profile == "pro":
        network = f"两道供需冲击题依赖联网取数。排除它们后，连续分从 {m['continuous_28']['off']:.2f} 变为 {m['continuous_28']['on']:.2f}。"

    def delta(v):
        color = "var(--positive)" if v > 0 else "var(--negative)" if v < 0 else "var(--muted)"
        return f'<strong style="color:{color}">{v:+.2f}</strong>'

    def stat(k, fmt):
        return "".join(
            "<td>" + ("—" if m[a][k] is None else format(m[a][k], fmt)) + "</td>"
            for a in ARMS
        )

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
    c = m["continuous"]
    html = f"""<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · {len(rows)} 题实测 · 薯大师</title><style>
:root {{
  color-scheme:light;
  --paper:#f4f7fb; --surface:#fff; --ink:#11203b; --muted:#50617a;
  --navy:#101f41; --accent:#204ac1; --hover:#17378f; --focus:#2258d4;
  --tint:#eaf1ff; --wash:#f4f7fc; --line:#d9e2ef; --border:#7b8ba3;
  --gold:#ffca50; --amber:#945000; --sand:#fff4db; --negative:#b42318;
  --positive:#007054; --success:#e0f6ed; --shade:#10204118; --scrim:#0c173aa8;
  --shadow:0 2px 5px #152c5708;
  --face:"Fira Sans","Segoe UI","Microsoft YaHei UI","Microsoft YaHei",system-ui,sans-serif;
  --digits:"Fira Code",Consolas,monospace;
}}
* {{box-sizing:border-box}}
html,body {{overflow-x:clip}}
body {{margin:0;background:var(--paper);color:var(--ink);font:16px/1.6 var(--face);font-variant-numeric:tabular-nums}}
h1,h2,h3,p {{margin:0}}
h1,h2,h3 {{min-width:0;overflow-wrap:break-word;text-wrap:balance;line-height:1.35;font-weight:700}}
h1 {{font-size:28px}}
h2 {{font-size:22px}}
h3 {{font-size:18px}}
p {{text-wrap:pretty;overflow-wrap:anywhere;color:var(--muted)}}
a {{color:var(--accent);font-weight:600;text-underline-offset:4px}}
a:hover {{color:var(--hover);text-decoration-thickness:2px}}
:focus-visible {{outline:3px solid var(--focus);outline-offset:3px}}
a:active {{color:var(--navy)}}

header {{
  background:var(--navy);color:var(--surface);box-shadow:0 0 0 100vmax var(--navy);
  clip-path:inset(0 -100vmax);padding:12px 0
}}
header :focus-visible {{outline-color:var(--gold)}}
@media(prefers-reduced-motion:no-preference){{
  button,a,input,select,summary,td {{transition:background-color .16s,color .16s,border-color .16s}}
}}

body {{max-width:1064px;padding:0 32px 56px;margin:auto}}
header {{font-size:14px;overflow-wrap:anywhere;padding-block:20px;border-bottom:3px solid var(--gold)}}
h1 {{margin:28px 0 16px}}
h1 strong {{display:inline-block;font:700 36px/1.3 var(--digits);vertical-align:middle}}
h2 {{margin:32px 0 16px}}
p {{margin:8px 0;line-height:1.8}}
section {{margin:20px 0;overflow:auto;border:1px solid var(--line);border-radius:12px;background:var(--surface);box-shadow:var(--shadow)}}
table {{border-collapse:collapse;width:100%;font-size:15px}}
th,td {{padding:12px 18px;text-align:right;overflow-wrap:anywhere}}
th {{color:var(--muted);font-size:14px;font-weight:600;background:var(--wash)}}
td {{border-top:1px solid var(--line)}}
td:not(:first-child) {{font-family:var(--digits)}}
:is(th,td):first-child {{text-align:left}}
section:first-of-type tbody tr:first-child td {{background:var(--tint);color:var(--hover);font-size:18px;font-weight:700}}
section:last-of-type :is(th,td):last-child {{text-align:left;font-family:var(--face)}}
section:last-of-type :is(td,th):nth-child(n+2):nth-child(-n+4) {{white-space:nowrap}}
tr:hover td {{background:var(--wash)}}
p:last-child {{margin-top:24px;display:flex;flex-wrap:wrap;gap:8px 24px;border-top:1px solid var(--line);padding-top:16px}}
a {{padding:8px 0}}
@media(max-width:740px){{
 body {{padding:0 12px 36px}}
 h1 {{font-size:22px}}
 h1 strong {{font-size:28px}}
 th,td {{padding:10px 6px;font-size:14px}}
 section:first-of-type table {{table-layout:fixed}}
 section:first-of-type th:first-child {{width:39%}}
 section:first-of-type td {{font-size:13px}}
 section:first-of-type tbody tr:first-child td {{font-size:15px}}
 section:last-of-type table,section:last-of-type :is(thead,tbody) {{display:block}}
 section:last-of-type tr {{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));padding:8px 12px;border-bottom:1px solid var(--line)}}
 section:last-of-type thead tr {{background:var(--wash)}}
 section:last-of-type :is(th,td) {{padding:4px;border:none;text-align:left}}
 section:last-of-type :is(th,td):is(:first-child,:last-child) {{grid-column:1/-1}}
 section:last-of-type td:first-child {{font-weight:600}}
 section:last-of-type :is(th,td):last-child {{color:var(--muted);font-size:13px}}
}}
</style><header>薯大师　/　{escape(config["provider"])}　/　{title}　·　{len(rows)} 道配对题　·　{escape(rows[0]["on"]["model"])}　·　{escape(rows[0]["on"]["effort"])}</header>
<h1>本卷开启 Skill 后，连续分变化 {delta(c["delta"])} 分</h1>
<p>{explain}</p><p>逐题看，{c["win"]} 题上升，{c["loss"]} 题下降，{c["tie"]} 题持平。每组每题只跑一次。双侧符号检验 p = {c["sign_p"]:.3f}，仅作方向参考。</p>
<section><table><thead><tr><th>同一套试题</th><th>关闭</th><th>开启</th></tr></thead>"""
    for label, key, fmt in [
        ("逐题等权连续分", "continuous", ".2f"),
        ("按原题奖励计分", "score", ".2f"),
        ("测试全部通过的题数", "full", "d"),
        ("读过 Skill 文件的题数", "reads", "d"),
        ("累计作答秒数", "seconds", ",.1f"),
        ("单题中位秒数", "median_seconds", ".1f"),
        ("总 Token", "total", ",d"),
        ("客户端报告输入" if agy else "输入（含缓存）", "input_tokens", ",d"),
        ("缓存读取（单列）" if agy else "其中缓存命中", "cached_input_tokens", ",d"),
        ("输出", "output_tokens", ",d"),
        ("未缓存输入 + 输出", "uncached_plus_output", ",d"),
    ]:
        if skill and key == "score":
            n = sum(row["on"]["assignment_status"] == "有读取或激活记录" for row in rows)
            html += f"<tr><td>指定项有记录的题数</td><td>—</td><td>{n} / {len(rows)}</td></tr>"
        if field and key in ("full", "score"):
            continue
        html += f"<tr><td>{label}</td>{stat(key, fmt)}</tr>"
    html += f"""</table></section><p>两组交错运行，最多 {config["workers"]} 路并发。首次启动到最后交卷 {m["wall"] / 60:.1f} 分钟，到判分结束 {m["with_grading"] / 60:.1f} 分钟。Token 取自正式会话，未计准备与探针。缓存量不能直接换算为账单。{"推理强度按请求设置。DEFAULT 表示使用客户端默认值。缓存明细缺失时按零计。" if config["provider"] != "codex" else ""}</p>
<p>每题等权。开启后总 Token 变化 {100 * (m["on"]["total"] / m["off"]["total"] - 1):+.1f}%{note}</p><h2>逐题测试通过数</h2><section><table><thead><tr><th>按分差绝对值排序</th><th>关闭</th><th>开启</th><th>连续分差</th><th>读取或注入记录</th></tr></thead>"""
    if field or skill:
        html = html.replace("逐题测试通过数", "逐题交付分与 Skill 记录")
    for r in sorted(
        rows, key=lambda r: -abs(r["on"]["continuous"] - r["off"]["continuous"])
    ):
        link = (links or {}).get(r["task"], "")
        if field or skill:
            spec = papers.SPECIAL.get(profile, {})
            label = papers.FIELD_TASKS.get(r["task"], r["task"])
            if spec.get("labels"):
                label = spec["labels"][spec["chosen"].index(r["task"])]
            detail = r["on"]
            evidence = escape(detail["assignment_status"])
            reads = escape(", ".join(skill_records(detail)) or "无记录")
            if r["task"] == "field-privacy" and any(
                r[a]["metrics"].get("最弱帧", 0) < 90 for a in ARMS
            ):
                label += "（可能有漏遮，请复核）"
            diff = delta(detail["continuous"] - r["off"]["continuous"])
            html += (f"<tr><td>{escape(label)}{link}</td><td>{r['off']['continuous']:.2f}</td>"
                     f"<td>{detail['continuous']:.2f}</td><td>{diff}</td>"
                     f"<td>{evidence}<br>读取或注入 {reads}</td></tr>")
            metrics = [r[a].get("metrics", {}) for a in ARMS]
            for name in dict.fromkeys(k for group in metrics for k in group):
                values = "".join("<td>" + (f"{m[name]:.2f}" if name in m else "—") + "</td>" for m in metrics)
                html += f"<tr><td>　{escape(name)}</td>{values}<td></td><td></td></tr>"
            continue
        html += (
            f"<tr><td>{escape(r['task'])}{link}</td>"
            + "".join(f"<td>{r[a]['passed']} / {r[a]['tests']}</td>" for a in ARMS)
            + f"<td>{delta(r['on']['continuous'] - r['off']['continuous'])}</td><td>{escape(', '.join(skill_records(r['on'])) or '无记录')}</td></tr>"
        )
    html += f"""</table></section><h2>如何解读</h2>
<p>综合卷来自冻结的 30 道 SkillsBench 题。开启组清单 {rows[0]["on"]["skill_count"]} 条，关闭组 0 条。Skill 名称来自文件读取或激活记录。关闭组禁用原生技能入口，无法证明所有文件都不可读。</p>
<p>整题奖励遵循各题脚本。连续分先计算每题通过测试的比例，再等权平均乘 100。两组共同跳过的检查不计入分母，单边跳过不算通过。Windows 本地移植，调整容器路径，两题用 IronCalc 代替 ssconvert。{network}结果仅适用于这套本地试卷，不能当作官方榜单成绩。</p>
<p><a href="share.png">查看一图流</a>　<a href="pairs.csv">下载逐题 CSV</a>　<a href="selection.csv">选题指标 CSV</a>　<a href="results.json">查看测试明细 JSON</a></p></html>"""
    if field:
        start = html.index("<p>综合卷来自冻结")
        end = html.index('<p><a href="share.png">', start)
        html = html[:start] + (
            f"<p>开启组清单 {rows[0]['on']['skill_count']} 条，关闭组 0 条。"
            "每题等权。视频实战题按实测质量计 0–100 分，其他题按有效测试通过比例计分。子项为诊断值，非简单平均。"
            "遮挡分仅反映测试画面中的文字残留，发布前仍需人工检查。"
            "同卷比较时请核对指定模式和读取证据。</p>"
        ) + html[end:]
    if config["provider"] == "agy":
        html = html.replace("开启组清单", "Antigravity 探针自报开启组").replace(
            "关闭组禁用原生技能入口，无法证明所有文件都不可读。",
            "关闭组通过同名禁用条目和读取限制屏蔽 Skill。清单由模型在探针中自报，正式任务检查屏蔽文件和工具事件，无法独立核验每轮完整上下文。",
        )
    if links:
        html = html.replace("</h1>", '</h1><p>点击逐题成绩中的「查看明细」对照题目、提示词、回复和交付物。明细仅保存在本机，不随回传包分享。</p>', 1)
    (out / "index.html").write_text(html, encoding="utf8")


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
