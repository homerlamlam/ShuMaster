"""Render the integrated offline dashboard without embedding local prompts or results."""
import csv
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
d = BASE / "research"


def tab(f):
    with (d / f).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def render():
    from blind_domains import candidates
    manual = {t["source_id"]: t["id"] for t in candidates()}
    topics = tab("progress.csv")
    integrated = tab("integrated.csv")
    current = json.loads((BASE/"method/domains.json").read_bytes())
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
    for a in topics:
        a["已接入"] = n = int(a["可测"])
        a["现状"] = "已达三题" if n>=3 else ("未满三题" if n else "暂无自动评分")
        a["说明"] = f"另有 {a['单独盲评']} 道可独立盲评。"+"单题分仅代表本次交付。盲评、暂停及待复核题目不自动计分。"
        a["items"] = []
        for t in integrated:
            if t["编号"] != a["编号"]:
                continue
            key = t["运行编号"]
            forms = [f for f, keys in current["forms"].items() if key in keys]
            a["items"].append(dict(t,类型="任务",题库=t["题号"].partition(":")[0],状态="已接入",
                                   薯大师卷号=" / ".join(forms),优先查看="是" if any(not f.endswith("-all") for f in forms) else "",
                                   评分依据=a["判分目标"],注意事项=t["验收"]+"。查看原题及本机接入说明了解适用范围。"))
        for r in extra:
            if r["编号"] == a["编号"]:
                row = dict(r)
                row.update(优先查看="",运行编号=manual.get(r["题号"],""),薯大师卷号="独立盲评",考查能力=a["判分目标"],评分依据="暂不计入自动成绩",
                           选题理由=row.get("注意事项") or "保留原始候选，待复核后再决定。")
                a["items"].append(row)
        for row in a["items"]:
            row["题面或任务说明"]="此页保留来源索引，不含本地题面和参考答案。请按题号查找原件。"
        a["已有记录"]=len(a["items"])
    measured=sum(a["已接入"]>0 for a in topics)
    enough=sum(a["已接入"]>=3 for a in topics)
    s=(d/"workspace/题库说明/逐题验收/bank68.html").read_text("utf-8-sig")
    s=s[:s.index("<header>")]+f"""<header><div><strong>8 个领域</strong>68 个专项</div>
    <div><strong>{measured} 个专项</strong>{len(integrated)} 道已接入题</div>
    <div><strong>{enough} 个专项</strong>至少 3 道可评分题</div>
    <div><strong>{68-measured} 个专项</strong>暂无自动分</div></header>
    <a href="progress.csv">覆盖进度</a>　<a href="integrated.csv">已接入题目</a>　<a href="INTEGRATION.md">运行说明</a>
    <p>分项试测每项最多取 3 题。全量卷包含同类任务的大批样本，运行前请核对题数和预计额度。仅导入报告不发起模型调用。</p>
    """+s[s.index("<details><summary>导入"):]
    s=s.replace("初版 01","八领域整合版").replace("专项题库初版","专项题库整合版")
    s=s.replace('<button id=demo>查看此前两轮</button>','').replace("const demo=/*DEMO*/;","")
    s=s[:s.index("$('demo').onclick")]+s[s.index("$('files').onchange"):]
    s=s[:s.index('　<a href="'+chr(39)+'+esc(s.专项文件)')]+s[s.index("<p>'+esc(s.判分目标)"):]
    s=s.replace("/*DATA*/",json.dumps(topics,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c"))
    (d/"domains.html").write_text(s,encoding="utf8")


if __name__ == "__main__":
    render()
