import json
import re
from pathlib import Path

REF = json.loads(Path("/verifier/reference.json").read_text("utf8"))
APP = Path("/app/")


def _score():
    p = APP / "answer.txt"
    assert p.is_file() and not p.is_symlink() and p.stat().st_size <= 4096
    s = p.read_text(encoding="utf-8-sig", errors="replace").strip()
    assert s
    a = REF["text"].split()
    b = re.findall("[A-Z']+", s.upper())
    d = list(range(len(b) + 1))
    for i, x in enumerate(a):
        r = [i + 1]
        for j, y in enumerate(b):
            r.append(min(r[-1] + 1, d[j + 1] + 1, d[j] + (x != y)))
        d = r
    return 100.0 * (1.0 - d[-1] / len(a))


def test_wer_tier_50():
    assert _score() >= 50.0


def test_wer_tier_70():
    assert _score() >= 70.0


def test_wer_tier_85():
    assert _score() >= 85.0


def test_wer_tier_92():
    assert _score() >= 92.0


def test_wer_tier_97():
    assert _score() >= 97.0
