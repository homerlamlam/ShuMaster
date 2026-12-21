"""Offline build from the audited local snapshots. Run from this directory."""

import hashlib
import json
import os
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[3]
A = BASE / "题库说明/逐题验收"
CACHE = BASE / "领域开发/SCI"
CACHE.mkdir(exist_ok=True, parents=True)
os.chdir(A)
sys.path.insert(0, str(A))
from h54 import p
from kra4 import P, path, tab, urls
from linux5 import Archive

sys.path[:0] = ["pkg", "sci6pkg"]
import h5py
import pyarrow as pa


def digest(file):
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def save(name, obj):
    file = CACHE / name
    file.write_bytes(json.dumps(obj, ensure_ascii=False, allow_nan=False).encode())
    return digest(file)


def image():
    a = Archive()
    for lib in [
        "py3-numpy",
        "openblas",
        "libgcc",
        "libquadmath",
        "libgfortran",
        "libstdc++",
    ]:
        (apk,) = P("linux5").glob(lib + "-[0-9]*.apk")
        with tarfile.open(apk, ignore_zeros=True) as t:
            for e in t:
                if not e.name.startswith(("usr/", "lib/")) or "/tests/" in e.name:
                    continue
                if e.isfile():
                    a.add(e.name, t.extractfile(e).read(), 0o100000 | (e.mode & 0o777))
                if e.issym():
                    a.add(e.name, e.linkname.encode(), 0o120777)
    a.write(CACHE / "numpy.gz")
    with (CACHE / "base.img").open("wb") as out:
        for file in [P("linux5/core.gz"), CACHE / "numpy.gz"]:
            out.write(file.read_bytes())
            out.write(bytes(-out.tell() % 4))


if not (CACHE / "base.img").exists():
    image()
extras = json.loads(P("extras.json").read_bytes())
selected = set(
    [
        "SB:earthquake-phase-association",
        "SB:gravitational-wave-detection",
        "SB:radar-vital-signs",
        "TB:distribution-search",
        "TB:raman-fitting",
        "SCI:1",
        "SCI:35",
        "SCI:38",
        "SCI:42",
        "KRA:archeology-easy-4",
        "KRA:archeology-easy-10",
        "KRA:archeology-hard-12",
        "KRA:astronomy-easy-4",
        "KRA:astronomy-easy-6",
        "KRA:environment-easy-2",
        "KRA:environment-easy-3",
        "KRA:environment-easy-5",
    ]
)
tasks = []
for file in sorted(P("../专项题库初版/分领域/自然科学").glob("*.csv")):
    for r in tab(file):
        k = r[3]
        if k not in selected and not k.startswith("SCI09:"):
            continue
        kind, num = k.split(":")
        key = "sci-" + k.lower().replace(":", "-").replace("_", "-")
        t = {
            "id": key,
            "topic": r[1],
            "source_id": k,
            "title": r[4].split(" · ")[0] if kind != "KRA" else num,
            "source_url": r[14],
            "verifier": r[15],
            "status": "ready",
            "skill": r[7],
            "reason": r[9],
        }
        src = P(r[16])
        t["source_sha256"] = digest(src)
        inp = {}
        d = {}
        if kind == "SCI09":
            if "solar" not in globals():
                solar = {
                    a["item_id"]: a
                    for a in pa.ipc.open_stream(src).read_all().to_pylist()
                }
            a = solar[num]
            d = {
                "start": str(a["start"].date()),
                "history": a["target"][:-60],
                "gold": a["target"][-60:-30],
            }
            t["title"] += " " + num
        elif kind == "SCI":
            obj = next(
                o
                for o in map(json.loads, src.read_bytes().splitlines())
                if str(o["problem_id"]) == num
            )
            d["prompt"] = "\n".join(
                [
                    obj[x]
                    for x in (
                        "problem_description_main",
                        "problem_background_main",
                        "problem_io",
                        "required_dependencies",
                    )
                ]
            )
            d["gold"] = obj["required_dependencies"]
            d["tests"] = []
            with h5py.File(p) as h:
                for s in obj["sub_steps"]:
                    d["prompt"] += "\n" + "\n".join(
                        s[x] or ""
                        for x in (
                            "step_number",
                            "step_description_prompt",
                            "step_background",
                            "function_header",
                            "return_line",
                        )
                    )
                    d["gold"] += "\n" + s.get("ground_truth_code", "")
                    for j, case in enumerate(s["test_cases"], 1):
                        (v,) = h[s["step_number"] + "/test" + str(j)].values()
                        d["tests"].append([case, v[()].tolist()])
        elif kind == "KRA":
            o = next(x for x in json.loads(src.read_bytes()) if x["id"] == num)
            d = {"prompt": o["query"], "gold": o["answer"]}
            inp = {u.split("/input/")[1]: u for u in urls(k)}
            if num == "astronomy-easy-4":
                t["topic"] = "SCI-01"
        else:
            d["prompt"] = (
                src.read_text(encoding="utf8").split("---\n", 2)[-1]
                if kind == "SB"
                else src.read_text(encoding="utf8")
            )
            for u in extras[k]:
                if "/environment/" in u and not u.endswith("Dockerfile"):
                    n = u.split("/environment/")[1].removeprefix("task-deps/")
                    inp[n] = u
                    if n.startswith("recordings/"):
                        inp[n[:-4] + "bin"] = u[:-4] + "bin"
                if u.endswith(
                    (
                        "catalog.csv",
                        "expected_results.csv",
                        "expected_values.json",
                        "/raman-fitting/tests/test_outputs.py",
                    )
                ):
                    d["gold"] = path(u).read_text(encoding="utf8")
        d["inputs"] = {n: [u, digest(path(u))] for n, u in inp.items()}
        t["snapshot"] = save(key + ".json", d)
        tasks.append(t)
import base64
import zipfile

import pyarrow.parquet as pq

for split, idx, topic, title in [
    ("multiple_choice", 115, "SCI-03", "历史地震震中定位偏差"),
    ("true_false", 309, "SCI-03", "Hi-Net 内核震相识别"),
    ("true_false", 377, "SCI-03", "PKPPKP 反射走时"),
    ("multiple_choice", 506, "SCI-06", "磁通门和变磁仪观测"),
    ("true_false", 411, "SCI-06", "宽频带地震仪的噪声区分"),
    ("true_false", 269, "SCI-06", "散射计极化信号"),
]:
    src = CACHE / f"{split}-00000-of-00001.parquet"
    row = pq.read_table(src).to_pylist()[idx]
    assert int(row["idx"]) == idx
    key = "sci-earth-" + split.replace("_", "-") + "-" + str(idx)
    url = (
        "https://huggingface.co/datasets/PrismaX/Earth-Iron/blob/9731e07d2363dbad8d005834f31156a2983ee7e7/data/"
        + src.name
    )
    d = {
        "inputs": {},
        "prompt": row["question"],
        "gold": str(row["answer"]),
        "split": split,
    }
    tasks.append(
        {
            "id": key,
            "topic": topic,
            "source_id": f"Earth-Iron:{split}:{idx}",
            "title": title,
            "source_url": url,
            "verifier": "adapter.py:compare",
            "status": "ready",
            "skill": title,
            "reason": "补充具体观测方法的知识判断，单独报告猜中风险",
            "source_sha256": digest(src),
            "snapshot": save(key + ".json", d),
        }
    )

for record, slug, target in [
    (15494673, "mb-boulder_seg", "巨石"),
    (15494686, "mb-crater_binary_seg", "陨坑"),
]:
    key = "sci-" + slug.replace("_", "-")
    z = zipfile.ZipFile(CACHE / f"{record}-data.zip")
    files = [
        n for n in z.namelist() if n.startswith("test/images/") and not n.endswith("/")
    ][:4]
    d = {"inputs": {}, "images": {}, "gold": {}, "target": target}
    for name in files:
        for folder, field in [("images", "images"), ("masks", "gold")]:
            entry = name.replace("/images/", f"/{folder}/")
            raw = (
                z.read(entry)
                if record == 15494673
                else (CACHE / (folder + "-" + Path(name).name)).read_bytes()
            )
            assert len(raw) == z.getinfo(entry).file_size
            assert zipfile.crc32(raw) == z.getinfo(entry).CRC
            d[field][Path(name).name] = base64.b64encode(raw).decode()
    url = f"https://zenodo.org/records/{record}"
    tasks.append(
        {
            "id": key,
            "topic": "SCI-02",
            "source_id": "Mars-Bench:" + slug,
            "title": f"火星{target}二值分割",
            "source_url": url,
            "version": "v1",
            "verifier": "adapter.py:mask_score",
            "status": "ready",
            "skill": "按像素区分地貌目标和背景",
            "reason": "保留行星影像空间标注，补充已有点标注聚类",
            "samples": files,
            "snapshot": save(key + ".json", d),
        }
    )

assert selected <= {t["source_id"] for t in tasks}
(HERE / "tasks.json").write_text(
    "[\n" + ",\n".join(json.dumps(t, ensure_ascii=False) for t in tasks) + "\n]\n",
    encoding="utf8",
)
print(len(tasks))
