"""Independent offline acceptance of domain submissions. No model clients are used."""
import argparse
import concurrent.futures
import csv
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))
import domain_bridge as bridge
from pilot30 import input_snapshot

LOG = BASE / "runs" / "domains-acceptance"
TOPICS = {r["编号"] for r in csv.DictReader((BASE/"research/coverage.csv").open(encoding="utf-8-sig"))}


def inventory():
    seen = set()
    for domain in bridge.DOMAINS:
        folder = bridge.ROOT / domain
        index = folder / "tasks.json"
        if not index.is_file():
            continue
        sha = hashlib.sha256()
        for f in sorted([p for p in folder.rglob("*") if p.is_file() and p.suffix in {".py", ".json", ".js", ".sh"}]
                        + [BASE/"scripts/domain_bridge.py"]):
            sha.update(f.relative_to(BASE).as_posix().encode())
            sha.update(hashlib.sha256(f.read_bytes()).digest())
        for row in json.loads(index.read_bytes()):
            task = row["id"]
            if row["status"] != "ready":
                continue
            if (bridge.folder(task) != folder or row["topic"] not in TOPICS
                    or not row["topic"].startswith(domain+"-") or task in seen):
                raise ValueError("Invalid record " + task)
            seen.add(task)
            yield row, sha.hexdigest()


def check(entry, resume, replay_dev=False):
    row, code = entry
    task = row["id"]
    log = LOG / (task + ".json")
    if resume and log.exists():
        prior = json.loads(log.read_bytes())
        if prior.get("code") == code and prior.get("ok"):
            return True
    record = dict(id=task, code=code, ok=False)
    started = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(dir=LOG) as temp:
            work = Path(temp).resolve()
            inputs = work / "inputs"
            body = bridge.prepare(task, inputs)
            snapshot = input_snapshot(inputs)
            record.update(input_hash=bridge.signature(body, snapshot),
                          files=len(snapshot), size=sum(f.stat().st_size for f in inputs.rglob("*") if f.is_file()))
            if task.startswith("dev-") and not replay_dev:
                # Four serial VM cases can take an hour per browser task.
                # Verify independently against the on-disk producer receipt.
                archive = BASE.parent / "领域开发" / "DEV" / (task + ".json")
                original = json.loads(archive.read_bytes())
                passed = original["passed"]
                count = original["tests"]
                if (original["id"] != task or original["source_id"] != row["source_id"]
                        or count != row["tests"] or count < 1 or row["passed"] != passed
                        or passed["reference"] != count
                        or any(not 0 <= passed[k] < count for k in ("empty", "wrong", "base"))):
                    raise ValueError("Bad VM evidence")
                record.update(vm_evidence=passed, ok=True, seconds=round(time.monotonic()-started, 2))
                log.write_text(json.dumps(record, ensure_ascii=False, indent=1),encoding="utf8")
                print(task, "verified VM receipt and staged", flush=True)
                return True
            test = bridge.invoke(task, "selftest", work)
            if not isinstance(test, dict) or test.get("ok") is False:
                raise ValueError("Selftest failed or returned no evidence")
            record["selftest"] = test
            # Submit the initial model workspace unchanged, independently of adapter tests.
            empty = bridge.invoke(task, "grade", inputs)
            ratio = bridge.validate_grade(empty)
            record["unchanged"] = empty
            if ratio >= 1:
                raise ValueError("Unchanged workspace earns full score")
            record["ok"] = True
    except Exception as exc:
        record["error"] = str(exc)[-1000:]
    record["seconds"] = round(time.monotonic() - started, 2)
    log.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf8")
    print(task, record["ok"], record.get("error", "")[-150:], flush=True)
    return record["ok"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--replay-dev", action="store_true", help="Repeat expensive VM runs")
    parser.add_argument("--only", nargs="*")
    args = parser.parse_args()
    LOG.mkdir(exist_ok=True, parents=True)
    entries = [e for e in inventory() if not args.only or e[0]["topic"][:3] in args.only or e[0]["id"] in args.only]
    with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
        scores = list(pool.map(lambda e: check(e, args.resume, args.replay_dev), entries))
    print("Accepted", sum(scores), "of", len(scores))
    sys.exit(int(not scores or not all(scores)))
