import json
from fractions import Fraction
from pathlib import Path

REF = json.loads(Path("/verifier/reference.json").read_text("utf8"))
APP = Path("/app/")
EPS = 1e-7


def _load_ans():
    p = APP / "answer.json"
    assert p.is_file() and not p.is_symlink() and p.stat().st_size <= 65536
    return json.loads(p.read_bytes())


def _integer(n):
    assert type(n) is int and abs(n) <= 10**9
    return n


def _number(n):
    assert type(n) in (float, int) and abs(n) <= 10**9
    return n


def _arr(a, n=None):
    assert type(a) is list and (n is None or len(a) == n)
    return a


def _item(a, j):
    idx = _integer(j)
    assert 0 <= idx < len(a)
    return a[idx]


def test_proof_certificate():
    a = _load_ans()
    d = REF["data"]
    def identity(cert, goal):
        total = [0] * len(goal)
        for step in _arr(cert):
            j, p, q = map(_integer, _arr(step, 3))
            assert 0 < q <= 10000
            row = _item(d["rows"], j)
            total = [x + Fraction(p * y, q) for x, y in zip(total, row)]
        assert total == goal
    if d["variables"] == "induction":
        b, f, c = [
            sum(map(_integer, _arr(a[k]))) if type(a[k]) is list else _integer(a[k])
            for k in ("base", "factor", "offset")
        ]
        assert 12 * b == 4 + 20 and 12 * f == 48 and 12 * c == 20 - 4 * 20
    elif len(d["rows"]) == 2:
        p, q = _arr(a, 2)
        identity(p, d["goal"])
        identity(q, [1, 0, -1])
    else:
        identity(a, d["goal"])
