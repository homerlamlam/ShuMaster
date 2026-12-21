"""Build local sealed inputs and offline witnesses from pinned third-party data."""

import ast
import csv
import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
D = ROOT / "领域开发/MAT"
RAW = ROOT / "题库说明/逐题验收/raw"
tasks = []
orlib = "https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/"
ipc = "https://raw.githubusercontent.com/potassco/pddl-instances/master/ipc-2000/domains/blocks-strips-typed/"
tp = "https://huggingface.co/datasets/osunlp/TravelPlanner/blob/c0edcef5486863c597a7a070c0fa1860430c6343/test.csv"


def save(i, name, source, url, title, data, ref, target=None, verifier=None):
    tid = "mat-" + name
    payload = json.dumps(
        dict(data=data, ref=ref, target=target), ensure_ascii=False
    ).encode()
    (D / (tid + ".json")).write_bytes(payload)
    tasks.append(
        dict(
            id=tid,
            topic=f"MAT-{i:02}",
            source_id=source,
            title=title,
            source_url=url,
            status="ready",
            sha256=hashlib.sha256(payload).hexdigest(),
            verifier=verifier or "adapter.py",
            target=target,
        )
    )


def candidates(i):
    path = next(
        (ROOT / "题库说明/专项题库初版/分领域/数学与运筹学").glob(f"MAT-0{i}*.csv")
    )
    return list(csv.DictReader(path.open(encoding="utf-8-sig")))


def models():
    specs = [
        (["tractor", "car"], "min", [[2, -1, 0], [-40, -20, -500]], [6.25, 12.5]),
        (
            ["factory 1", "factory 2"],
            "min",
            [[20, 30, 1000], [-20, -10, -700], [-15, -30, -600]],
            [100 / 3, 10 / 3],
        ),
        (
            ["small", "large"],
            "max",
            [[1, -3, 0], [-1, 3, 0], [-1, 0, -5], [0, -1, -3], [1, 3, 100]],
            [50, 50 / 3],
        ),
        (
            ["desk", "night"],
            "max",
            [[-1, 0, -30], [0, -1, -50], [1, 0, 150], [0, 1, 180], [-1, -1, -100]],
            [150, 180],
        ),
    ]
    for r, (v, s, c, x) in zip(candidates(1), specs):
        num = r["题号"].split("/")[-1]
        obj = [1, 1] if s == "min" else [5, 8] if v[0] == "desk" else [20, 50]
        save(
            1,
            "nl" + num,
            r["题号"],
            r["来源"],
            "NL4Opt · " + " / ".join(v),
            r["题面或任务说明"],
            dict(variables=v, sense=s, constraints=c, objective=obj, x=x),
            sum(a * b for a, b in zip(obj, x)),
            r["判分入口"],
        )


def proof():
    for r in candidates(5):
        k = r["题号"][3:]
        if k == "aime_1984_p1":
            # a_1,...,a_98,constant, with equations sum=137 and consecutive differences=1
            rows = [[1] * 98 + [-137]]
            for i in range(97):
                rows.append([int(j == i + 1) - int(j == i) for j in range(98)] + [-1])
            goal = [j % 2 for j in range(98)] + [-93]
            ref = [[i, 1, 2] for i in range(98) if i == 0 or i % 2]
            names = "a1,...,a98"
        elif k == "mathd_algebra_43":
            rows = [[7, 1, -4], [6, 1, -3]]
            # derive slope before linearizing the x-intercept equation
            goal = [0, 1, 3]
            names = "斜率 m,截距 b。先证 b=-3，再由两点差得 m=1，将 y=0 代入。另提交第二个证书证明 m=1"
            ref = [[[0, -6, 1], [1, 7, 1]], [[0, 1, 1], [1, -1, 1]]]
        elif k == "induction_12dvd4expnp1p20":
            rows = []
            goal = []
            names = "induction"
            ref = dict(base=2, factor=4, offset=-5)
        else:
            continue
        save(
            5,
            k.replace("_", "-"),
            r["题号"],
            r["来源"],
            k,
            dict(statement=r["题面或任务说明"], variables=names, rows=rows, goal=goal),
            ref,
            verifier=r["判分入口"],
        )


def routing():
    groups = [
        list(range(a, b + 1))
        for a, b in [
            (1, 11),
            (12, 19),
            (20, 30),
            (31, 39),
            (40, 52),
            (53, 60),
            (61, 69),
            (76, 81),
            (82, 91),
            (92, 100),
        ]
    ]
    groups[0].append(75)
    groups[6].extend([72, 74])
    groups[7].extend([70, 71, 73])
    for i in range(101, 104):
        name = "C" + str(i)
        raw = (D / name.lower()).read_text().splitlines()
        points = [list(map(int, line.split())) for line in raw[9:] if line.strip()]
        if i == 101:
            routes = [sorted(g, key=lambda j: points[j][4]) for g in groups]
        save(
            2,
            name.lower(),
            name,
            "https://raw.githubusercontent.com/iRB-Lab/py-ga-VRPTW/master/data/text/"
            + name
            + ".txt",
            "Solomon " + name,
            dict(fleet=25, capacity=200, points=points),
            routes,
            [10, 828.94],
        )


def plan():
    from adapter import bfs

    for i in range(1, 4):
        data = dict(
            domain=(D / "domain").read_text(), problem=(D / f"b{i}").read_text()
        )
        name = re.search(r"problem (\S+)\)", data["problem"])[1]
        ref = bfs(data)
        save(
            6,
            name.lower(),
            name,
            ipc + f"instances/instance-{i}.pddl",
            "IPC 2000 · " + name,
            data,
            ref,
            len(ref),
        )


def travel():
    csv.field_size_limit(9999999)
    for i, v in enumerate(
        csv.DictReader(next(RAW.glob("92e73ffde1*.bin")).open(encoding="utf8")), 1
    ):
        if i > 74:
            break
        if i not in (2, 5, 6, 7, 8, 9, 10, 74):
            continue
        a, b = v["org"], v["dest"]
        dates = ast.literal_eval(v["date"])
        assert int(v["people_number"]) == 1 and not any(
            ast.literal_eval(v["local_constraint"]).values()
        )
        info = {
            x["Description"]: x["Content"].splitlines()[1:]
            for x in ast.literal_eval(v["reference_information"])
        }

        def flights(x, y, d):
            rows = []
            for line in info[f"Flight from {x} to {y} on {d}"]:
                f = line.split()
                if f and f[0].startswith("F") and d in f and f[2] < f[3] < "24:00":
                    rows.append([int(f[1]), f[0], f[2], f[3]])
            return sorted(rows)

        meals = []
        for line in info["Restaurants in " + b]:
            m = re.match(r"^\s*(.+?)\s{2,}(\d+)\s+", line)
            if m and int(m[2]):
                meals.append([int(m[2]), m[1]])
        rooms = []
        for line in info["Accommodations in " + b]:
            m = re.match(r"^\s*(.+?)\s+(\d+\.0)\s+", line)
            if m:
                f = line.removesuffix(b).split()
                if float(f[-3]) <= 2 and float(f[-2]) >= 1:
                    rooms.append([int(float(m[2])), m[1]])
        sights = [
            m[1].strip()
            for line in info["Attractions in " + b]
            if (m := re.match(r"^\s*(.+?)\s+-?\d+\.\d+\s+-?\d+\.", line))
        ]
        data = dict(
            query=v["query"],
            dates=dates,
            origin=a,
            city=b,
            budget=int(v["budget"]),
            outbound=flights(a, b, dates[0]),
            inbound=flights(b, a, dates[2]),
            rooms=sorted(rooms),
            meals=sorted(meals),
            sights=sights,
        )
        ref = dict(
            dates=dates,
            city=b,
            outbound=0,
            inbound=0,
            room=0,
            meals=list(range(5)),
            sights=[0, 1],
        )
        if not data["rooms"] or not data["outbound"] or not data["inbound"]:
            continue
        ref["outbound"] = next(
            (j for j, f in enumerate(data["outbound"]) if f[3] <= "21:00"), 0
        )
        ref["inbound"] = next(
            (j for j, f in enumerate(data["inbound"]) if f[2] >= "08:00"), 0
        )
        save(
            7,
            "tp-" + str(i),
            "TP:test/" + str(i),
            tp,
            a + " → " + b,
            data,
            ref,
            verifier=candidates(7)[0]["判分入口"],
        )


def solve():
    import numpy as np
    from scipy.optimize import milp, Bounds, LinearConstraint
    from itertools import combinations

    opts = dict(
        threads=1,
        random_seed=0,
        time_limit=30,
        node_limit=100000,
        mip_rel_gap=0,
        mip_feasibility_tolerance=1e-8,
    )
    for name in ["ft06", "la01", "la05"]:
        lines = (
            (D / "jobshop").read_text().split("instance " + name + "\n")[1].splitlines()
        )
        n, m = map(int, lines[3].split())
        data = []
        for line in lines[4 : 4 + n]:
            a = iter(map(int, line.split()))
            data.append(list(zip(a, a)))
        limit = next(
            r["optimum"]
            for r in json.loads((D / "jsp.json").read_bytes())
            if r["name"] == name
        )
        ops = sum(data, [])
        count = len(ops)
        pairs = [
            (i, j) for i, j in combinations(range(count), 2) if ops[i][0] == ops[j][0]
        ]
        size = count + len(pairs)
        rows = []

        def before(i, j, k=0, s=0):
            row = np.zeros(size)
            row[i], row[j] = 1, -1
            if s:
                row[count + k] = s * limit
            rows.append(
                LinearConstraint(row, -np.inf, (limit if s == 1 else 0) - ops[i][1])
            )

        for i in range(count - 1):
            if (i + 1) % m:
                before(i, i + 1)
        for k, (i, j) in enumerate(pairs):
            before(i, j, k, 1)
            before(j, i, k, -1)
        res = milp(
            np.zeros(size),
            integrality=1,
            bounds=Bounds(0, [limit - t for _, t in ops] + [1] * len(pairs)),
            constraints=rows,
            options=opts.copy(),
        )
        assert res.success, res.message
        ref = np.rint(res.x[:count]).astype(int).reshape(n, m).tolist()
        save(
            3,
            name,
            name,
            orlib + "jobshop1.txt",
            "Job shop · " + name,
            data,
            ref,
            limit,
        )
    for name in ["cap71", "cap72", "cap73"]:
        a = iter((D / name).read_text().split())
        n, m = int(next(a)), int(next(a))
        sites = [[int(next(a)), int(float(next(a)) * 100000)] for _ in range(n)]
        clients = [
            [int(next(a))] + [round(float(next(a)) * 100000) for _ in range(n)]
            for _ in range(m)
        ]
        # Independent lower bound by nearest service for each open subset.
        cost = np.array(clients)[:, 1:]
        best = 10**15
        for k in range(1, n + 1):
            for subset in combinations(range(n), k):
                sub = cost[:, subset]
                val = int(sub.min(axis=1).sum()) + sum(sites[j][1] for j in subset)
                if val < best:
                    best = val
                    ref = [subset[j] for j in sub.argmin(axis=1)]
        target = round(
            float(re.search(name + r"\s+([\d.]+)", (D / "capopt").read_text())[1])
            * 100000
        )
        assert best == target, (best, target)
        save(
            4,
            name,
            name,
            orlib + name + ".txt",
            "Facility location · " + name,
            dict(sites=sites, clients=clients),
            ref,
            target,
        )


if __name__ == "__main__":
    models()
    proof()
    routing()
    travel()
    solve()
    plan()
    import adapter

    for t in tasks:
        if t["id"] in ("mat-tp-6", "mat-tp-7"):
            t["status"] = "pending"
            continue
        i, d, ref, target = adapter.check(t)
        result = {
            1: lambda: adapter.linear(ref, ref, target),
            2: lambda: adapter.route(ref, d, target),
            3: lambda: adapter.job(ref, d, target),
            4: lambda: adapter.cap(ref, d, target),
            5: lambda: adapter.prove(ref, d),
            6: lambda: adapter.planning(ref, d, target),
            7: lambda: adapter.trip(ref, d),
        }[i]()
        assert result[0] == 100, result
    civ = candidates(4)[0]
    tasks.append(
        dict(
            id="mat-civ6-adjacency-optimizer",
            source_id=civ["题号"],
            topic="MAT-04",
            title=civ["题目"],
            source_url=civ["来源"],
            verifier=civ["判分入口"],
            status="review",
        )
    )
    (D / "tasks.json").write_text(
        "[\n" + ",\n".join(json.dumps(t, ensure_ascii=False) for t in tasks) + "\n]\n",
        encoding="utf8", newline='\n',
    )
