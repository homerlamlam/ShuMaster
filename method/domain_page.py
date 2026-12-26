"""Render the integrated offline dashboard without embedding local prompts or results."""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
d = BASE / "research"


def tab(f):
    with (d / f).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def integrated_topics():
    if __package__:
        from .blind_domains import candidates
    else:
        from blind_domains import candidates
    manual = {t["source_id"]: t["id"] for t in candidates()}
    topics = tab("progress.csv")
    integrated = tab("integrated.csv")
    current = json.loads((BASE/"method/domains.json").read_bytes())
    by_task = defaultdict(list)
    for form, tasks in current["forms"].items():
        for task in tasks:
            by_task[task].append(form)
    known = {t["题号"] for t in integrated}
    old = [t for t in tab("catalog.csv") if t["题号"] not in known]
    extra = []
    for f in sorted((d/"domains").glob("*/tasks.json")):
        for r in json.loads(f.read_bytes()):
            if r["source_id"] in known:
                continue
            extra.append(dict(编号=r["topic"],题号=r["source_id"],题目=r["title"],状态="可盲评" if r["source_id"] in manual else "需盲评" if r["status"]=="review" else "待复核",
                              来源=r["source_url"],类型="候选",题库=r["source_id"].partition(":")[0],
                              注意事项=str(r.get("reason") or "见领域交接记录")))
    special = {t["题号"] for t in extra}
    for r in old:
        if r["题号"] not in special:
            extra.append(dict(r,题目=r["题号"]))
    assignments, others = by_topic(integrated), by_topic(extra)
    for a in topics:
        a["已接入"] = n = int(a["可测"])
        a["现状"] = "已达三题" if n>=3 else ("未满三题" if n else "暂无自动评分")
        a["说明"] = f"另有 {a['单独盲评']} 道可独立盲评。"+"单题分仅代表本次交付。盲评、暂停及待复核题目不自动计分。"
        a["items"] = []
        for t in assignments[a["编号"]]:
            forms = by_task[t["运行编号"]]
            a["items"].append(dict(t,类型="任务",题库=t["题号"].partition(":")[0],状态="已接入",
                                   薯大师卷号=" / ".join(forms),优先查看="是" if any(not f.endswith("-all") for f in forms) else "",
                                   评分依据=a["判分目标"],注意事项=t["验收"]+"。查看原题及本机接入说明了解适用范围。"))
        for r in others[a["编号"]]:
            row = dict(r)
            row.update(优先查看="",运行编号=manual.get(r["题号"],""),薯大师卷号="独立盲评",考查能力=a["判分目标"],评分依据="暂不计入自动成绩",
                           选题理由=row.get("注意事项") or "保留原始候选，待复核后再决定。")
            a["items"].append(row)
        for row in a["items"]:
            row["题面或任务说明"]="此页保留来源索引，不含本地题面和参考答案。请按题号查找原件。"
        a["已有记录"]=len(a["items"])
    return topics


def by_topic(records):
    result = defaultdict(list)
    for item in records:
        result[item["编号"]].append(item)
    return result


def initial_topics():
    """Keep the original 42-task public snapshot independent of the newer bank."""
    topics = tab("coverage.csv")
    records = by_topic(tab("catalog.csv"))
    for topic in topics:
        topic["已接入"] = int(topic["已接入"])
        items = records[topic["编号"]]
        for item in items:
            item.update(
                题目=item["题号"], 考查能力=topic["判分目标"], 评分依据=topic["说明"],
                选题理由="详见原题和本地核验档案", 注意事项="公开版仅提供来源及状态。",
                题面或任务说明="请按原题号到来源页面核对具体题面。",
            )
        if topic["编号"] == "SEC-03" and not items:
            items.append(dict(
                题目="仅有非商业研究索引", 题号="PIIMark", 状态="仅限研究", 类型="研究",
                优先查看="是", 题库="PIIMark", 考查能力=topic["判分目标"], 评分依据=topic["说明"],
                题面或任务说明="研究样本不随公开仓库分发。",
            ))
        topic["items"] = items
    return topics


def compact(topic):
    """Store repeated strings once per topic. Missing fields stay missing."""
    rows = topic["items"]
    if len(rows) < 2:
        return dict(topic)
    defaults = {}
    for key in rows[0]:
        if not all(key in row for row in rows):
            continue
        value, n = Counter(row[key] for row in rows).most_common(1)[0]
        if n > len(rows) // 2:
            defaults[key] = value
    return dict(topic, defaults=defaults, items=[
        {k: v for k, v in row.items() if k not in defaults or defaults[k] != v}
        for row in rows
    ])


def pack(topics):
    """Deduplicate repeated CSV strings. Numeric indices occur only inside item values."""
    bank = [compact(topic) for topic in topics]
    counts = Counter(v for topic in bank for row in topic["items"] for v in row.values())
    repeated = {v: i for i, v in enumerate(v for v, n in counts.items() if n > 1 and len(v) > 5)}
    for topic in bank:
        records = []
        for item in topic["items"]:
            if not all(isinstance(v, str) for v in item.values()):
                raise TypeError("Expected string catalog fields")
            records.append({k: repeated.get(v, v) for k, v in item.items()})
        topic["items"] = records
    return {"topics": bank, "strings": list(repeated)}


def page(topics, initial=False):
    assets = BASE / "assets"
    links = (
        [("coverage.csv", "专项总表"), ("catalog.csv", "来源索引"), ("HANDOFF.md", "开发交接")]
        if initial else
        [("progress.csv", "覆盖进度"), ("integrated.csv", "已接入题目"), ("INTEGRATION.md", "运行说明")]
    )
    measured = sum(t["已接入"] > 0 for t in topics)
    records = sum(t["已接入"] for t in topics)
    enough = sum(t["已接入"] >= 3 for t in topics)
    data = json.dumps(pack(topics), ensure_ascii=False, separators=(",", ":"))
    return (assets / "library.html").read_text("utf8").format(
        theme=(assets / "theme.css").read_text("utf8"),
        style=(assets / "library.css").read_text("utf8"),
        script=(assets / "library.js").read_text("utf8"),
        icons=(assets / "icons.html").read_text("utf8"),
        version="初版快照" if initial else "八领域整合版",
        description=("37 道已完成两轮实测，其中 3 道暂停。原件与历史报告仅留在本机。" if initial else
                     "分项试测每项最多 3 题。全量卷包含同类样本，使用前请核对题数与预计额度。"),
        topics=len(topics), measured=measured, available=records, enough=enough, partial=measured - enough,
        domains=len({t["领域"] for t in topics}), ungraded=len(topics) - measured,
        links="".join(f'<a href="{file}">{label}</a>' for file, label in links),
        data=data.replace("<", "\\u003c").replace(">", "\\u003e"),
    )


def render():
    for name, topics in (("domains", integrated_topics()), ("index", initial_topics())):
        html = page(topics, initial=name == "index")
        (d / (name + ".html")).write_text(html, encoding="utf8", newline="\n")


if __name__ == "__main__":
    render()
