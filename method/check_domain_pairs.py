"""Rehearse staging and paired workspace creation without invoking an agent."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
import run30 as app


def check(task, check_grade):
    try:
        with tempfile.TemporaryDirectory(dir=BASE / "runs") as tmp:
            root = Path(tmp).resolve()
            (root / "evidence").mkdir()
            for arm in ("on", "off"):
                (root / arm).mkdir()
                (root / "evidence" / ("probe"+arm+".json")).write_text('{"count":0}', encoding="utf8")
            app.stage_task(root, task)
            app.pilot30.setup(root, keys=[task])
            expected = app.pilot30.input_snapshot(root / "source" / task / "environment")
            for arm in ("on", "off"):
                if app.pilot30.input_snapshot(root / arm / task) != expected:
                    raise ValueError("Staging changed inputs")
            if check_grade:
                app.grade30.grade(root, "off", task)
                grade = json.loads((root/"verify/off/checks"/task/"score.json").read_bytes())
                if grade["score"] >= 1 or grade["verifier"] != app.domain_bridge.fingerprint(task):
                    raise ValueError("Unexpected initial score or verifier")
        print(task, "OK", flush=True)
        return True
    except Exception as exc:
        print(task, "ERROR", str(exc)[-500:], flush=True)
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="+", help="New task IDs or uppercase domain codes")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    app.verify_files()
    (BASE / "runs").mkdir(exist_ok=True)
    selected = []
    sampled = set()
    for task, row in app.domain_bridge.TASKS.items():
        tag = row["topic"]
        if args.only and task not in args.only and tag[:3] not in args.only:
            continue
        selected.append((task, tag not in sampled and not tag.startswith("DEV-")))
        sampled.add(tag)
    if not selected:
        parser.error("No matching domain tasks")
    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(lambda pair: check(*pair), selected))
    print("Paired", sum(results), "of", len(results))
    return int(not all(results))


if __name__ == "__main__":
    sys.exit(main())
