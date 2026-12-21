import csv
from collections import Counter

from adapter import AUDIT, HERE, TASKS, load, output


def save(name, header, rows):
    with (HERE / name).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header.split())
        w.writerows(rows)


def details():
    for key, t in TASKS.items():
        d = load(key)
        inp = ", ".join(d["inputs"]) or "题面"
        out = output(key)
        gold = "gold"
        if "images" in d:
            inp = ", ".join(d["images"])
            out = "4 × 同名 .npy"
            method = "mask_score · 前景 IoU 均值"
            note = "Pillow；四张测试图，非完整排行榜；像素分割"
        elif "history" in d:
            inp = "history.csv"
            method = "compare · 1−MAE/周重复MAE，下限0"
            note = "仅首窗，30日，同源相关"
        elif "tests" in d:
            gold = "solution → tests / HDF5"
            method = f"vm · {len(d['tests'])} 项等权"
            note = "断网 QEMU、NumPy；仅固定测试集"
        elif key.endswith("search"):
            gold = "deliver / scipy.optimize.root"
            method = "grade · 双 KL ±0.001"
            note = "参考需 SciPy，仅验数值产物"
        elif key.endswith("raman-fitting"):
            method = "compare · 原峰值容差，每峰50"
            note = "仅验两个峰"
        elif key.startswith("sci-sb"):
            method = (
                "quake · 一对一 F1"
                if key.endswith("association")
                else "signals · 指标阈值"
            )
            note = "对照上游数据，未运行原模型"
        elif "split" in d:
            method = "compare · 选项精确匹配"
            note = "知识题，有猜中概率"
        else:
            method = "compare · 末项比对"
            note = "不评中间步骤，近似题采用本地格式"
        yield [key, t["topic"], t["source_id"], inp, out, gold, method, note, "100/0/0"]


old = Counter()
new = Counter(t["topic"] for t in TASKS.values())
names = {}
backlog = []
added = {t["source_id"] for t in TASKS.values()}
for path in sorted((AUDIT.parent / "专项题库初版/分领域/自然科学").glob("*.csv")):
    with path.open(encoding="utf-8-sig", newline="") as file:
        for r in csv.DictReader(file):
            topic = r["编号"]
            names[topic] = r["专项"]
            if r["状态"] == "已接入":
                old[topic] += 1
            elif r["题号"] not in added:
                backlog.append(
                    [
                        topic,
                        r["题号"],
                        r["状态"],
                        r["注意事项"].splitlines()[0][:130],
                        r["来源"],
                    ]
                )
assert len(backlog) == 103
save(
    "details.csv",
    "id 专项 原题号 输入 交付 私有参考 判分 限制 参考/空交/反例",
    details(),
)
save("backlog.csv", "专项 原题号 初版状态 仍需核查 来源", backlog)
save(
    "coverage.csv",
    "专项 名称 原接入 新增待整合 整合后 距3题 距5题",
    [
        [
            k,
            names[k],
            old[k],
            new[k],
            old[k] + new[k],
            max(0, 3 - old[k] - new[k]),
            max(0, 5 - old[k] - new[k]),
        ]
        for k in sorted(names)
    ],
)
