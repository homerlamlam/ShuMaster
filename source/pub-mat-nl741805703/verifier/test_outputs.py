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


def _check_linear():
    a = _load_ans()
    r, t = REF["ref"], REF["target"]
    names = _arr(a["variables"], 2)
    assert all(type(x) is str and x.strip() for x in names) and names[0] != names[1]
    def norm(row):
        v = [_number(x) for x in _arr(row, 3)]
        m = max(map(abs, v))
        assert m > 0
        return tuple(round(x / m, 10) for x in v)
    for label, token in zip(names, r["variables"]):
        assert token in label.lower().replace("-", " ")
    assert set(map(norm, _arr(a["constraints"]))) == set(map(norm, r["constraints"]))
    assert a["sense"] == r["sense"] and [_number(x) for x in _arr(a["objective"], 2)] == r["objective"]
    x, y = map(_number, _arr(a["x"], 2))
    assert min(x, y) >= -EPS and all(u * x + v * y <= w + EPS for u, v, w in r["constraints"])
    return sum(p * q for p, q in zip([x, y], r["objective"])), t


def test_lp_model_and_feasible():
    _check_linear()


def test_lp_optimal():
    val, t = _check_linear()
    assert abs(val - t) <= EPS
