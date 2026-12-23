import json
from decimal import Decimal as D
from pathlib import Path

REF = json.loads(Path("/verifier/reference.json").read_text("utf8"))
APP = Path("/app/")


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate key")
    return dict(pairs)


def test_tat_qa():
    p = APP / "answer.json"
    assert p.is_file() and not p.is_symlink() and p.stat().st_size <= 65536
    got = json.loads(p.read_text("utf-8-sig"), object_pairs_hook=_unique, parse_int=D, parse_float=D)
    exp = json.loads(REF["expected_json"], parse_int=D, parse_float=D)
    assert isinstance(got, dict) and isinstance(got.get("values"), list)
    assert all(type(x) is D for x in got["values"])
    assert got == exp
