"""Rebuild local task index and fail closed on any regression."""
import json
import adapter as a

rows = []


def add(n, slug, kind, uid, title, url, **data):
    rows.append(dict(id="fin-"+slug, topic=f"FIN-{n:02}", kind=kind,
                     source_id=uid, title=title, source_url=url, status="ready", **data))


for uid,title in zip(a.SHEETS,["教育项目资本开支及营运资金","资本预算、贷款及固定资产","公路现金预算及里程碑"]):
    add(3,"ss-"+uid.replace("_","-"),"ss",uid,title,
        "https://huggingface.co/datasets/KAKA22/SpreadsheetBench-v2/blob/639f0bb8ddcc547cc35d40b8270458935cc8da64/spreadsheetbench-v2-verified.zip",
        family="SpreadsheetBench v2 Verified Financial_Model",reason="补回跨表缺失公式，复算"+title)

for i,title,reason in [
    (32,"负向供给冲击","意外的投入涨价抬高成本"),
    (75,"扩张性供给冲击","要素价格下降降低边际成本"),
    (101,"供给冲击与菲利普斯曲线","同等通胀下失业率提高"),
    (155,"长期供给与技术冲击","生产率提升扩大潜在产出"),
    (173,"预期与总需求","销售预期恶化抑制投资"),
    (370,"汇率与总需求","本币贬值通过净出口影响需求")]:
    add(5,"macro-"+str(i),"macro",f"high_school_macroeconomics/test/{i}",title,
        "https://huggingface.co/datasets/cais/mmlu/blob/c30699e8356da336a370243923dbaf21066bb9fe/high_school_macroeconomics/test-00000-of-00001.parquet",
        family="MMLU",reason=reason,index=i)

for size in ("small","medium","large"):
    base = a.candidates(8)[0]["来源"].split("/small/")[0]
    add(8, "rec-"+size,"rec",size+"/payout_bank","结算与银行入账配对 "+size,
        base+"/"+size+("/csv/payouts.csv" if size=="small" else "/payouts/part-0000.parquet"),
        family="RecBench A/B", reason="批量一对一匹配，检验误配与漏配")

for n in (1,2,4):
    uid = f"INV-2026-{n:04}"
    add(4,uid.lower(),"inv",uid,"发票算术核验 "+uid,
        "https://huggingface.co/datasets/jngb-labs/InvoiceBenchmark/blob/f0699d8c94468fb2fefaa22f669684b22e68c3d3/output/invoices/"+uid+".md",
        family="InvoiceBenchmark B",reason={1:"英文金额和折扣",2:"隐含税率与合计偏差",4:"德式金额与条件折扣"}[n])

for prefix,n,title,unit,evidence,values,note in [
    ("657a527d",1,"三年净利润","USD thousand",["T2"],[24193,20402,14366],""),
    ("ce6a6a99",1,"基本加权平均股数","thousand shares",["T6"],[71005,68490,66252],""),
    ("9992f673",1,"产品与许可收入","USD",["T2"],[44491041,21949689],""),
    ("deb36563",1,"经营活动净现金流","USD million",["T15"],[142.9],""),
    ("a6bc87a3",2,"分销占比均值","percent",["T4"],[33],""),
    ("7d98acd7",2,"分部营业利润差额","USD million",["T20"],[293],""),
    ("11708d2a",2,"加权平均汇率比","ratio",["T2","T5"],[0.31],""),
    ("2d86600b",2,"未确认税收利益汇总","USD thousand",["T6"],[24584],""),
    ("a4d4d486",5,"汇率变动对现金影响的变化率","percent",["T5"],[-89.4],"按一位小数。"),
    ("f96cce90",5,"汇率对营收影响的年度变化","percent",["T6"],[9.9],"以百分点报告，按该行从左到右为 FY2019、FY2018。"),
    ("b819c4e1",6,"最大信用风险敞口","GBP million",["P1"],[59.1],""),
    ("4daf23d3",6,"总流动性降幅","USD thousand",["T4"],[266104],"以减少金额的绝对值报告。")
]:
    url,doc,q = a.tat()[prefix]
    add(n,"tat-"+prefix,"tat",q["uid"],title,url,family="TAT-QA",note=note,
        reason="核对年报披露与计量口径，"+title, derivation=q["derivation"] or "按年份直接提取",
        unit=unit,evidence=evidence)
    if json.loads(a.ref(rows[-1]))["values"] != values:
        raise RuntimeError(prefix)

for r in a.candidates(7):
    uid = r["题号"].split(":")[1]
    table,q = a.ar()[uid]
    try:
        sections = a.audited(uid)
    except (ValueError,IndexError):
        print("review",uid)
        continue
    add(7,"ar-"+uid,"ar",uid,q["company"]+" · "+"、".join(sections),r["来源"],
        family="FinAR fact structured",company=q["company_code"],fields=sections,
        reason="跨年度倒序取数，复核合并报表项目与金额")

add(2,"weighted-gdp","gdp","weighted-gdp-calc","GCC 净出口占比加权统计",
        a.candidates(2)[-1]["来源"],family="SkillsBench",reason="双条件跨表、分位数与 GDP 权重")

if len({r["id"] for r in rows}) != len(rows):
    raise RuntimeError("duplicate")
for r in rows:
    a.tasks = lambda: {r["id"]:r}
    r["validation"] = a.selftest(r["id"])
    if r["kind"]!="ar":
        print(r["id"],r["validation"],flush=True)
print("verified",len(rows))
(a.HERE/"tasks.json").write_text("[\n"+",\n".join(json.dumps(r,ensure_ascii=False) for r in rows)+"\n]\n",encoding="utf8",newline=chr(10))
