"""Generate domain papers only from successful local offline acceptance records."""
import collections
import csv
import json

from blind_domains import candidates
from audit_domains import BASE, LOG, inventory, bridge


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    path.write_bytes((json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def generate():
    archive = BASE / "research"
    topics = {r["编号"]: r for r in table(archive / "coverage.csv")}
    registry = dict(tasks={}, forms={}, legacy={})
    grouped = collections.defaultdict(list)
    existing = table(archive / "catalog.csv")
    old = {r["运行编号"]:r for r in existing if r["状态"] == "已接入"}
    labels, reasons, abilities = {}, {
        "manufacturing-equipment-maintenance": "结合设备状态和维护约束，核查决策是否符合生产条件。",
        "energy-unit-commitment": "检查机组启停和出力随时段变化时能否满足负荷。",
        "energy-market-pricing": "核对市场出清与价格结果，区分成本计算和定价。",
        "hvac-control": "检查控制策略能否兼顾能耗与舒适度。",
        "shock-analysis-demand": "检验需求冲击的取数、处理与解释，联网取数失败需单列。",
        "shock-analysis-supply": "检验供给冲击的取数、处理与解释，联网取数失败需单列。",
        "energy-ac-optimal-power-flow": "检查交流潮流约束下的可行性及优化目标。",
        "lake-warming-attribution": "从湖泊观测数据分析升温原因，考查数据对齐与归因。",
    }, {}
    blind = collections.Counter(t["topic"] for t in candidates())
    for f in ("trial36", "media8", "trial18", "energy", "science", "operations", "finance"):
        spec = read(BASE / "forms" / (f + ".json"))
        if "reasons" in spec:
            reasons.update(zip(spec["chosen"], spec["reasons"], strict=True))
            abilities.update(zip(spec["chosen"], spec["abilities"], strict=True))
        labels.update(zip(spec["chosen"], spec["labels"], strict=True))
    sources = set()
    for key, r in old.items():
        topic = r["编号"]
        sources.add(r["题号"])
        registry["legacy"][key] = dict(topic=topic, source_id=r["题号"])
        grouped[topic].append(dict(id=key, title=labels.get(key, key), topic=topic,
                                   source_id=r["题号"], source_url=r["来源"],
                                   reason=reasons[key], ability=abilities.get(key)))
    assert len(old) == 42
    withheld = []
    for r, code in inventory():
        key = r["id"]
        receipt = LOG / (key + ".json")
        if not receipt.exists():
            raise ValueError("No acceptance receipt for " + key)
        info = read(receipt)
        if info.get("code") != code:
            raise ValueError("Stale acceptance: " + key)
        if not info["ok"] or r["source_id"] in sources:
            withheld.append(key)
            continue
        sources.add(r["source_id"])
        registry["tasks"][key] = dict(topic=r["topic"], source_id=r["source_id"],
                                      input_hash=info["input_hash"], adapter_hash=code)
        grouped[r["topic"]].append(r)
    print("Deferred:", len(withheld), withheld[:20])
    index, summary = [], []
    for tag, info in topics.items():
        entries = grouped[tag]
        n = len(entries)
        summary.append(dict(领域=info["领域"], 编号=tag, 专项=info["专项"], 原可测=int(info["已接入"]),
                            新接入=n-int(info["已接入"]), 可测=n, 单独盲评=blind[tag], 距3题=max(0,3-n), 距5题=max(0,5-n),
                            判分目标=info["判分目标"]))
        for r in entries:
            r["ability"] = str(r.get("ability") or r.get("skill") or info["判分目标"])
            r["reason"] = str(r.get("reason") or r.get("why") or r.get("rationale") or "按原任务验证" + info["专项"])
            index.append(dict(领域=info["领域"],编号=tag,专项=info["专项"],题号=r["source_id"],
                              运行编号=r["id"],题目=r["title"],来源=r["source_url"],
                              选题理由=r["reason"],考查能力=r["ability"],
                              验收="既有接入" if r["id"] in old else "离线验收"))
    for domain in bridge.DOMAINS:
        tags = [k for k in topics if k.startswith(domain+"-")]
        name = topics[tags[0]]["领域"]
        entire = [r for t in tags for r in grouped[t]]
        if not entire:
            continue
        quick = [r for t in tags for r in grouped[t][:3]]
        def paper(key, title, tasks, *, name=name, tags=tags):
            registry["forms"][key] = [r["id"] for r in tasks]
            spec = dict(profile=key, title=name+" · "+title,
                        description=f"覆盖 {len(set(r['topic'] for r in tasks))}/{len(tags)} 个专项，共 {len(tasks)*2} 次独立作答，需本地素材。",
                        chosen=registry["forms"][key], origins=[r["source_id"] for r in tasks],
                        topics=[r["topic"] for r in tasks],
                        labels=[r["topic"]+" · "+r["title"] for r in tasks],
                        reasons=[r["reason"] for r in tasks], abilities=[r["ability"] for r in tasks])
            save(BASE / "forms" / (key + ".json"), spec)
        prefix = "bank-" + domain.lower()
        paper(prefix, "分项试测", quick)
        if len(quick) != len(entire):
            paper(prefix+"-all", "全部已接入题", entire)
        print(name, len(quick), len(entire), sum(bool(grouped[k]) for k in tags), "/", len(tags))
    save(bridge.CONFIG, registry)
    write(archive / "integrated.csv", index)
    write(archive / "progress.csv", summary)
    print("total",len(index),collections.Counter(r["可测"] for r in summary))


if __name__ == "__main__":
    generate()
