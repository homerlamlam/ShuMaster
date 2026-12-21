"""Offline authoring only. Never batch untrusted submissions."""
from build import a, rows
import sys
import json
import re
import traceback


def verify(task):
    if task["source_id"] in ("SB:fix-visual-stability", "SB:react-performance-debugging"):
        raise RuntimeError("Use serial.py to isolate Next.js processes")
    good, bad = a.samples(task)
    if good == bad:
        raise ValueError("identical mutation")
    visible, hidden, cfg = a.material(task)
    base = cfg.pop("base", "work/app/")
    hidden["work/app/.ready"] = b""
    hidden.update({base + n: data for n, data in visible.items()})
    cfg["variants"] = ["reference", "wrong", "base", "empty"]
    for label, patch in zip(cfg["variants"], [good, bad, {}, None]):
        with a.tempfile.TemporaryDirectory(dir=a.vm.SCRATCH) as tmp:
            root = a.Path(tmp)
            if patch is not None:
                a.prepare_row(task, root)
                a.put(root, patch)
            hidden[f"variants/{label}"] = (b"", 0o40755)
            for n in task["files"]:
                if (root/n).is_file():
                    hidden[f"variants/{label}/{n}"] = (root/n).read_bytes()
    result = a.vm.run(hidden, cfg)
    counts = {k: r["passed"] for k, r in result.items()}
    print(counts, flush=True)
    total = result["reference"]["total"]
    for label in cfg["variants"]:
        r = result[label]
        if r["ok"] != (label == "reference") or r["total"] != total:
            raise RuntimeError((label, r))
    if task["source_id"].startswith("SW:"):
        row = a.records()[task["source_id"]]
        failed = sorted(s.split("::")[-1] for s in json.loads(row["FAIL_TO_PASS"]))
        if failed != sorted(result["base"]["failed"]):
            raise RuntimeError(result["base"])
    task.update(status="ready", passed=counts, tests=total)


if __name__ == "__main__":
    a.vm.SCRATCH.mkdir(exist_ok=True, parents=True)
    errors = []
    tasks = list(rows())
    if not sys.argv[1:]:
        sys.exit("Pass at least one source ID or pattern")
    for pattern in sys.argv[1:]:
        if not any(re.search(pattern,t["source_id"]) for t in tasks):
            errors.append(pattern)
        for task in tasks:
            if re.search(pattern, task["source_id"]):
                print(task["id"], flush=True)
                try:
                    verify(task)
                    (a.vm.SCRATCH / (task["id"] + ".json")).write_text(json.dumps(task), encoding="utf8")
                except Exception:
                    errors.append(task["id"])
                    traceback.print_exc()
    if errors:
        sys.exit("Failed: " + ", ".join(errors))
