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


def test_sbom_diff():
    ans = _load_ans()
    target = REF["target"]
    assert isinstance(ans, dict) and ans.keys() == target.keys()
    for k, values in ans.items():
        assert isinstance(values, list)
        assert all(type(v) is list and len(v) == 2 and all(type(x) is str for x in v) for v in values)
        submitted = set(map(tuple, values))
        assert len(submitted) == len(values), f"duplicate entries in {k}"
        assert submitted == set(map(tuple, target[k])), f"mismatch in {k}"
