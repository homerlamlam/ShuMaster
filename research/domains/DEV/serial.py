"""One clean guest per attempt, including for performance retests."""
import argparse
import json
import tempfile
import time
from pathlib import Path

import adapter
import build


def run(task, attempt):
    good, bad = adapter.samples(task)
    if good == bad:
        raise ValueError("empty mutation")
    patch = {"reference":good, "wrong":bad, "base":{}, "empty":None}[attempt]
    with tempfile.TemporaryDirectory(dir=adapter.vm.SCRATCH) as tmp:
        root = Path(tmp)
        if patch is not None:
            adapter.prepare_row(task, root)
            adapter.put(root, patch)
        result = adapter.evaluate(task, {n:(root/n).read_bytes() for n in task["files"] if (root/n).is_file()})
    print(task["id"], attempt, result["passed"], result["total"], result.get("failed", []), flush=True)
    if result["ok"] != (attempt == "reference"):
        raise RuntimeError(result.get("log", "bad status"))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("task_id")
    parser.add_argument("--case", choices=["reference","wrong","base","empty"])
    parser.add_argument("--wait-memory", type=int, default=0, help="minimum available GiB before launching a guest")
    args = parser.parse_args()
    task = next(t for t in build.rows() if t["id"] == args.task_id)
    adapter.vm.SCRATCH.mkdir(parents=True, exist_ok=True)
    results = {}
    for label in ([args.case] if args.case else ["reference","wrong","base","empty"]):
        if args.wait_memory:
            import psutil
            while psutil.virtual_memory().available < args.wait_memory * 1024**3:
                time.sleep(15)
        results[label] = run(task, label)
    if not args.case:
        total, = {r["total"] for r in results.values()}
        task.update(tests=total, passed={label:r["passed"] for label,r in results.items()}, status="ready")
        (adapter.vm.SCRATCH / (task["id"] + ".json")).write_text(json.dumps(task), encoding="utf8")
