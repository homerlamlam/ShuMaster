"""Refresh the release checksums from reviewed, staged files in a Git checkout."""

import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def main():
    if Path(git("rev-parse", "--show-toplevel").decode().strip()).resolve() != ROOT:
        raise SystemExit("Run inside the ShuMaster repository")
    if git("diff", "--name-only", "--", ".", ":(exclude)manifest.json"):
        raise SystemExit("Review and stage tracked edits first")
    sums = {}
    for raw in git("ls-files", "--stage", "-z").split(b"\0"):
        if not raw:
            continue
        metadata, name = raw.decode("utf-8").split("\t", 1)
        if name == "manifest.json":
            continue
        mode, _, stage = metadata.split()
        path = ROOT / name
        if (
            mode not in {"100644", "100755"}
            or stage != "0"
            or not path.resolve().is_relative_to(ROOT)
            or path.is_symlink()
            or name.lower().startswith(("health/", "runs/", ".envs/", ".env"))
            or name.lower().endswith((".zip", ".log", ".pyc", "session.url.txt"))
            or (name.lower().endswith(".jsonl")
                and name != "source/llm-prefix-cache-replay/environment/trace.jsonl")
        ):
            raise SystemExit(f"Review unexpected release file: {name}")
        with path.open("rb") as source:
            sums[name] = hashlib.file_digest(source, "sha256").hexdigest()
    if not {"doctor.py", "run30.py", "README.md", "frozen.json"} <= sums.keys():
        raise SystemExit("Incomplete checkout")
    data = json.dumps(sums, ensure_ascii=False, sort_keys=True, indent=2)
    (ROOT / "manifest.json").write_bytes((data + "\n").encode("utf-8"))
    print(f"Recorded {len(sums)} files. Review and stage manifest.json.")


if __name__ == "__main__":
    main()
