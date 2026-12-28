"""Local third-party papers. Deliverables are read separately from trusted grading
inputs."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

if __package__:
    from . import platform_utils
    from .grade_records import save_delivery
    from .local_io import file_hash as digest
else:
    import platform_utils
    from grade_records import save_delivery
    from local_io import file_hash as digest

BASE = Path(__file__).resolve().parents[1]
PACK = BASE.parent / "题库说明" / "逐题验收" / "pack9"
INDEX = json.loads((BASE / "method/local_trials.json").read_bytes())
TASKS = INDEX["tasks"]


def grading_python():
    for candidate in (os.environ.get("SHU_LOCAL_GRADING_PYTHON"), INDEX.get("python")):
        if not candidate:
            continue
        p = Path(candidate)
        if p.is_file():
            return str(p)
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
    return sys.executable


def validate(keys):
    selected = set(keys).intersection(TASKS)
    if not selected:
        return
    expected = dict(INDEX["common"])
    for k in selected:
        item = TASKS[k]
        expected.update(INDEX["dependencies"][item["group"]])
        expected.update(item["files"])
        if item["group"] == "media":
            for tool in ("ffmpeg", "ffprobe"):
                if not shutil.which(tool):
                    raise RuntimeError("Missing media tool: " + tool)
        folder = PACK / k / "input"
        actual = {
            p.relative_to(PACK).as_posix() for p in folder.rglob("*") if p.is_file()
        }
        if actual != set(item["inputs"]):
            raise ValueError("Input files changed: " + k)
    py_exe = grading_python()
    if not Path(py_exe).is_file():
        raise RuntimeError("Local grading Python is unavailable")
    for rel, sha in expected.items():
        path = PACK / rel
        if not path.is_file() or digest(path) != sha:
            raise RuntimeError("Missing or changed local benchmark dependency: " + rel)


def stage(folder, key):
    src = PACK / key / "input"
    dest = folder / "environment"
    if key.startswith("exp-"):
        dest /= "materials"
    shutil.copytree(src, dest)


def deliverables(work, key):
    files = []
    for pattern in TASKS[key]["outputs"]:
        for f in work.glob(pattern):
            if f.is_file():
                if f.resolve() != f.absolute() or f.stat().st_size > 1024**3:
                    raise ValueError("Invalid output path or size")
                files.append(f)
    return files


def verify(key, work, dest, verifier):
    start = time.time()
    validate([key])
    if verifier != digest(BASE / "source" / key / "verifier/test_outputs.py"):
        raise ValueError("Unexpected local verifier")
    result = [0, 0, 1, "未交付"]
    submitted = deliverables(work, key)
    if key == "court-form-filling" and submitted and digest(submitted[0]) == digest(
            PACK / key / "input/sc100-blank.pdf"):
        submitted = []
        result[3] = "未填写的原始表单"
    if key == "enterprise-information-search" and submitted:
        try:
            answers = json.loads(submitted[0].read_bytes())
        except (ValueError, UnicodeError):
            answers = None
        if not isinstance(answers, dict) or not any(
            answers.get(q) for q in ("q1", "q2", "q3")
        ):
            submitted = []
            result[3] = "未提交有效答案"
    if submitted:
        cmd = [grading_python(), "-I", "-B", "-X", "utf8", str(PACK / "worker.py"),
               key, str(work.resolve())]
        run = subprocess.run(cmd, cwd=PACK, capture_output=True, timeout=850,
                             creationflags=platform_utils.no_window_flags())
        (dest / "log.txt").write_bytes(run.stdout + run.stderr)
        rows = [x[6:] for x in run.stdout.splitlines() if x.startswith(b"GRADE ")]
        if run.returncode or len(rows) != 1:
            raise RuntimeError(
                "Grading environment failed for "
                + key
                + ". See "
                + str(dest / "log.txt")
            )
        result = json.loads(rows[0])
    if not isinstance(result, list) or len(result) != 4:
        raise ValueError("Invalid grade")
    score, hits, checks, note = result
    return save_delivery(dest, key, score=score, verifier=verifier, start=start,
                         note=note, counts=(hits, checks))
