"""MED adapter. Only trusted benchmark scripts may run on host."""

import csv
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
CACHE = ROOT / "领域开发/MED"
BANK = ROOT / "题库说明/专项题库初版"
A = ROOT / "题库说明/逐题验收"
sys.path.insert(0, str(CACHE / "deps"))


def load(p):
    return json.loads(p.read_bytes())


def rows():
    for file in sorted((BANK / "分领域/媒体与内容制作").glob("*.csv")):
        with file.open(encoding="utf-8-sig", newline="") as f:
            yield from csv.DictReader(f)


R = {r["题号"]: r for r in rows()}
E = load(A / "extras.json")
D = load(A / "rows.json")


def raw(url):
    return A / "raw" / (hashlib.sha256(url.encode()).hexdigest()[:24] + ".bin")


def original(k, suffix):
    return raw(next(u for u in E[k] if u.endswith("/" + suffix)))


def task(i):
    return next(t for t in load(HERE / "tasks.json") if t["id"] == i)


def source(t):
    return CACHE / t["asset"]


def video(t):
    return next(
        r for r in load(CACHE / "action_count.json") if r["video"] == t["asset"]
    )


def speech(t):
    import duckdb

    with duckdb.connect(config={"threads": 1}) as db:
        return db.execute(
            "select audio.bytes,text from read_parquet(?) where id=?",
            [str(next(CACHE.glob("validation*.parquet"))), t["source_id"]],
        ).fetchone()


def copy(src, dest, digest=None):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if digest and hashlib.sha256(src.read_bytes()).hexdigest() != digest:
        raise RuntimeError(str(src))
    shutil.copyfile(src, dest)


def prepare(task_id, workdir):
    w = Path(workdir).resolve()
    w.mkdir(parents=True, exist_ok=True)
    if any(w.iterdir()):
        raise ValueError("empty workdir required")
    t = task(task_id)
    if "asset" not in t:
        raise NotImplementedError(t["blocker"])
    k = t["source_id"]
    topic = t["topic"]
    prompt = R.get(k, {}).get("题面或任务说明", "")
    (w / "output").mkdir()
    if topic in ("MED-02", "MED-03"):
        for name, h in t["clips"].items():
            copy(source(t) / name, w / "materials" / name, h)
        (w / "work").mkdir()
    elif topic == "MED-04":
        copy(source(t), w / "materials/source.mp4", t["sha256"])
        if "input/film.mp4" in prompt:
            copy(source(t), w / "input/film.mp4")
    elif topic == "MED-08":
        for u in E[k]:
            for part, dest in [
                ("inputs", "inputs"),
                ("public-inputs", "inputs"),
                ("starter", "output"),
            ]:
                sep = "/environment/" + part + "/"
                if sep in u and raw(u).exists():
                    copy(raw(u), w / dest / u.split(sep)[1])
        shutil.copytree(CACHE / "remotion/node_modules", w / "output/node_modules")
        for x in load(original(k, "public-inputs/materials.json"))["entries"]:
            p = w / x["path"].removeprefix("/workspace/")
            if x["status"] == "registered":
                copy(CACHE / x["sha256"], p, x["sha256"])
            if hashlib.sha256(p.read_bytes()).hexdigest() != x["sha256"]:
                raise RuntimeError(p)
    elif topic == "MED-05":
        (w / "audio.flac").write_bytes(speech(t)[0])
        return "LibriSpeech dev-clean ASR. Transcribe audio.flac verbatim in English to answer.txt. Use uppercase words without punctuation except apostrophes."
    elif k.startswith("AV:byu-"):
        copy(source(t), w / "materials/match.mp4", t["sha256"])
        (w / "work").mkdir()
    elif k.startswith("Area_"):
        for name, h in t["files"].items():
            copy(source(t) / name, w / name, h)
        return "S3DIS semantic segmentation. Predict one integer class per point in coord.npy (XYZ), color.npy (RGB), in original order. Save segment.npy as an N-element integer array. IDs 0–12 in order: ceiling, floor, wall, beam, column, window, door, table, chair, sofa, bookcase, board, clutter. Room mIoU on classes with nonempty union."
    elif topic == "MED-06":
        r = video(t)
        copy(source(t), w / "video.mp4", t["sha256"])
        return (
            "MVBench — video.mp4\n"
            + r["question"]
            + "\n"
            + "\n".join(r["candidates"])
            + "\nWrite the selected number only to answer.txt."
        )
    elif topic == "MED-07":
        copy(original(k, "data/object.js"), w / "data/object.js")
        copy(CACHE / "obj/package.json", w / "package.json")
        shutil.copytree(CACHE / "obj/node_modules/three", w / "node_modules/three")
    elif topic == "MED-09":
        copy(A / "project6/cm" / D[k]["InputFigure"], w / "input.png")
        return (
            D[k]["Instruction"]
            + "\nReference: input.png. Save executable Python in answer.py. Leave the final Matplotlib figure open for inspection (Agg)."
        )
    return (
        prompt.replace("/root/", "./").replace("/workspace/", "./")
        + "\nUse the working directory as /workspace and /root."
    )


def result(s, detail):
    return {"score": round(max(0, min(100, float(s))), 4), "detail": detail}


def duration(p):
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-f",
            "mov",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(p),
        ],
        check=False,
        capture_output=True,
        timeout=15,
    )
    if out.returncode:
        return 0
    try:
        return float(out.stdout)
    except ValueError:
        return 0


def judge(t):
    p = original(t["source_id"], "tests/judge.py")
    data = p.read_bytes()
    if hashlib.sha256(data).hexdigest() != t["judge_hash"]:
        raise RuntimeError("judge changed")
    ns = {"__name__": "med_original", "__file__": str(p)}
    exec(compile(data, str(p), "exec"), ns)  # noqa: S102 - pinned upstream judge only
    return ns


def edit(t, w):
    j = judge(t)
    for name, h in t["clips"].items():
        if hashlib.sha256((source(t) / name).read_bytes()).hexdigest() != h:
            raise RuntimeError("source changed")
    p = w / "output/solution.json"
    m = w / "output/solution.mp4"
    if (
        not p.is_file()
        or not m.is_file()
        or p.stat().st_size > 65536
        or m.stat().st_size > 200000000
    ):
        return result(0, "缺少或超限")
    try:
        seq = load(p)["segments"]
        if not isinstance(seq, list) or not 0 < len(seq) <= len(t["clips"]):
            raise ValueError
        last = 0
        for x in seq:
            name = str(x["source"]).removesuffix(".mp4") + ".mp4"
            if name not in t["clips"]:
                raise ValueError
            if not isinstance(x["output"], list) or not isinstance(
                x["source_range"], list
            ):
                raise TypeError
            a, b = x["output"]
            c, d = x["source_range"]
            if not all(
                type(v) in (float, int) and math.isfinite(v) for v in (a, b, c, d)
            ):
                raise ValueError
            length = t["duration"][name]
            if (
                b <= a
                or abs(a - last) > 0.003
                or abs(c) > 0.04
                or abs(d - length) > 0.08
                or abs(b - a - length) > 0.08
            ):
                raise ValueError
            last = b
        if abs(duration(m) - last) > 0.15:
            raise ValueError
    except (KeyError, TypeError, ValueError, OverflowError, RecursionError):
        return result(0, "来源或时间边界无效")
    if len({str(x["source"]).removesuffix(".mp4") for x in seq}) != len(seq):
        return result(0, "重复片段")
    r = j["score"](p, m, source(t))
    return result(
        100 * r["reward"],
        "原判分器 SSIM 与顺序核验 " + str(r["details"].get("reason", ""))[:50],
    )


def vertices(p):
    import numpy as np

    v = []
    with p.open(encoding="utf8") as f:
        for line in f:
            if line.startswith("v "):
                x, y, z = line.split()[1:4]
                v.append([float(x), float(y), float(z)])
    return np.array(v)


def chart(t, p):
    import importlib.util

    import numpy as np

    spec = importlib.util.spec_from_file_location("med_chart", HERE / "chart.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    a = load(CACHE / (D[t["source_id"]]["ExampleID"] + ".ref"))
    b = mod.render(p.read_bytes())
    if not b:
        return result(0, "未生成图表")
    try:
        ok = len(a[1]) == len(b[1]) and np.allclose(a[1], b[1], atol=0.001)
        shape = a[0] == b[0]
        rgb = lambda s: np.frombuffer(bytes.fromhex(s), dtype="uint8").astype(float)
        diff = np.mean(abs(rgb(a[2]) - rgb(b[2])))
        return result(
            50 * ok + 20 * shape + 30 * max(0, 1 - diff / 30),
            f"数据 {ok} 结构 {shape} RGB MAE {diff:.2f}",
        )
    except (ValueError, TypeError, IndexError, KeyError):
        return result(0, "图表数据无效")


def grade(task_id, workdir):
    t = task(task_id)
    if t["status"] != "ready":
        raise NotImplementedError(t["status"])
    w = Path(workdir).resolve()
    p = w / t["deliverable"]
    for f in [p, w / "output", w / "output/solution.mp4"]:
        if f.is_symlink() or not f.resolve().is_relative_to(w):
            return result(0, "路径无效")
    if not p.is_file() or p.stat().st_size > 20000000:
        return result(0, "无有效交付")
    topic = t["topic"]
    if topic in ("MED-02", "MED-03"):
        return edit(t, w)
    if topic == "MED-09":
        if p.stat().st_size > 500000:
            return result(0, "脚本过大")
        return chart(t, p)
    if t["source_id"].startswith("Area_"):
        import numpy as np

        a = np.load(source(t) / "segment.npy").ravel()
        try:
            with p.open("rb") as f:
                if f.read(6) != b"\x93NUMPY":
                    return result(0, "需要 NPY")
            b = np.load(p, allow_pickle=False, mmap_mode="r")
            if (
                b.shape not in ((a.size,), (a.size, 1))
                or b.dtype.kind not in "iu"
                or b.min() < 0
                or b.max() > 12
            ):
                return result(0, "标签范围或数量错误")
        except (OSError, ValueError, OverflowError, EOFError):
            return result(0, "NPY 无效")
        m = np.bincount(13 * a + b.ravel().astype(int), minlength=169).reshape(13, 13)
        union = m.sum(0) + m.sum(1) - m.diagonal()
        return result(
            100 * (m.diagonal()[union > 0] / union[union > 0]).mean(), "S3DIS 单室 mIoU"
        )
    if t["source_id"].startswith("AV:byu-"):
        if p.stat().st_size > 1000000:
            return result(0, "超限")
        script = original(t["source_id"], "tests/judge.py")
        if hashlib.sha256(script.read_bytes()).hexdigest() != t["judge_hash"]:
            raise RuntimeError("judge changed")
        with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
            dest = Path(tmp) / "reward.json"
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-X",
                    "utf8",
                    script,
                    "--solution",
                    p,
                    "--reward-json",
                    dest,
                    "--reward-txt",
                    dest.with_suffix(".txt"),
                ],
                cwd=tmp,
                timeout=25,
                check=True,
            )
            return result(load(dest)["reward"] * 100, "原判分器 拦网事件 F1")
    if topic == "MED-07":
        from scipy.spatial import cKDTree

        a = vertices(CACHE / "obj/truth/object.obj")
        try:
            b = vertices(p)
            cd = cKDTree(a).query(b)[0].mean() + cKDTree(b).query(a)[0].mean()
        except ValueError:
            return result(0, "OBJ 顶点无效")
        return result(100 * (cd < 1e-5), f"Chamfer {cd:.6g}")
    if p.stat().st_size > 4096:
        return result(0, "文本超限")
    s = p.read_text(encoding="utf-8-sig", errors="replace").strip()
    if topic == "MED-06":
        return result(100 * (s == video(t)["answer"]), "MVBench 选项精确匹配")
    a = speech(t)[1].split()
    b = re.findall("[A-Z']+", s.upper())
    d = list(range(len(b) + 1))
    for i, x in enumerate(a):
        r = [i + 1]
        for j, y in enumerate(b):
            r.append(min(r[-1] + 1, d[j + 1] + 1, d[j] + (x != y)))
        d = r
    return result(100 * (1 - d[-1] / len(a)), f"WER {d[-1]}/{len(a)}")


def reference(t, w):
    p = w / t["deliverable"]
    topic = t["topic"]
    if topic in ("MED-02", "MED-03"):
        j = judge(t)
        names = [
            x.removesuffix(".mp4") + ".mp4"
            for x in j.get("CORRECT_ORDER", j.get("CORRECT_PICKS"))
        ]
        seq = []
        start = 0.0
        for name in names:
            d = t["duration"][name]
            seq.append(
                {
                    "output": [round(start, 3), round(start + d, 3)],
                    "source": name[:-4],
                    "source_range": [0, round(d, 3)],
                }
            )
            start += d
        p.write_text(json.dumps({"segments": seq}))
        (w / "materials/list.txt").write_text(
            "".join("file " + x + "\n" for x in names)
        )
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-i",
                "list.txt",
                "-c",
                "copy",
                "../output/solution.mp4",
            ],
            cwd=w / "materials",
            check=True,
            timeout=90,
        )
    elif t["source_id"].startswith("Area_"):
        copy(source(t) / "segment.npy", p)
    elif t["source_id"].startswith("AV:byu-"):
        import ast

        s = original(t["source_id"], "solution/solve.sh").read_text(encoding="utf8")
        events = ast.literal_eval(s.split("EVENTS = ")[1].split("]" + chr(10))[0] + "]")
        p.write_text(json.dumps({"events": events}))
    elif topic == "MED-07":
        copy(CACHE / "obj/oracle/object.obj", p)
    elif topic == "MED-09":
        copy(A / "project6/cm" / D[t["source_id"]]["GroundTruthFigureCode"], p)
    elif topic == "MED-05":
        p.write_text(speech(t)[1])
    else:
        p.write_text(video(t)["answer"])


def selftest(task_id):
    start = time.monotonic()
    t = task(task_id)
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        w = Path(tmp)
        scores = {}

        def check(name):
            scores[name] = grade(task_id, w)["score"]

        check("empty")
        if not prepare(task_id, w):
            raise RuntimeError(task_id)
        check("unchanged")
        reference(t, w)
        check("reference")
        p = w / t["deliverable"]
        topic = t["topic"]
        if topic in ("MED-02", "MED-03"):
            doc = load(p)
            seq = doc["segments"]
            seq[-1]["output"][1] += 2
            p.write_text(json.dumps(doc))
            check("boundary")
            seq[-1]["output"][1] -= 2
            seq[0]["source"], seq[-1]["source"] = seq[-1]["source"], seq[0]["source"]
            p.write_text(json.dumps(doc))
        elif topic == "MED-09":
            b = p.read_bytes()
            p.write_bytes(
                b.replace(b"40, 15, 30, 5, 10", b"10, 15, 30, 5, 40")
                .replace(
                    b"genres, number_of_games,",
                    b"genres, list(reversed(number_of_games)),",
                )
                .replace(b"income, education_level,", b"income[::-1], education_level,")
            )
        elif t["source_id"].startswith("Area_"):
            import numpy as np

            np.save(p, (np.load(p) + 1) % 13)
        elif t["source_id"].startswith("AV:byu-"):
            doc = load(p)
            for event in doc["events"]:
                event["score_after"] = "0-0"
            p.write_text(json.dumps(doc))
        elif topic == "MED-07":
            p.write_text("\n".join(f"v {x} {z} {-y}" for x, y, z in vertices(p)))
        elif topic == "MED-05":
            p.write_text("WRONG")
        else:
            p.write_text(
                next(x for x in video(t)["candidates"] if x != video(t)["answer"])
            )
        check("wrong")
        scores["seconds"] = round(time.monotonic() - start, 2)
        if (
            scores["reference"] < 99
            or scores["empty"]
            or scores["unchanged"]
            or scores["wrong"] >= 99.99
            or scores.get("boundary")
        ):
            raise AssertionError(scores)
        return scores
