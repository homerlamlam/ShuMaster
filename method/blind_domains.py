"""Local blind lane. Never imports human judgments into the automated score."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))
import domain_bridge as bridge
from pilot30 import input_snapshot


def candidates():
    for code in ("MED", "OFF"):
        for task in json.loads((bridge.ROOT/code/"tasks.json").read_bytes()):
            if task["status"] == "review" and (code == "OFF" or task.get("asset")):
                yield task


def write(path, data):
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def key(directory):
    bridge.check_tree(directory)
    raw = json.dumps(input_snapshot(directory), sort_keys=True).encode()
    return hashlib.sha256(raw).hexdigest()


def rubric(task):
    sys.modules.pop("adapter", None)
    sys.path.insert(0, str(bridge.folder(task["id"])))
    if task["topic"].startswith("OFF"):
        import blind
        doc = blind.rubric(task["id"])
        votes = [None] * len(doc)
    else:
        import review
        doc = review.rubric(task["id"])
        votes = review.tally(doc, {})
    if not votes:
        raise ValueError("empty rubric")
    return doc, votes


def check():
    for task in candidates():
        tid = task["id"]
        with tempfile.TemporaryDirectory() as tmp:
            body = bridge.prepare(tid, Path(tmp)/"work")
            _, votes = rubric(task)
            if task["topic"].startswith("OFF"):
                import blind
                blind.test_review(tid)
            else:
                import review
                doc = review.rubric(tid)
                for b in (False, True):
                    assert 0 <= review.tally(doc, dict.fromkeys(votes, b))["blind_review_only"] <= 100
            print(tid, "input", len(body), "rubric", len(votes))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["list", "check", "prepare", "inspect", "score"])
    parser.add_argument("task", nargs="?")
    parser.add_argument("folder", type=Path, nargs="?")
    args = parser.parse_args()
    tasks = {x["id"]:x for x in candidates()}
    if args.mode == "check":
        return check()
    if args.mode == "list":
        for row in tasks.values():
            print(row["topic"],row["id"],row["title"])
        return
    if args.task not in tasks or not args.folder:
        parser.error("Choose a task and a separate directory per delivery")
    task = tasks[args.task]
    tid = args.task
    root = args.folder.resolve()
    work = root / "answer"
    if args.mode == "prepare":
        root.mkdir(parents=True)
        body = bridge.prepare(tid, work)
        (root/"prompt.txt").write_text(body,encoding="utf8")
        write(root/"initial.json", dict(task=tid, initial=key(work), media=key(work/"output") if (work/"output").is_dir() else None))
        return
    initial = json.loads((root/"initial.json").read_bytes())
    stamp = key(work)
    if initial["task"] != tid or stamp == initial["initial"]:
        raise ValueError("Wrong task or unchanged workspace")
    doc, votes = rubric(task)
    office = task["topic"].startswith("OFF")
    if office:
        import blind
        result = blind.inspect_delivery(tid, work)
        if not result["eligible"]:
            raise ValueError("Office delivery did not pass preflight")
    else:
        path = work/task["deliverable"]
        if not path.exists() or key(work/"output") == initial["media"] or (path.is_file() and not path.stat().st_size):
            raise ValueError("Missing media delivery")
    if args.mode == "inspect":
        write(root/"rubric.json", dict(task=tid, rubric=doc, fingerprint=stamp))
        write(root/"votes.json", votes)
        return
    record = json.loads((root/"rubric.json").read_bytes())
    decisions = json.loads((root/"votes.json").read_bytes())
    if record["fingerprint"] != stamp or record["task"] != tid or not decisions:
        raise ValueError("Incomplete review or modified submission")
    if office:
        if not isinstance(decisions, list):
            raise ValueError("Expected ordered decisions")
        final = blind.record(tid, work, result["submission"], decisions)
        human = final["human"]
        value = 100 * human["met"] / human["total"]
    else:
        import review
        value = review.tally(doc, decisions)["blind_review_only"]
    write(root/"blind-score.json",dict(task=tid, topic=task["topic"], human_only=value, fingerprint=stamp))
    print("Human review only", value)


if __name__ == "__main__":
    main()
