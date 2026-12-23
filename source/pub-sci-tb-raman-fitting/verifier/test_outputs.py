import json
import math
from pathlib import Path

REF = json.loads(Path("/verifier/reference.json").read_text("utf8"))
APP = Path("/app/")


def _check_peak(peak):
    p = APP / "results.json"
    assert p.is_file() and not p.is_symlink() and p.stat().st_size <= 65536
    ans = json.loads(p.read_bytes())
    params = REF[peak]
    tolerances = [
        5 if peak == "G" else 0.05 * params["x0"],
        1,
        0.05 * params["amplitude"],
        0.1 * params["offset"],
    ]
    for (k, v), tol in zip(params.items(), tolerances):
        val = ans[peak][k]
        assert type(val) in (int, float) and math.isfinite(val) and abs(val - v) < tol


def test_peak_g():
    _check_peak("G")


def test_peak_2d():
    _check_peak("2D")
