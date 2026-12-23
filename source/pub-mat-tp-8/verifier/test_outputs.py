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


def test_travel_plan():
    a = _load_ans()
    d = REF["data"]
    assert a["dates"] == d["dates"] and a["city"] == d["city"]
    out = _item(d["outbound"], a["outbound"])
    back = _item(d["inbound"], a["inbound"])
    assert out[3] <= "21:00" and back[2] >= "08:00"
    cost = out[0] + back[0] + 2 * _item(d["rooms"], a["room"])[0]
    meals = [_item(d["meals"], j) for j in _arr(a["meals"], 5)]
    sights = [_item(d["sights"], j) for j in _arr(a["sights"], 2)]
    assert len({x[1] for x in meals}) == 5 and len(set(sights)) == 2
    cost += sum(m[0] for m in meals)
    assert cost <= d["budget"]
