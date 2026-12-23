import json
from pathlib import Path

REF = json.loads(Path("/verifier/reference.json").read_text("utf8"))
APP = Path("/app/")
LIMIT = 2_000_000


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def _load_ans():
    p = APP / "answer.json"
    assert p.is_file() and not p.is_symlink() and p.stat().st_size <= LIMIT, "missing or oversized answer.json"
    return json.loads(p.read_bytes().decode("utf-8-sig"), object_pairs_hook=_unique)


def _sec03_score():
    ans = _load_ans()
    assert type(ans) is list
    size = REF["size"]
    gold = {i for s, e in REF["spans"] for i in range(s, e)}
    mask = set()
    for pair in ans:
        assert type(pair) is list and len(pair) == 2 and all(type(x) is int for x in pair)
        assert 0 <= pair[0] < pair[1] <= size and pair[1] - pair[0] + len(mask) <= size
        part = range(*pair)
        assert mask.isdisjoint(part)
        mask.update(part)
    extra = len(mask - gold)
    keep = 1.0 - extra / (size - len(gold))
    return 200.0 * len(mask & gold) / (len(mask) + len(gold)) * keep if (mask or gold) else 0.0


def test_pii_tier_50():
    assert _sec03_score() >= 50.0


def test_pii_tier_70():
    assert _sec03_score() >= 70.0


def test_pii_tier_85():
    assert _sec03_score() >= 85.0


def test_pii_tier_92():
    assert _sec03_score() >= 92.0


def test_pii_tier_97():
    assert _sec03_score() >= 97.0
