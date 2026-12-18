"""Tie the trial verifier identity to its scoring code, assets and brief."""

import hashlib
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
ENGINE = BASE / "scripts/field_video.py"


def identity(task, src):
    sha = hashlib.sha256()
    for path in [
        ENGINE,
        BASE / "cards" / (task + ".md"),
        src / "rubric.json",
        *sorted((src.parent / "environment").iterdir()),
    ]:
        sha.update(path.name.encode() + hashlib.sha256(path.read_bytes()).digest())
    return f'# Bound to field_video.py and task inputs: {sha.hexdigest()}\nTASK = "{task}"\n'


def verifier(task, src):
    header = identity(task, src)
    if (src / "test_outputs.py").read_bytes() != header.encode():
        raise ValueError("Field verifier or inputs changed: " + task)
    return (
        header
        + "SOURCE_DIR = "
        + repr(str(src.parent / "environment"))
        + "\n"
        + ENGINE.read_text("utf8")
    )


if __name__ == "__main__":
    for key in json.loads((BASE / "method/field_tasks.json").read_bytes()):
        folder = BASE / "source" / key / "verifier"
        (folder / "test_outputs.py").write_bytes(identity(key, folder).encode())
