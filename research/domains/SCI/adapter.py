"""SCI domain offline interface. Never import a submission on the host."""

import ast
import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
BASE = Path(os.environ.get("SHU_SCI_ROOT", HERE.parents[3]))
AUDIT = BASE / "题库说明/逐题验收"
CACHE = BASE / "领域开发/SCI"
TASKS = {t["id"]: t for t in json.loads((HERE / "tasks.json").read_bytes())}


def checked(file, digest):
    data = file.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise RuntimeError(f"SCI 素材不匹配 {file.name}")
    return data


def load(key):
    task = TASKS[key]
    return json.loads(checked(CACHE / (key + ".json"), task["snapshot"]))


def archive(out, name, data):
    name = name.encode() + b"\0"
    header = (
        b"070701"
        + b"".join(
            ("%08x" % x).encode()
            for x in [1, 0o100644, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(name), 0]
        )
        + name
    )
    out.write(header + bytes(-len(header) % 4) + data + bytes(-len(data) % 4))


def vm(code, tests):
    # Keep every target on the host. Only test inputs and expressions enter the VM.
    cases = []
    for source, _ in tests:
        tree = ast.parse(source)
        expr = tree.body.pop().test
        value = expr.args[0] if isinstance(expr, ast.Call) else expr.left
        cases.append((ast.unparse(tree), ast.unparse(value)))
    guest = (
        """
import numpy as np, json, signal
print('SCI_BOOT', flush=True)
signal.alarm(60)
scope = {'np':np}
try:
    exec(open('/work/sub.py').read(),scope)
except BaseException:
    scope = {}
for prefix, expr in %r:
    try:
        env=scope.copy()
        exec(prefix,env)
        result=json.dumps(np.asarray(eval(expr,env)).tolist(),allow_nan=False)
    except BaseException:
        result='null'
    print('SCI_VALUE'+result,flush=True)
"""
        % cases
    )
    linux = AUDIT / "linux5"
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        img = Path(tmp) / "test.img"
        shutil.copyfile(CACHE / "base.img", img)
        with img.open("ab") as out:
            archive(out, "work/start.py", guest.encode())
            archive(out, "work/sub.py", code)
            archive(out, "TRAILER!!!", b"")
        shutil.copyfile(linux / "vmlinuz-virt", Path(tmp) / "kernel")
        shutil.copyfile(linux / "qemu/share/bios-256k.bin", Path(tmp) / "bios-256k.bin")
        for rom in ("linuxboot_dma.bin", "kvmvapic.bin"):
            shutil.copyfile(linux / "qemu/share" / rom, Path(tmp) / rom)
        command = [
            linux / "qemu/qemu-system-x86_64.exe",
            "-L",
            ".",
            "-machine",
            "pc,accel=tcg",
            "-cpu",
            "max",
            "-m",
            "640",
            "-nodefaults",
            "-no-user-config",
            "-no-reboot",
            "-display",
            "none",
            "-monitor",
            "none",
            "-serial",
            "stdio",
            "-nic",
            "none",
            "-kernel",
            "kernel",
            "-initrd",
            "test.img",
            "-append",
            "console=ttyS0 panic=-1 quiet loglevel=3 random.trust_cpu=on",
        ]
        proc = subprocess.run(
            command,
            cwd=tmp,
            capture_output=True,
            timeout=150,
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    if b"SCI_BOOT" not in proc.stdout:
        raise RuntimeError(proc.stdout[-550:])
    lines = re.findall(rb"SCI_VALUE([^\r\n]+)", proc.stdout)
    hits = 0
    if len(lines) == len(tests):
        for line, (_, expected) in zip(lines, tests):
            try:
                a = np.asarray(json.loads(line))
                if a.dtype.kind in "bifu" and a.shape == np.shape(expected):
                    hits += int(np.allclose(a, expected, rtol=1e-5, atol=1e-8))
            except (ValueError, TypeError, RecursionError, OverflowError):
                pass
    return result(100 * hits / len(tests), f"{hits}/{len(tests)}")


def result(score, detail):
    return {"score": float(score), "detail": detail}


def solution(key, d):
    extra = {
        "sci-sci-35": """
def ground_state_wavelength(L,mr):
    return 8*mr*9.109e-31*3e8*L**2*1e-9/6.626e-34

def generate_quadratic_combinations(x,y,z,N):
    i,j,k = np.mgrid[1:N+1,1:N+1,1:N+1]
    return np.sort((x*i*i+y*j*j+z*k*k).ravel())[:N]

def absorption(mr,a,b,c,N):
    e = generate_quadratic_combinations(*(1/ground_state_wavelength(t,mr) for t in (a,b,c)), N+1)
    return 1/(e[1:]-e[0])
""",
        "sci-sci-42": """
def gain(nw,Gamma_w,alpha,L,R1,R2):
    return (alpha-np.log(R1*R2)/(2*L))/(nw*Gamma_w)

def current_density(gw,g0,J0):
    return J0*np.exp(gw/g0-1)

def threshold_current(nw,Gamma_w,alpha,L,R1,R2,g0,J0,eta,w):
    return nw*w*L*current_density(gain(nw,Gamma_w,alpha,L,R1,R2),g0,J0)/eta
""",
    }
    return (d["gold"] + extra.get(key, "")).encode()


def prepare(task_id, workdir):
    d = load(task_id)
    if any(workdir.iterdir()):
        raise ValueError("需要空目录")
    if "images" in d:
        import base64

        for name, encoded in d["images"].items():
            (workdir / name).write_bytes(base64.b64decode(encoded))
        return (
            f"Mars-Bench {TASKS[task_id]['source_id']} 测试影像。逐张分割火星{d['target']}。"
            "按每张输入的文件主名写同尺寸 .npy 掩膜，NPY v1，uint8，C 顺序，目标为1，背景为0。"
            "按四张图的前景交并比等权平均，缺件计零。"
        )
    if "split" in d:
        options = "A/B/C/D" if d["split"] == "multiple_choice" else "True/False"
        return d["prompt"] + f"\nReturn a JSON string ({options}) in answer.json."
    for name, (url, digest) in d["inputs"].items():
        f = AUDIT / "raw" / (hashlib.sha256(url.encode()).hexdigest()[:24] + ".bin")
        dest = (workdir / "input" if task_id.startswith("sci-kra-") else workdir) / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(checked(f, digest))
    if "history" in d:
        start = date.fromisoformat(d["start"])
        with (workdir / "history.csv").open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["date", "target"])
            for j, x in enumerate(d["history"]):
                writer.writerow([start + timedelta(days=j), x])
        return (
            f"GIFT-Eval solar/D/short {TASKS[task_id]['source_id']} 首窗。仅根据 history.csv "
            f"预测从 {start + timedelta(days=j + 1)} 开始连续30日的发电序列。"
            "将按日期升序的30个有限数值作为 JSON 数组写入 answer.json。"
            "以最后7天循环的 MAE 为基线，得分为 max(0,100×(1−MAE/基线))。"
        )
    prompt = d["prompt"].replace("/root/", "./").replace("/app/", "./")
    if "tests" in d:
        prompt = prompt.replace("def reciprocal():", "def reciprocal(*arg):")
        return (
            prompt
            + "\nSubmit all functions together in solution.py (Python 3.12, NumPy). All substep cases count equally."
        )
    if task_id.startswith("sci-kra-"):
        fmt = "原子值或数组，按原题的精度给出最终结果"
        if task_id.endswith("astronomy-easy-4"):
            fmt = "对象，period 为整年周期，maxima 和 minima 为升序年份数组"
        if task_id.endswith("astronomy-easy-6"):
            fmt = "按原顺序的数组，每项绝对误差不超过 0.00005"
        if task_id.endswith("hard-12"):
            fmt = "冲突总数（整数），仅此项计分"
        return (
            prompt
            + "\n输入在 input/ 下。将答案写入 answer.json，格式为 JSON "
            + fmt
            + "。"
        )
    if task_id.endswith("association"):
        prompt += "\nLocal score: one-to-one matching, F1 × 100. Include only unique times within the observation hour."
    if task_id.endswith("raman-fitting"):
        prompt += "\nInput: ./graphene.dat"
    return prompt + "\nOnly the requested data output is scored."


def table(text):
    return list(csv.DictReader(io.StringIO(text)))


def quake(text, gold):
    start = datetime(2019, 7, 4, 19)

    def times(s):
        return sorted(
            (datetime.fromisoformat(row["time"]) - start).total_seconds()
            for row in table(s)
        )

    obs = times(text)
    ref = [t for t in times(gold) if 0 <= t <= 3600]
    if not obs or len(set(obs)) != len(obs) or obs[0] < 0 or obs[-1] > 3600:
        return result(0, "空、重复或窗外事件")
    i = j = hits = 0
    while i < len(obs) and j < len(ref):
        if abs(obs[i] - ref[j]) < 5:
            i += 1
            j += 1
            hits += 1
        elif obs[i] < ref[j]:
            i += 1
        else:
            j += 1
    p = sum(any(abs(x - y) < 5 for y in ref) for x in obs) / len(obs)
    r = sum(any(abs(x - y) < 5 for x in obs) for y in ref) / len(ref)
    raw = 2 * p * r / (p + r) if p + r else 0
    return result(
        200 * hits / (len(obs) + len(ref)),
        f"匹配 {hits}，上游 F1 {raw:.4f}，阈值通过 {int(raw > 0.4) + int(raw > 0.6)}/2",
    )


def signals(text, key, gold):
    if key.endswith("association"):
        return quake(text, gold)
    rows = table(text)
    radar = key.endswith("signs")
    label, x, y = (
        ("recording_id", "heart_rate_bpm", "breathing_rate_bpm")
        if radar
        else ("approximant", "snr", "total_mass")
    )
    ref = (
        json.loads(gold)["ground_truth"]
        if radar
        else {r[label]: r for r in table(gold)}
    )
    if len(rows) != len(ref) or {r[label] for r in rows} != set(ref):
        return result(0, "编号缺失、重复或多余")
    h = b = harmonic = 0
    for row in rows:
        a, c = float(row[x]), float(row[y])
        u, v = (float(ref[row[label]][k]) for k in (x, y))
        if not math.isfinite(a + c):
            return result(0, "非有限值")
        if radar:
            if list(row) != [label, x, y] or not (
                20 < a < 220 and 3 < c < 60 and c < a
            ):
                return result(0, "列或范围错误")
            harmonic += min(abs(a - 2 * u), abs(a - u / 2)) <= 4
        h += abs(a - u) <= (3 if radar else 0.25)
        b += abs(c - v) <= (2 if radar else 0.1)
    if radar:
        count = sum(n >= t for n in (h, b) for t in (5, 7, 9, 11, 13))
        return result(
            10 * count if harmonic <= 1 else 0, f"HR {h}, BR {b}, 谐波 {harmonic}"
        )
    return result(100 * (h + b) / 6, f"SNR {h}, mass {b}")


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def expected(key, d):
    gold = d.get("gold")
    if key.endswith("astronomy-easy-4"):
        years = list(map(int, re.findall(r"\d+", gold)))
        return {"period": years[0], "maxima": years[1:6], "minima": years[6:]}
    if key.endswith("raman-fitting"):
        values = re.findall(r"_expected = ([0-9.]+)", gold)
        if len(values) != 8:
            raise RuntimeError("上游峰参数不完整")
        return {
            k: dict(
                zip(
                    ("x0", "gamma", "amplitude", "offset"),
                    map(float, values[i : i + 4]),
                )
            )
            for k, i in [("G", 0), ("2D", 4)]
        }
    return gold


def compare(key, ans, gold, d):
    if "history" in d:
        if not isinstance(ans, list) or len(ans) != 30 or not all(map(number, ans)):
            return result(0, "需要30个有限数值")

        def mae(seq):
            return sum(abs(a - b) for a, b in zip(seq, gold)) / 30

        base = mae(d["history"][-7:] * 5)
        err = mae(ans)
        return result(
            100 * max(0, 1 - err / base) if base else 100 * (err == 0),
            f"MAE {err:.6g}, weekly {base:.6g}",
        )
    if key.endswith("raman-fitting"):
        hits = 0
        for peak, params in gold.items():
            tolerances = [
                5 if peak == "G" else 0.05 * params["x0"],
                1,
                0.05 * params["amplitude"],
                0.1 * params["offset"],
            ]
            hits += all(
                number(ans[peak][k]) and abs(ans[peak][k] - v) < tol
                for (k, v), tol in zip(params.items(), tolerances)
            )
        return result(50 * hits, f"{hits}/2")
    if key.endswith("astronomy-easy-6"):
        ok = (
            isinstance(ans, list)
            and len(ans) == 2
            and all(number(x) and abs(x - y) <= 0.00005 for x, y in zip(ans, gold))
        )
    elif isinstance(gold, str):
        ok = isinstance(ans, str) and ans.strip().casefold() == gold.casefold()
    elif isinstance(gold, list):
        ok = isinstance(ans, list) and sorted(ans) == sorted(gold)
    else:
        ok = type(ans) == type(gold) and ans == gold
    return result(100 * ok, "匹配" if ok else "结果不匹配")


def output(key):
    return {
        "SCI": "solution.py",
        "SB": "detection_results.csv" if key.endswith("detection") else "results.csv",
        "TB": "dist.npy" if key.endswith("search") else "results.json",
    }.get(TASKS[key]["source_id"].split(":")[0], "answer.json")


def mask_score(root, d):
    import base64

    from PIL import Image

    scores = []
    for name, encoded in d["gold"].items():
        ref = np.asarray(Image.open(io.BytesIO(base64.b64decode(encoded))))
        file = root / (Path(name).stem + ".npy")
        if (
            file.is_symlink()
            or not file.is_file()
            or file.stat().st_size > ref.size + 4096
        ):
            return result(0, "缺少掩膜或格式无效")
        stream = io.BytesIO(file.read_bytes())
        try:
            if np.lib.format.read_magic(stream) != (1, 0):
                return result(0, "需要 NPY v1")
            shape, order, dtype = np.lib.format.read_array_header_1_0(stream)
            if shape != ref.shape or dtype != np.uint8 or order:
                return result(0, "需要原尺寸 uint8 C 顺序")
            a = np.frombuffer(stream.read(), np.uint8).reshape(shape)
            if a.max() > 1:
                return result(0, "需要二值掩膜")
        except (
            ValueError,
            EOFError,
            TypeError,
            RecursionError,
            OverflowError,
            IndexError,
        ):
            return result(0, "无效掩膜")
        scores.append(np.count_nonzero(a & ref) / np.count_nonzero(a | ref))
    return result(
        100 * np.mean(scores), "前景 IoU " + ", ".join(f"{s:.3f}" for s in scores)
    )


def grade(task_id, workdir):
    d = load(task_id)
    if "images" in d:
        return mask_score(workdir, d)
    file = workdir / output(task_id)
    if (
        file.is_symlink()
        or not file.is_file()
        or not 0 < file.stat().st_size <= 4000000
    ):
        return result(0, "未交付或文件无效")
    data = file.read_bytes()
    if "tests" in d:
        return vm(data, d["tests"])
    gold = expected(task_id, d)
    try:
        if file.suffix == ".npy":
            stream = io.BytesIO(data)
            version = np.lib.format.read_magic(stream)
            if version not in [(1, 0), (2, 0)]:
                return result(0, "NPY 版本")
            shape, _, dtype = (
                np.lib.format.read_array_header_1_0
                if version == (1, 0)
                else np.lib.format.read_array_header_2_0
            )(stream)
            if (
                shape != (150000,)
                or dtype.kind != "f"
                or len(data) - stream.tell() != 150000 * dtype.itemsize
            ):
                return result(0, "数组格式错误")
            p = np.frombuffer(data, dtype, offset=stream.tell()).astype(float)
            if not np.isfinite(p).all() or min(p) <= 0 or abs(p.sum() - 1) > 1e-6:
                return result(0, "概率无效")
            log = np.log(p * len(p))
            a, b = float((p * log).sum()), float(-log.mean())
            return result(
                100 * (max(abs(a - 10), abs(b - 10)) <= 0.001), f"KL {a:.6f}, {b:.6f}"
            )
        if file.suffix == ".csv":
            return signals(data.decode("utf-8-sig"), task_id, gold)
        return compare(task_id, json.loads(data), gold, d)
    except (
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        OverflowError,
        RecursionError,
        csv.Error,
        EOFError,
        SyntaxError,
    ):
        return result(0, "交付解析失败")


def deliver(key, root, wrong=False):
    d = load(key)
    if "images" in d:
        import base64

        from PIL import Image

        for name, encoded in d["gold"].items():
            a = np.asarray(Image.open(io.BytesIO(base64.b64decode(encoded))))
            np.save(root / (Path(name).stem + ".npy"), 1 - a if wrong else a)
        return
    f = root / output(key)
    g = expected(key, d)
    if f.suffix == ".py":
        f.write_bytes(
            b"def wrong(*a,**kw):return 0\n"
            + b"\n".join(
                name + b"=wrong"
                for name in re.findall(rb"def (\w+)\(", solution(key, d))
            )
            if wrong
            else solution(key, d)
        )
    elif f.suffix == ".npy":
        from scipy.optimize import root as solve

        def dist(z):
            x, y = z
            return np.r_[[x] * 6, y, np.full(149993, (1 - 6 * x - y) / 149993)]

        def eq(z):
            p = dist(z)
            a = np.log(p * len(p))
            return [(p * a).sum() - 10, -a.mean() - 10]

        fit = solve(eq, [0.16, 0.039955], tol=1e-12)
        np.save(f, np.ones(150000) / 150000 if wrong else dist(fit.x))
    elif f.suffix == ".csv":
        if key.endswith("signs"):
            rows = [
                dict(recording_id=k, **{col: round(val, 1) for col, val in v.items()})
                for k, v in json.loads(g)["ground_truth"].items()
            ]
        elif key.endswith("association"):
            rows = [{"time": x["time"]} for x in table(g)]
        else:
            rows = table(g)
        with f.open("w", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=list(rows[0]))
            writer.writeheader()
            for row in rows:
                if wrong:
                    if "time" in row:
                        row["time"] = "2019-07-04T19:00:00"
                    else:
                        for k in list(row)[1:]:
                            row[k] = 0
                writer.writerow(row)
    else:
        if wrong:
            if "history" in d:
                g = [x + 1e7 for x in g]
            elif key.endswith("raman-fitting"):
                for v in g.values():
                    v["gamma"] = 0
            elif isinstance(g, list):
                g = [0] * len(g)
            elif isinstance(g, dict):
                g["period"] = 0
            elif isinstance(g, str):
                g = "unknown"
            else:
                g += 1
        f.write_text(json.dumps(g), encoding="utf8")


def selftest(task_id):
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        root = Path(tmp)
        prompt = prepare(task_id, root)
        if not prompt.strip():
            raise RuntimeError("题面缺失")
        d = load(task_id)
        if "history" in d:
            rows = table((root / "history.csv").read_text())
            if (
                len(rows) != 305
                or rows[-1]["date"] != "2006-11-01"
                or [float(r["target"]) for r in rows] != d["history"]
            ):
                raise RuntimeError("预测边界错误")
        scores = {"empty": grade(task_id, root)["score"]}
        for wrong, label in [(False, "reference"), (True, "wrong")]:
            deliver(task_id, root, wrong)
            scores[label] = grade(task_id, root)["score"]
        if scores != {"empty": 0, "reference": 100, "wrong": 0}:
            raise AssertionError((task_id, scores))
        return scores


if __name__ == "__main__":
    import sys

    for key in sys.argv[1:] or TASKS:
        print(key, selftest(key), flush=True)
