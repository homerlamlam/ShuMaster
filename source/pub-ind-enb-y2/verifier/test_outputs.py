import json
from pathlib import Path
import numpy as np

REF = json.loads(Path("/verifier/reference.json").read_text("utf8"))
APP = Path("/app/")


def _score():
    p = APP / "answer.json"
    assert p.is_file() and not p.is_symlink() and p.stat().st_size <= 2_000_000
    x = json.loads(p.read_bytes())
    y_true = np.asarray(REF["y_true"])
    assert isinstance(x, list) and len(x) == len(y_true) and all(type(v) in (int, float) for v in x)
    arr = np.asarray(x, dtype=float)
    assert np.isfinite(arr).all()
    if REF["fault"]:
        assert np.isin(arr, [0, 1]).all()
        tp = float(np.sum((y_true == 1) & (arr == 1)))
        fp = float(np.sum((y_true == 0) & (arr == 1)))
        fn = float(np.sum((y_true == 1) & (arr == 0)))
        f1 = (2 * tp / (2 * tp + fp + fn)) if (2 * tp + fp + fn) > 0 else 0.0
        return 100.0 * f1 / REF["base"]
    assert (arr >= 0).all()
    m = float(np.mean(np.abs(y_true - arr)))
    return 100.0 * REF["base"] / max(m, 1e-12)


def test_tier_50():
    assert _score() >= 50.0


def test_tier_70():
    assert _score() >= 70.0


def test_tier_85():
    assert _score() >= 85.0


def test_tier_92():
    assert _score() >= 92.0


def test_tier_97():
    assert _score() >= 97.0
