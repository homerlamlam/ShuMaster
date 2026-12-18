"""Discover Codex skills and build per-process override arguments."""

import json
import re
import shutil
import subprocess as sp
from pathlib import Path


def catalog(cwd, flags=()):
    raw = sp.check_output(
        [shutil.which("codex"), "debug", "prompt-input", *flags, "probe"],
        cwd=cwd,
        stderr=sp.DEVNULL,
        timeout=50,
    )

    def strings(x):
        if isinstance(x, str):
            yield x
        elif isinstance(x, (dict, list)):
            for v in x.values() if isinstance(x, dict) else x:
                yield from strings(v)

    text = "\n".join(
        s for s in strings(json.loads(raw)) if "(file: " in s or "Skill roots" in s
    )
    roots = dict(re.findall(r"`(r\d+)` = `([^`]+)`", text))
    files = set()
    for rel in re.findall(r"\(file: (.+?/SKILL.md)\)", text):
        k, _, rest = rel.partition("/")
        p = Path(roots[k]) / rest if k in roots else Path(rel)
        if p.is_file():
            files.add(p.absolute())
    if not files and "(file: " in text:
        raise ValueError("Codex catalog unavailable")
    return files


def override(files):
    if not files:
        return []
    parts = [
        "{path=" + json.dumps(f.as_posix(), ensure_ascii=False) + ",enabled=false}"
        for f in files
    ]
    return ["-c", "skills.config=[" + ",".join(parts) + "]"]
