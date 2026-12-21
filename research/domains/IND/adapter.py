"""IND offline adapter. Only digest-pinned upstream code may execute."""

from pathlib import Path
import os
import sys
import io
import json
import hashlib
import zipfile
import ast
import math
import tempfile
import contextlib
import copy
from functools import lru_cache

for name in (
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
):
    os.environ[name] = "1"
HERE = Path(__file__).resolve().parent
ROOT = Path(os.getenv("IND_ROOT", HERE.parents[3]))
R = ROOT / "题库说明/逐题验收"
W = ROOT / "领域开发/IND"
W.mkdir(parents=True, exist_ok=True)
sys.path[:0] = [str(W / "deps"), str(R / "geo")]
import numpy as np  # noqa: E402

TASKS = {t["id"]: t for t in json.loads((HERE / "tasks.json").read_text("utf8"))}


class Invalid(Exception):
    pass


def check(ok, msg="格式或物理约束不满足"):
    if not ok:
        raise Invalid(msg)


def array(x, shape):
    if isinstance(x, list):
        check(
            all(type(v) in (int, float) for v in np.asarray(x, dtype=object).flat),
            "只接受数值",
        )
    a = np.asarray(x)
    check(
        a.shape == shape and a.dtype.kind in "iuf" and np.isfinite(a).all(),
        "维度、类型或有限性错误",
    )
    return a.astype(float)


def verified(p, h):
    b = p.read_bytes()
    if hashlib.sha256(b).hexdigest() != h:
        raise RuntimeError("素材校验失败 " + str(p))
    return b


def raw(t):
    return [verified(R / "raw" / p, t["raw"][p]) for p in t.get("files", t["raw"])]


def put(d, name, b):
    if d is not None:
        (d / name).write_bytes(b)


def dump(x):
    return json.dumps(x, allow_nan=False).encode()


def result(detail, score=100):
    return dict(score=float(min(100, max(0, score))), detail=detail)


def sphere(t, d):
    with zipfile.ZipFile(io.BytesIO(verified(W / "Practice Data", t["sha"]))) as z:
        stem = "Sphere/" + t["source_id"]
        data = z.read(stem + ".ds")
        put(d, "points.ds", data)
        ref = list(map(float, z.read(stem + ".fit").split()))
    pts = np.loadtxt(io.BytesIO(data), skiprows=1)

    def fit(x):
        a = array(x, (4,))
        err = max(abs(a - ref))
        check(a[3] > 0 and err <= 1e-5, "球心或直径误差超过 1e-5")
        return result(
            f"最大参数误差 {err:.3g}，径向 RMS {np.mean((np.linalg.norm(pts - a[:3], axis=1) - a[3] / 2) ** 2) ** 0.5:.6g}"
        )

    return (
        "points.ds 首行点数，其余每行 XYZ。按 NIST 正交距离平方和最小拟合球，保持原坐标和长度单位，交 [中心x,y,z,直径]，各项绝对误差≤1e-5。",
        fit,
        ref,
        ref[:3] + [ref[3] / 2],
    )


def schedule(t, d):
    (b,) = raw(t)
    data = json.loads(b)
    put(d, "instance.json", b)
    ref = json.loads(
        verified(R / (data["instance"] + ".schedule.json"), t["baseline_sha"])
    )
    options = {
        (str(o["operation"]), o["machine"]): o["duration"] for o in data["operations"]
    }
    ids = {i for i, m in options}

    def span(x):
        check(isinstance(x, dict) and x.keys() == ids, "工序集合不完整")
        machines = {}
        for i, row in x.items():
            check(
                isinstance(row, list)
                and len(row) == 3
                and all(type(v) is int for v in row)
            )
            a, b, m = row
            check(a >= 0 and b - a == options.get((i, m)), "机器或工时非法")
            machines.setdefault(m, []).append((a, b))
        for p in data["precedences"]:
            check(x[str(p["before"])][1] <= x[str(p["after"])][0], "违反前序")
        for jobs in machines.values():
            jobs.sort()
            check(all(j[1] <= k[0] for j, k in zip(jobs, jobs[1:])), "机器冲突")
        return max(v[1] for v in x.values())

    base = span(ref)

    def judge(x):
        n = span(x)
        return result(f"可行，完工 {n}，基准 {base}", 100 * base / n)

    bad = copy.deepcopy(ref)
    bad["0"][2] = -1
    return (
        'Brandimarte 柔性排产，最小化最大完工时间。按 instance.json 的全局 operation 编号提交对象 {"工序号":[开始,结束,机器号]}。每道恰一次，非负整数，机器及工时按备选项，满足 precedences，同机半开区间互斥。可行得 min(100,100×参考工期/实际工期)。',
        judge,
        ref,
        bad,
    )


def solid(b):
    from OCP.STEPControl import STEPControl_Reader
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_SOLID

    reader = STEPControl_Reader()
    check(
        reader.ReadStream("part.step", io.BytesIO(b)) == IFSelect_RetDone
        and reader.TransferRoots() == 1
    )
    s = reader.OneShape()
    check(not s.IsNull() and BRepCheck_Analyzer(s).IsValid())
    e = TopExp_Explorer(s, TopAbs_SOLID)
    check(e.More())
    e.Next()
    check(not e.More())
    return s


def vol(s):
    from OCP.GProp import GProp_GProps
    from OCP.BRepGProp import BRepGProp

    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(s, g)
    return abs(g.Mass())


@lru_cache(1)
def parts(key):
    import pyarrow.parquet as pq

    (b,) = raw(TASKS[key])
    wanted = {
        t["source_id"].split("/")[-1] for t in TASKS.values() if t["topic"] == "IND-02"
    }
    rows = {}
    for batch in pq.ParquetFile(io.BytesIO(b)).iter_batches(
        16,
        columns=["record_id", "instruction", "orig_step", "gt_step"],
        use_threads=False,
    ):
        for row in batch.to_pylist():
            if row["record_id"] in wanted:
                rows[row["record_id"]] = row
        if rows.keys() == wanted:
            break
    return rows


def cad(t, d):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepBndLib import BRepBndLib
    from OCP.Bnd import Bnd_Box

    row = parts(next(i for i in TASKS if TASKS[i]["topic"] == "IND-02"))[
        t["source_id"].split("/")[-1]
    ]
    start, ref = row["orig_step"], row["gt_step"]
    put(d, "input.step", start)
    target = solid(ref)

    def box(s):
        b = Bnd_Box()
        BRepBndLib.AddOptimal_s(s, b, False, False)
        return np.array(
            [v for p in (b.CornerMin(), b.CornerMax()) for v in (p.X(), p.Y(), p.Z())]
        )

    def compare(b):
        try:
            s = solid(b)
            check(np.max(abs(box(s) - box(target))) <= 0.01, "外形尺寸或位置偏差")
            op = BRepAlgoAPI_Common(s, target)
            check(op.IsDone())
            c = vol(op.Shape())
            iou = c / (vol(s) + vol(target) - c)
            check(0.99999 <= iou <= 1.00001, f"实体 IoU={iou:.8f}")
            return result(f"原坐标 IoU={iou:.8f}")
        except RuntimeError as e:
            raise Invalid("无效 STEP") from e

    return (
        row["instruction"]
        + " 修改 input.step，提交 answer.step 单个有效实体，按 STEP 单位折算毫米，保持原坐标和其余结构。包围盒误差≤0.01 mm，实体 IoU≥0.99999。",
        compare,
        ref,
        start,
    )


def power(t, d):
    from pypower import api
    from pypower.makeBdc import makeBdc
    from pypower.ext2int import ext2int
    from pypower.totcost import totcost

    p = getattr(api, t["source_id"])()
    put(
        d,
        "case.json",
        dump({k: v.tolist() if hasattr(v, "tolist") else v for k, v in p.items()}),
    )
    sol = api.rundcopf(
        p, api.ppoption(VERBOSE=0, OUT_ALL=0, PDIPM_MAX_IT=150, OPF_VIOLATION=1e-7)
    )
    if not sol["success"]:
        raise RuntimeError("DC OPF failed")
    ref = sol["gen"][:, 1].tolist()
    z = ext2int(p)
    bus, g, br = z["bus"], z["gen"], z["branch"]
    B, F, bi, fi = makeBdc(z["baseMVA"], bus, br)

    def judge(x):
        pg = array(x, (len(g),))
        check(np.all((pg >= g[:, 9] - 1e-5) & (pg <= g[:, 8] + 1e-5)), "发电越限")
        inj = (
            np.bincount(g[:, 0].astype(int), pg, minlength=len(bus))
            - bus[:, 2]
            - bus[:, 4]
        )
        theta = np.zeros(len(bus))
        ix = bus[:, 1] != 3
        theta[ix] = np.linalg.solve(
            B.toarray()[ix][:, ix], (inj / z["baseMVA"] - bi)[ix]
        )
        residual = max(abs((B @ theta + bi) * z["baseMVA"] - inj))
        check(residual <= 1e-4, "节点不平衡")
        flow = abs((F @ theta + fi) * z["baseMVA"])
        check(np.all((br[:, 5] == 0) | (flow <= br[:, 5] + 1e-4)), "线路过载")
        cost = sum(totcost(z["gencost"], pg))
        return result(
            f"成本 {cost:.5f}，平衡误差 {residual:.3g} MW", 100 * sol["f"] / cost
        )

    return (
        "按 case.json（MATPOWER v2，从1计列：bus 第1/2/3/5列为节点/类型/负荷/Gs，3类为参考节点；gen 第1/9/10列为节点/上限/下限；branch 第1/2/4/6/9/10列为两端/x/RATE_A/tap(0按1)/相移度；gencost 第5列起系数降幂）求无损 DC OPF，最小化 gencost 多项式总成本。提交 gen 行序各机有功 MW 数组。考虑有功上下界、变比、移相、负荷与并联电导，支路 RATE_A 为零不限。机组容差 1e-5，平衡与线路 1e-4 MW。可行得 100×基准成本/成本，上限100。",
        judge,
        ref,
        [0] * len(ref),
    )


def cruise(t, d):
    _, _, csv, yaml, oracle, *_ = raw(t)
    put(d, "vehicle_params.yaml", yaml)
    put(d, "sensor_data.csv", csv)
    tree = ast.parse(
        oracle.decode().split("<< 'PYTHON_SCRIPT'\n")[1].split("\nPYTHON_SCRIPT")[0]
    )
    vals = {
        a.targets[0].id: ast.literal_eval(a.value)
        for a in tree.body
        if isinstance(a, ast.Assign)
        and isinstance(a.targets[0], ast.Name)
        and a.targets[0].id
        in ("pid_controller_code", "acc_system_code", "simulation_code", "tuned_gains")
    }
    ns = {"__name__": "trusted"}
    for key in ("pid_controller", "acc_system", "simulation"):
        src = vals[key + "_code"]
        put(d, key + ".py", src.replace("/root/", "./").encode())
        exec(
            src.replace("from pid_controller import PIDController", "").replace(
                "from acc_system import AdaptiveCruiseControl", ""
            ),
            ns,
        )

    def test(x):
        check(isinstance(x, dict))
        for key in ["pid_speed", "pid_distance"]:
            check(isinstance(x.get(key), dict))
            check(max(abs(array([x[key][j] for j in ("kp", "ki", "kd")], (3,)))) <= 1e4)
        with contextlib.redirect_stdout(io.StringIO()):
            f = ns["run_simulation"](
                R / "raw" / t["files"][3], io.BytesIO(csv), io.StringIO(), x
            )
        v = f.ego_speed[f.time <= 30]
        check(max(v) >= 27 and max(v) < 31.5 and min(v) >= 0, "速度目标未满足")
        rise = f.time[v[v >= 27].index[0]] - f.time[v[v >= 3].index[0]]
        check(
            rise < 10 and abs(f.ego_speed[f.time.between(25, 30)].mean() - 30) < 0.5,
            "上升或稳态失败",
        )
        follow = f[(f["mode"] == "follow") & f.time.between(30, 60)]
        err = follow.distance_error[follow.time >= 50].astype(float).abs()
        check(
            len(err) >= 5
            and err.mean() < 2
            and (
                follow.distance.astype(float) >= 0.9 * (10 + 1.5 * follow.ego_speed)
            ).all(),
            "跟车误差",
        )
        check(
            min(float(i) for i in f.distance if i != "") > 5
            and f.acceleration_cmd.between(-8, 3).all()
            and f.ego_speed.min() >= 0,
            "安全约束",
        )
        return result(f"上升 {rise:.2f}s，跟车 MAE {err.mean():.3f}m")

    ref = vals["tuned_gains"]
    return (
        "在给定 ACC 仿真器上调参。提交 pid_speed 和 pid_distance 两个对象，每个含 kp,ki,kd，绝对值≤10000。按原输入复演150秒，前30秒 3→27 m/s 用时<10s、峰值<31.5，25–30秒均速距30小于0.5。30–60秒 follow 间距≥0.9(10+1.5v)，50–60秒至少5个跟车采样且距离 MAE<2m。全程距离>5m、加速度[-8,3]、速度非负。",
        test,
        ref,
        {k: dict.fromkeys(v, 0) for k, v in ref.items()},
    )


def tension(t, d):
    _, _, sim, config, script, *_ = raw(t)
    put(d, "system_config.json", config)
    put(d, "r2r_simulator.py", sim)
    ns = {"__name__": "trusted"}
    exec(sim, ns)
    code = script.decode().split("<< 'EOF'\n")[1].split("def main(")[0]
    exec(code.replace("from r2r_simulator import R2RSimulator", ""), ns)

    def model():
        with tempfile.TemporaryDirectory(dir=W) as td:
            p = Path(td) / "config.json"
            p.write_bytes(config)
            return ns["R2RSimulator"](str(p))

    ref = ns["design_controller"](model())

    def test(x):
        check(
            isinstance(x, dict)
            and type(x.get("horizon_N")) is int
            and 3 <= x["horizon_N"] <= 30
        )
        A, B = [array(x[k], np.shape(ref[k])) for k in ["A_matrix", "B_matrix"]]
        check(
            np.max(abs(A - ref["A_matrix"])) < 0.01
            and np.max(abs(B - ref["B_matrix"])) < 0.001,
            "线性化不符",
        )
        q, r = array(x["Q_diag"], (12,)), array(x["R_diag"], (6,))
        check(min(*q, *r) > 0)
        K = array(x["K_lqr"], (6, 12))
        m = model()
        try:
            gain = ns["compute_lqr_gain"](A, B, np.diag(q), np.diag(r), m.dt)
        except np.linalg.LinAlgError:
            raise Invalid("无法稳定")
        check(np.allclose(K, gain, rtol=1e-4, atol=1e-5), "反馈增益不符")
        state = np.random.get_state()
        try:
            np.random.seed(42)
            log = ns["run_control_loop"](m, x)
        finally:
            np.random.set_state(state)
        met = ns["calculate_metrics"](log, m.get_reference(499)[0])
        check(
            met["steady_state_error"] < 2
            and met["settling_time"] < 4
            and met["max_tension"] < 50
            and met["min_tension"] > 5,
            "张力目标未满足",
        )
        return result(
            "张力 MAE %.4f N，稳定 %.2f s"
            % (met["steady_state_error"], met["settling_time"])
        )

    bad = copy.deepcopy(ref)
    bad["A_matrix"][0][0] += 1
    return (
        "按 system_config.json 与原模拟器设计六段卷材控制器，第三段0.5秒由20变44N。提交对象 horizon_N (3..30整数)、Q_diag(12)、R_diag(6)正权重数组、初始参考点 Euler 离散 A_matrix(12×12)、B_matrix(12×6)，绝对误差分别<0.01、0.001；连续 CARE 增益 K_lqr(6×12)，相对1e-4 绝对1e-5。采用原参考的无限时域反馈 u_ref-K(x滤波-x_ref)，速度 EMA 新值权0.05、张力不滤波，种子42复演5.1s，张力严格(5,50)N，末20% MAE<2N，第三段进入±1.2N稳定时间<4s。",
        test,
        ref,
        bad,
    )


def gymcar(t, d):
    import gymnasium as gym

    env = gym.make(t["source_id"])
    cont = "Continuous" in t["source_id"]
    limit = env.spec.max_episode_steps
    s, _ = env.reset(seed=42)
    prompt = f"Gymnasium 1.1.1 {t['source_id']}，reset(seed=42)，初态 {s.tolist()}。按官方动力学，v'=clip(v+推力−0.0025cos(3x),±0.07)，x'=clip(x+v',−1.2,0.6)，撞左壁时负速度归零。速度非负并到达山顶，提交最多 {limit} 步的动作数组。"
    ref = []
    for _ in range(limit):
        u = (1 if s[1] >= 0 else -1) if cont else (2 if s[1] >= 0 else 0)
        ref.append(u)
        s, _, done, _, _ = env.step([u] if cont else u)
        if done:
            break

    def run(x):
        check(isinstance(x, list) and 0 < len(x) <= limit)
        arr = array(x, (len(x),))
        check(
            max(abs(arr)) <= 1
            if cont
            else all(type(i) is int and i in (0, 1, 2) for i in x)
        )
        env.reset(seed=42)
        reward = 0
        for i, u in enumerate(x, 1):
            _, r, done, _, _ = env.step([u] if cont else u)
            reward += r
            if done:
                return result(
                    f"{i}步，总奖励{reward:.4f}",
                    100 * reward / 90 if cont else 100 * 110 / i,
                )
        raise Invalid("未到终点")

    return (
        prompt
        + (
            "连续标量[-1,1]，推力=动作×0.0015，终点x≥0.45，奖励为到达100减去每步0.1×动作平方，到达后按总奖励/90×100计。"
            if cont
            else "整数0左1空2右，推力=(动作−1)×0.001，终点x≥0.5，到达后按110/步数×100计。"
        )
        + "截断到0..100，未到零分。",
        run,
        ref,
        [0 if cont else 1] * limit,
    )


@lru_cache(1)
def sustain(sha):
    wheel = W / "sustaingym-0.1.7-py3-none-any.whl"
    verified(wheel, sha)
    sys.path.insert(0, str(wheel))
    import sustaingym.envs.building.utils as utils
    from sustaingym.envs.building import BuildingEnv
    from sustaingym.data.utils import read_to_stringio

    utils.read_to_stringio = lambda p: read_to_stringio(p.replace(chr(92), "/"))
    return BuildingEnv, utils.ParameterGenerator


@lru_cache(2)
def thermal(name, sha):
    env, params = sustain(sha)
    with contextlib.redirect_stdout(io.StringIO()):
        return params(name, "Hot_Dry", "Tucson")


def building(t, d):
    env, _ = sustain(t["sha"])
    e = env(copy.deepcopy(thermal(t["source_id"].split("/")[1], t["sha"])))
    state, _ = e.reset(seed=42)
    n = e.n
    steps = e.episode_len
    A = e.A_d
    B = e.BD_d[:, 3:-1]
    if np.any(e.BD_d[:, 0]):
        raise RuntimeError("occupied building")
    ix = np.arange(e.epoch, e.epoch + steps)
    forcing = (
        np.column_stack([e.ground_temp[ix], e.out_temp[ix], e.ghi[ix]])
        @ e.BD_d[:, [1, 2, -1]].T
    )
    data = dict(A=A, B=B, weather=forcing, initial=state[:n], target=e.target)
    put(d, "thermal.json", dump({k: v.tolist() for k, v in data.items()}))
    ref = []
    for w in forcing:
        u = np.clip(np.linalg.solve(B, e.target - A @ state[:n] - w), -1, 1)
        ref.append(u.tolist())
        state = e.step(u)[0]

    def simulate(actions):
        u = array(actions, (steps, n))
        check(np.max(abs(u)) <= 1, "设备输入越界")
        e.reset(seed=42)
        for row in u:
            s, _, _, _, info = e.step(row)
            check(np.isfinite(s).all(), "温度无效")
        parts = info["reward_breakdown"]
        return -parts["comfort_level"], -parts["power_consumption"]

    base = sum(simulate(ref))

    def test(x):
        c, p = simulate(x)
        return result(
            f"舒适度罚值 {c:.4f}，功率罚值 {p:.4f}", 100 * base / max(c + p, 1e-12)
        )

    return (
        f"SustainGym 0.1.7 {t['source_id']}，Tucson Hot_Dry seed=42，300秒/步。按 thermal.json 递推 x'=A x+B u+weather[t]，x从initial开始，目标target为22°C。交{steps}行×{n}区的二维数组，每项为[-1,1]内归一化冷热功率，正为加热。最小化逐步累加的0.999||x'-target||₂+0.024||u||₂。原环境复演，得100×基准代价/代价，封顶100。",
        test,
        ref,
        [[2] * n] * steps,
    )


def prediction(t, d):
    import pandas as pd
    from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
    from sklearn.metrics import f1_score

    fault = t["topic"] == "IND-07"
    with zipfile.ZipFile(
        io.BytesIO(verified(W / ("maintenance" if fault else "energy"), t["sha"]))
    ) as z:
        if fault:
            df = pd.read_csv(z.open("ai4i2020.csv"))
            x = df.iloc[:, 2:8].copy()
            x["Type"] = x.Type.map({"L": 0, "M": 1, "H": 2})
            y = df["Machine failure"]
        else:
            df = pd.read_excel(
                io.BytesIO(z.read("ENB2012_data.xlsx")), engine="openpyxl"
            ).iloc[:768]
            x = df.iloc[:, :8]
            y = df[t["source_id"][-2:]]
    ix = np.random.default_rng(42).permutation(len(y))
    a, b = np.split(ix, [int(0.8 * len(y))])
    put(d, "train.csv", pd.concat([x, y], axis=1).iloc[a].to_csv(index=False).encode())
    put(d, "test.csv", x.iloc[b].to_csv(index=False).encode())
    model = (RandomForestClassifier if fault else RandomForestRegressor)(
        random_state=42, n_estimators=64, n_jobs=1
    )
    ref = model.fit(x.iloc[a], y.iloc[a]).predict(x.iloc[b]).tolist()

    def metric(v):
        return (
            f1_score(y.iloc[b], v, zero_division=0)
            if fault
            else np.mean(abs(y.iloc[b] - v))
        )

    base = metric(ref)

    def test(v):
        p = array(v, (len(b),))
        check(np.isin(p, [0, 1]).all() if fault else (p >= 0).all())
        m = metric(p)
        return result(
            f"{'F1' if fault else 'MAE'} {m:.5f}，基准 {base:.5f}",
            100 * (m / base if fault else base / max(m, 1e-12)),
        )

    return (
        "根据 train.csv 末列目标训练，按 test.csv 行序提交一维预测数组。"
        + (
            "预测机器故障0/1，Type L/M/H 编为0/1/2，得分100×正类F1/基准F1。"
            if fault
            else "预测非负建筑仿真负荷，X1..8依次是紧凑度、表面积、墙面积、屋顶面积、高度、朝向、玻璃面积占比、玻璃分布，得分100×基准MAE/MAE。"
        )
        + "基准为64树随机森林 seed=42，满分100。",
        test,
        ref,
        [-1] * len(b),
    )


def batch(t, d):
    if t["id"] == "ind-nd-62":
        opt = math.log(5) / 0.4

        def conc(time):
            return 2.5 * (math.exp(-0.1 * time) - math.exp(-0.5 * time))

        def stop(x):
            time, c = array(x, (2,))
            check(time >= 0 and abs(c - conc(time)) <= 1e-5, "时间或浓度不符")
            return result(f"浓度 {conc(time):.7f} mol/L", 100 * conc(time) / conc(opt))

        return (
            "ND Pyomo Cookbook 6.2：40 L 等温批次，初始 A=2 mol/L，B=C=0，一级串联 A→B→C，速率常数依次 0.5、0.1 /min。选择使B浓度最高的停止时刻。提交 [非负分钟数,该时刻B浓度 mol/L]，复算误差≤1e-5，按复算浓度与解析最大值之比×100。",
            stop,
            [opt, conc(opt)],
            [-1, 1],
        )

    def yield_b(x):
        check(isinstance(x, list) and 1 <= len(x) <= 1000)
        ts = array(x, (len(x),))
        check(min(ts) >= 298 and max(ts) <= 398, "温度越界")
        a, b = 1.0, 0.0
        steps = math.ceil(1000 / len(ts))
        h = 1 / (steps * len(ts))
        for temp in ts:
            k = 4000 * math.exp(-2500 / temp)
            loss = 620000 * math.exp(-5000 / temp)
            for _ in range(steps):

                def rate(u, v):
                    return k * (a / (1 + u * k * a)) ** 2 - loss * v

                p = rate(0, b)
                q = rate(h / 2, b + h * p / 2)
                r = rate(h / 2, b + h * q / 2)
                s = rate(h, b + h * r)
                b += h * (p + 2 * q + 2 * r + s) / 6
                a /= 1 + h * k * a
                check(min(a, b, 1 - a - b) >= -1e-9)
        return b

    ref = [390, 370, 355, 345, 338, 332, 327, 323, 320, 318]
    base = yield_b(ref)

    def test(x):
        y = yield_b(x)
        return result(f"终点 B={y:.6f}，基准 {base:.6f}", 100 * y / base)

    return (
        "APMonitor BatchReactor，初态(A,B,C)=(1,0,0)，t∈[0,1]，最大化 B(1)。A′=-kA²，B′=kA²-lB，C=1-A-B，k=4000exp(-2500/T)，l=620000exp(-5000/T)。交1至1000段等长恒温数组，298≤T≤398 K。A解析，B用RK4，每段 ceil(1000/段数)步，非负容差1e-9。得分100×收率/可行基准，封顶100。",
        test,
        ref,
        [399],
    )


def problem(task_id, d=None):
    t = TASKS[task_id]
    f = {
        "01": sphere,
        "02": cad,
        "03": cruise if task_id.endswith("cruise-control") else gymcar,
        "04": power,
        "05": power,
        "06": building if t["source_id"].startswith("BuildingEnv/") else prediction,
        "07": prediction,
        "08": schedule,
        "09": tension if task_id.endswith("mpc-control") else batch,
    }[t["topic"][-2:]]
    return f(t, d)


def filename(i):
    return "answer.step" if TASKS[i]["topic"] == "IND-02" else "answer.json"


def prepare(task_id, workdir):
    prompt = problem(task_id, Path(workdir))[0]
    return prompt + " 只交 " + filename(task_id) + "。"


def unique(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs), "重复键")
    return obj


def grade(task_id, workdir):
    test = problem(task_id)[1]
    p = Path(workdir) / filename(task_id)
    try:
        check(
            not getattr(p, "is_junction", lambda: False)()
            and p.is_file()
            and not p.is_symlink()
            and p.stat().st_size <= 16000000,
            "缺交或文件不合规",
        )
        b = p.read_bytes()
        with np.errstate(all="raise"):
            return test(
                b if p.suffix == ".step" else json.loads(b, object_pairs_hook=unique)
            )
    except Invalid as e:
        return result(str(e), 0)
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        ArithmeticError,
        RecursionError,
    ):
        return result("无效数据", 0)


def selftest(task_id):
    with tempfile.TemporaryDirectory(dir=W) as tmp:
        d = Path(tmp)
        prepare(task_id, d)
        _, _, ref, bad = problem(task_id)
        p = d / filename(task_id)
        out = {}
        for label, x in [("empty", None), ("reference", ref), ("invalid", bad)]:
            if x is not None:
                p.write_bytes(x if isinstance(x, bytes) else dump(x))
            out[label] = grade(task_id, d)
            if (
                out[label]["score"] < (90 if "mountaincar" in task_id else 99.99999)
                if label == "reference"
                else out[label]["score"] != 0
            ):
                raise AssertionError((task_id, out))
        return out


if __name__ == "__main__":
    import traceback

    failed = []
    for i in sys.argv[1:] or TASKS:
        try:
            print(i, selftest(i)["reference"], flush=True)
        except Exception:
            failed.append(i)
            traceback.print_exc()
    if failed:
        sys.exit(1)
