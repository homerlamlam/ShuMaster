"""Rebuild public indexes from approved metadata only, never infer readiness."""

import csv

from adapter import HERE, R, load


def write(name, fields, records):
    with (HERE / name).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(fields)
        w.writerows(records)


def main():
    tasks = load(HERE / "tasks.json")
    existing = [r for r in R.values() if r["运行编号"]]
    assert not {r["题号"] for r in existing} & {t["source_id"] for t in tasks}
    assert set(R) == {r["题号"] for r in existing} | {
        t["source_id"] for t in tasks if t["source_id"] in R
    }
    result = []
    for n in range(1, 10):
        code = f"MED-{n:02}"
        group = [t for t in tasks if t["topic"] == code]
        old = sum(r["编号"] == code for r in existing)
        new = sum(t["status"] == "ready" for t in group)
        blind = sum(t["status"] == "review" for t in group)
        staged = sum(t["status"] == "review" and "asset" in t for t in group)
        result.append(
            [
                code,
                old,
                new,
                old + new,
                blind,
                staged,
                len(group) - new - blind,
                max(0, 3 - old - new),
                max(0, 5 - old - new),
            ]
        )
    write(
        "coverage.csv",
        [
            "专项",
            "已接入",
            "新增自动待整合",
            "整合后自动",
            "需盲评",
            "其中备齐输入",
            "其余待适配",
            "自动距3",
            "自动距5",
        ],
        result,
    )
    fields = [
        "topic",
        "id",
        "source_id",
        "title",
        "status",
        "asset",
        "method",
        "verified",
        "blocker",
        "source_url",
    ]
    write("inventory.csv", fields, [[t.get(k, "") for k in fields] for t in tasks])
    write(
        "integration.csv",
        ["id", "topic", "source_id", "deliverables", "dependencies"],
        [
            [
                t["id"],
                t["topic"],
                t["source_id"],
                " | ".join(t["deliverables"]),
                t["dependencies"],
            ]
            for t in tasks
            if t["status"] == "ready"
        ],
    )


if __name__ == "__main__":
    main()
