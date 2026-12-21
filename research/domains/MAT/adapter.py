"""MAT offline data-only adapters. No submitted code is evaluated."""

import hashlib
import json
import math
import os
import re
import tempfile
from collections import deque
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("SHUMASTER_MAT", HERE.parents[3] / "领域开发/MAT"))
EPS = 1e-7


def load(task_id):
    rows = json.loads((HERE / "tasks.json").read_bytes())
    t = next(t for t in rows if t["id"] == task_id and t["status"] == "ready")
    return check(t)


def check(t):
    task_id = t["id"]
    raw = (DATA / (task_id + ".json")).read_bytes()
    if hashlib.sha256(raw).hexdigest() != t["sha256"]:
        raise RuntimeError("MAT 本地快照校验失败")
    d = json.loads(raw)
    return int(t["topic"][-1]), d["data"], d["ref"], d["target"]


def prepare(task_id, workdir):
    i, d, _, _ = load(task_id)
    path = Path(workdir)
    path.mkdir(parents=True, exist_ok=True)
    (path / "input.json").write_text(
        json.dumps(d, ensure_ascii=False, indent=2), encoding="utf8"
    )
    intro = {
        1: "按原文出现顺序建立两个非负连续变量的 LP。variables 为两个不同的变量名，按原文顺序命名，分别包含原文中的英文品类关键词（工厂含空格和编号），含义按位置确定。sense 为 min/max，objective 为两项系数，constraints 每行 [a,b,c] 表示 ax+by≤c，等式拆两行，非负隐含，列出原题每条约束。x 为最优数值向量。提交含上述字段的对象。",
        2: "每行是编号,x,y,需求,最早,最晚,服务时间。车从0号仓库时刻0出发并在截止前返回，欧氏距离即时间，可等待，须在时间窗内开始服务。各客户恰访一次，遵守车数和容量。先最少车再最短总距离。提交各车客户编号数组组成的数组，不写仓库。",
        3: "每个作业依次给出[机器号,工时]。所有工序从非负整数时刻开始，不可中断，机器独占，作业内顺序执行，最小化最后完工时间。提交与输入对应的二维开始时间数组。",
        4: "sites 是[容量,开设成本]，clients 每行是需求及各站服务该客户全部需求的总成本，金额均为十万分之一单位。选择开站布局及分配使开设与服务成本之和最小，遵守容量。提交按客户顺序的站号数组，0起，使用即开站。本组容量足以整户分配。",
        5: "提交精确证明证书。" + (proof_prompt(d) if i == 5 else ""),
        6: "阅读 domain 和 problem，求最短合法计划。提交动作字符串数组，每项为动作名和参数，空格分隔，无括号。",
        7: "使用快照内的直飞往返及目的地两晚同一住宿（已筛最短入住和容量），不实际预订。提交对象 dates 为完整日期数组，city 为目的地，outbound、inbound、room 分别为去程、回程、住宿索引，meals 为五家不同餐馆索引（首日晚餐、次日三餐、末日早餐），sights 为次日两个不同景点索引。均从0起。航班行是票价、编号、起降时间，抵达不晚于21:00，返程起飞不早于08:00。住宿与餐馆首列为每晚或每餐价格。只计往返票价、住宿及餐费，不得超预算。",
    }[i]
    text = (
        d
        if i == 1
        else d.get("query", d.get("statement", ""))
        if isinstance(d, dict)
        else ""
    )
    if task_id == "mat-nl-2015083686":
        intro += " 原文 must be thrice 按严格等式处理。"
    return text + "\n读取 input.json，交付 answer.json（UTF-8 JSON）。" + intro


def proof_prompt(d):
    if d["variables"] == "induction":
        return "以 4^(n+1)+20=12k 归纳，给出 n=0 的整数见证 base，以及递推 k′=factor*k+offset 的两个整数，提交三字段对象。每个整数也可用整数数组之和表示。"
    return (
        "rows 每行表示各变量系数和末尾常数，线性式等于0。证明 goal 等于若干行的线性组合，交付 [行号从0起,分子,正分母] 三元组数组。"
        + ("本题提交两个这样的数组，第二目标 [1,0,-1]。" if len(d["rows"]) == 2 else "")
    )


def require(ok, why="格式或索引错误"):
    if not ok:
        raise ValueError(why)


def integer(n):
    require(type(n) is int and abs(n) <= 10**9)
    return n


def number(n):
    require(type(n) in (float, int) and abs(n) <= 10**9)
    return n


def arr(a, n=None):
    require(type(a) is list and (n is None or len(a) == n))
    return a


def item(a, j):
    require(0 <= integer(j) < len(a))
    return a[j]


def linear(a, r, t):
    names = arr(a["variables"], 2)
    require(
        all(type(x) is str and x.strip() for x in names) and names[0] != names[1],
        "变量无效",
    )

    def norm(row):
        v = [number(x) for x in arr(row, 3)]
        m = max(map(abs, v))
        require(m > 0)
        return tuple(round(x / m, 10) for x in v)

    for label, token in zip(names, r["variables"]):
        require(
            token in label.lower().replace("-", " "),
            "变量须包含原文关键词，顺序与题面一致",
        )
    c = set(map(norm, arr(a["constraints"])))
    require(c == set(map(norm, r["constraints"])), "约束不符")
    require(
        a["sense"] == r["sense"]
        and [number(x) for x in arr(a["objective"], 2)] == r["objective"],
        "目标不符",
    )
    x, y = map(number, arr(a["x"], 2))
    require(
        min(x, y) >= -EPS
        and all(u * x + v * y <= w + EPS for u, v, w in r["constraints"]),
        "模型匹配，解不可行",
    )
    value = sum(p * q for p, q in zip([x, y], r["objective"]))
    return (
        100 if abs(value - t) <= EPS else 70
    ), f"模型匹配，可行目标 {value:g}，最优 {t:g}"


def route(a, d, t):
    p = d["points"]
    seen = set()
    dist = 0
    require(1 <= len(arr(a)) <= d["fleet"])
    for path in a:
        require(arr(path))
        time = load = prev = 0
        for j in path + [0]:
            _, x, y, q, lo, hi, s = item(p, j)
            length = math.hypot(x - p[prev][1], y - p[prev][2])
            time = max(time + length, lo)
            require(time <= hi + EPS, "超出时间窗")
            time += s
            dist += length
            load += q
            require(load <= d["capacity"], "超载")
            if j:
                require(j not in seen, "重复访问")
                seen.add(j)
            prev = j
        require(0 not in path)
    require(len(seen) == len(p) - 1, "未覆盖全部客户")
    require(len(a) >= t[0])
    return (
        82 + 18 * min(1, t[1] / round(dist, 2)) if len(a) == 10 else 90 * 10 / len(a)
    ), f"可行 {len(a)} 车，距离 {dist:.2f}"


def job(a, d, t):
    busy = {}
    end = 0
    for row, ops in zip(arr(a, len(d)), d):
        last = 0
        for s, (machine, h) in zip(arr(row, len(ops)), ops):
            require(integer(s) >= last, "工序顺序错误")
            last = s + h
            end = max(last, end)
            busy.setdefault(machine, []).append((s, last))
    for slots in busy.values():
        slots.sort()
        require(all(x[1] <= y[0] for x, y in zip(slots, slots[1:])), "机器冲突")
    return 100 * t / end, f"可行工期 {end}，最优 {t}"


def cap(a, d, t):
    used = {}
    cost = 0
    for j, row in zip(arr(a, len(d["clients"])), d["clients"]):
        limit, fixed = item(d["sites"], j)
        cost += row[j + 1] + (0 if j in used else fixed)
        used[j] = used.get(j, 0) + row[0]
        require(used[j] <= limit, "站点超容")
    return 100 * t / cost, f"可行成本 {cost / 100000:.3f}，最优 {t / 100000:.3f}"


def prove(a, d):
    def identity(cert, goal):
        total = [0] * len(goal)
        for step in arr(cert):
            j, p, q = map(integer, arr(step, 3))
            require(0 < q <= 10000)
            row = item(d["rows"], j)
            total = [x + Fraction(p * y, q) for x, y in zip(total, row)]
        require(total == goal, "线性恒等式不成立")

    if d["variables"] == "induction":
        b, f, c = [
            sum(map(integer, arr(a[k]))) if type(a[k]) is list else integer(a[k])
            for k in ("base", "factor", "offset")
        ]
        require(
            12 * b == 4 + 20 and 12 * f == 48 and 12 * c == 20 - 4 * 20,
            "基例或归纳步不成立",
        )
    elif len(d["rows"]) == 2:
        p, q = arr(a, 2)
        identity(p, d["goal"])
        identity(q, [1, 0, -1])
    else:
        identity(a, d["goal"])
    return 100, "精确证书通过"


def blocks(d):
    init, goal = d["problem"].lower().split(":goal")

    def pairs(s):
        return re.findall(r"\(on (\w+) (\w+)\)", s)

    state = {x: "table" for x in re.findall(r"\(ontable (\w+)\)", init)}
    state.update(pairs(init))
    return state, dict(pairs(goal))


def moves(state):
    held = next((x for x, y in state.items() if y == "hand"), None)
    clear = sorted(set(state) - set(state.values()))
    if held:
        yield "put-down " + held, {**state, held: "table"}
        for y in clear:
            if y != held:
                yield f"stack {held} {y}", {**state, held: y}
    else:
        for x in clear:
            y = state[x]
            yield (
                ("pick-up " + x if y == "table" else f"unstack {x} {y}"),
                {**state, x: "hand"},
            )


def bfs(d):
    start, goal = blocks(d)
    queue = deque([(start, [])])
    seen = set()
    while queue:
        s, path = queue.popleft()
        key = tuple(sorted(s.items()))
        if key in seen:
            continue
        seen.add(key)
        if goal.items() <= s.items():
            return path
        queue.extend((n, path + [m]) for m, n in moves(s))
    raise RuntimeError("不可达")


def planning(a, d, t):
    state, goal = blocks(d)
    for j, move in enumerate(arr(a)):
        require(type(move) is str)
        state = dict(moves(state)).get(" ".join(move.lower().split()))
        require(state is not None, f"第 {j + 1} 步不合法")
    require(goal.items() <= state.items(), "未达到目标")
    return 100 * t / len(a), f"可行 {len(a)} 步，最短 {t}"


def trip(a, d):
    require(a["dates"] == d["dates"] and a["city"] == d["city"], "地点或日期不符")
    out = item(d["outbound"], a["outbound"])
    back = item(d["inbound"], a["inbound"])
    require(out[3] <= "21:00" and back[2] >= "08:00", "航班与用餐时间冲突")
    cost = out[0] + back[0] + 2 * item(d["rooms"], a["room"])[0]
    meals = [item(d["meals"], j) for j in arr(a["meals"], 5)]
    sights = [item(d["sights"], j) for j in arr(a["sights"], 2)]
    require(len({x[1] for x in meals}) == 5 and len(set(sights)) == 2, "重复餐厅或景点")
    cost += sum(m[0] for m in meals)
    require(cost <= d["budget"], "超预算")
    return 100, f"行程可行，费用 {cost}/{d['budget']}"


def grade(task_id, workdir):
    i, d, r, t = load(task_id)
    p = Path(workdir) / "answer.json"
    if not p.is_file() or p.is_symlink() or p.stat().st_size > 65536:
        return dict(score=0, detail="缺少普通答案文件或超过64KiB")
    raw = p.read_bytes()
    try:
        a = json.loads(raw)
        result = {
            1: lambda: linear(a, r, t),
            2: lambda: route(a, d, t),
            3: lambda: job(a, d, t),
            4: lambda: cap(a, d, t),
            5: lambda: prove(a, d),
            6: lambda: planning(a, d, t),
            7: lambda: trip(a, d),
        }[i]()
    except (ValueError, TypeError, KeyError, RecursionError, IndexError) as e:
        return dict(
            score=0, detail=str(e)[:80] if type(e) is ValueError else "格式或字段错误"
        )
    score, detail = result
    return dict(score=min(100, round(score, 6)), detail=detail)


def cases(i, d, r):
    if i == 1:
        yield (
            dict(r, constraints=[[-1 * x for x in row] for row in r["constraints"]]),
            0,
        )
        yield dict(r, x=[0, 0]), 0
        yield dict(r, sense="bad"), 0
        yield dict(r, variables=["v", "v"]), 0
        yield dict(r, variables=r["variables"][::-1]), 0
        yield (
            dict(
                r,
                constraints=[
                    list(map(lambda x: 2 * x, row))
                    for row in reversed(r["constraints"])
                ],
            ),
            100,
        )
        yield (
            dict(
                r,
                x=(
                    [50, 50]
                    if r["variables"][0] == "desk"
                    else [9, 3]
                    if r["sense"] == "max"
                    else [35, 3]
                    if "factory" in r["variables"][0]
                    else [0, 25]
                ),
            ),
            70,
        )
    if i == 2:
        yield r[1:], 0
        yield r + [r[0]], 0
        yield [sum(r, [])], 0
        yield [r[0][::-1]] + r[1:], 0
        yield [[r[0][0]], r[0][1:]] + r[1:], 1
    if i == 3:
        yield [[0] * len(row) for row in r], 0
        yield r[:-1], 0
        yield [[sum(h for _, h in ops[:j]) for j in range(len(ops))] for ops in d], 0
        yield [[x + 1 for x in row] for row in r], 1
    if i == 4:
        yield r[:-1], 0
        yield [-1] + r[1:], 0
        yield [0] * len(r), 1
    if i == 5:
        if isinstance(r, dict):
            yield dict(r, offset=0), 0
            yield dict(r, base=1), 0
            yield dict(r, offset=[-4, -1]), 100
        else:
            yield r[:-1], 0
            yield r[::-1] if len(d["rows"]) > 2 else [p[::-1] for p in r], 100
    if i == 6:
        yield r[1:], 0
        yield r[:-1], 0
        action = r[0].split()
        inverse = (
            "put-down " + action[1]
            if action[0] == "pick-up"
            else "stack " + " ".join(action[1:])
        )
        yield [r[0], inverse] + r, 1
    if i == 7:
        yield dict(r, dates=[]), 0
        yield dict(r, city=""), 0
        yield dict(r, outbound=-1), 0
        yield dict(r, meals=[0] * 5), 0
        yield dict(r, room=len(d["rooms"]) - 1), 0
        yield dict(r, sights=r["sights"][::-1]), 100


def selftest(task_id):
    i, d, r, t = load(task_id)
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
        p = Path(tmp)
        prepare(task_id, p)
        checks = []
        for answer, expected in [(None, 0), (r, 100), *cases(i, d, r)]:
            if answer is not None:
                (p / "answer.json").write_text(json.dumps(answer), encoding="utf8")
            res = grade(task_id, p)
            score = res["score"]
            if not (0 < score < 100 if expected == 1 else score == expected):
                raise AssertionError((task_id, expected, res))
            checks.append(res)
        return dict(id=task_id, reference=checks[1], tests=len(checks))


if __name__ == "__main__":
    for row in json.loads((HERE / "tasks.json").read_bytes()):
        if row["status"] == "ready":
            print(selftest(row["id"]))
