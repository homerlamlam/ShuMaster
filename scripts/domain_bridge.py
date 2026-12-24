"""Adapters live outside model workspaces. Only integrated task IDs are dispatched."""
from pathlib import Path
import hashlib
import json
import math
import os
import re
import shutil
import sys
import time

BASE = Path(__file__).resolve().parents[1]
ROOT = BASE / "research" / "domains"
CONFIG = BASE / "method" / "domains.json"
DOMAINS = ("SCI", "MED", "SEC", "IND", "FIN", "OFF", "DEV", "MAT")
REGISTRY = json.loads(CONFIG.read_bytes()) if CONFIG.exists() else {}
TASKS = REGISTRY.get("tasks", {})
FORMS = REGISTRY.get("forms", {})


def folder(task):
    prefix = task.partition("-")[0]
    if prefix.upper() not in DOMAINS or not re.fullmatch(r"[a-z0-9-]+", task):
        raise ValueError("Invalid domain task ID")
    return ROOT / prefix.upper()


def check_tree(root):
    """Inspect before copying, including Windows directory junctions."""
    root = root.absolute()
    if not root.is_dir() or root.resolve() != root:
        raise ValueError("Unexpected work directory")
    for parent, directories, files in os.walk(root, followlinks=False):
        for name in directories + files:
            path = Path(parent) / name
            if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
                raise ValueError("Linked submission path")
            if name in files and (not path.is_file() or path.stat().st_nlink > 1):
                raise ValueError("Expected regular submission file")


def invoke(task, action, work):
    import subprocess
    import tempfile

    module = folder(task)
    with tempfile.TemporaryDirectory() as tmp:
        response = Path(tmp) / "response.json"
        cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()),
               task, action, str(work.absolute()), str(response)]
        env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
                   MKL_NUM_THREADS="1", NUMEXPR_NUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
        proc = subprocess.run(cmd, cwd=module, env=env, capture_output=True, timeout=(16000 if action == "selftest" else 3900))
        if proc.returncode or not response.is_file():
            cause = proc.stderr.decode("utf8", errors="replace")[-800:]
            raise RuntimeError(f"{task} {action} failed: {cause}")
        return json.loads(response.read_bytes())


def prepare(task, dest):
    dest.mkdir(parents=True)
    prompt = invoke(task, "prepare", dest)
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError(f"Empty prompt for {task}")
    check_tree(dest)
    if any((dest / n).exists() for n in ("Dockerfile", "skills", "groundtruth")):
        raise ValueError("Input would be skipped by pilot30")
    return prompt.strip()


def signature(prompt, snapshot):
    data = json.dumps([prompt, snapshot], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(data.encode()).hexdigest()


def stage(root, task):
    from pilot30 import input_snapshot
    dest = root / "source" / task
    inputs = dest / "environment"
    body = prepare(task, inputs)
    if signature(body, input_snapshot(inputs)) != TASKS[task]["input_hash"]:
        raise ValueError("Domain input or prompt changed: " + task)
    (dest / "prompt.txt").write_text(body, encoding="utf8")
    (dest / "verifier.json").write_bytes(binding(task))


def binding(task):
    return json.dumps(TASKS[task], ensure_ascii=False, sort_keys=True).encode()


def fingerprint(task):
    return hashlib.sha256(binding(task)).hexdigest()


def validate_grade(result):
    if not isinstance(result, dict):
        raise ValueError("Expected score and detail")
    score = result.get("score")
    if type(score) not in (float, int) or not math.isfinite(score) or not 0 <= score <= 100:
        raise ValueError("Score outside [0, 100]")
    if not isinstance(result.get("detail"), str):
        raise ValueError("Invalid grader detail")
    return score / 100


def grade(root, arm, task, dest, work):
    import xml.etree.ElementTree as ET

    import official
    digest = official.digest(root / "source" / task / "verifier.json")
    if digest != fingerprint(task):
        raise ValueError("Verifier changed: " + task)
    start = time.time()
    submission = root / arm / task
    check_tree(submission)
    if work.exists():
        work.rename(work.with_name(task + ".partial-" + str(time.time_ns())))
    shutil.copytree(submission, work, ignore=shutil.ignore_patterns(".git", ".agents", ".gemini"))
    result = invoke(task, "grade", work)
    ratio = validate_grade(result)
    dest.mkdir(parents=True, exist_ok=True)
    xml = ET.Element("testsuite", tests="1")
    case = ET.SubElement(xml, "testcase", classname=task, name="delivery")
    if ratio < 1:
        ET.SubElement(case, "failure", message="Partial or missing delivery")
    ET.ElementTree(xml).write(dest / "tests.xml", encoding="utf8")
    official.save(dest / "score.json", dict(
        score=ratio, passed=int(ratio == 1), tests=1, fraction=ratio,
        note=result["detail"][:1200], verifier=digest, start=start, end=time.time()))


def worker(task, action, work, output):
    if action not in {"prepare", "grade", "selftest"}:
        raise ValueError("Invalid action")
    sys.path.insert(0, str(folder(task)))
    import adapter
    method = getattr(adapter, action)
    result = method(task) if action == "selftest" else method(task, Path(work))
    Path(output).write_text(json.dumps(result, ensure_ascii=False, default=str), encoding="utf8")


if __name__ == "__main__":
    worker(*sys.argv[1:])
