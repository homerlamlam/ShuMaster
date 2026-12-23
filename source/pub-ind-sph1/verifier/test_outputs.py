import json
from pathlib import Path
import numpy as np

REF = json.loads(Path("/verifier/reference.json").read_text("utf8"))
APP = Path("/app/")


def test_sphere_fit():
    p = APP / "answer.json"
    assert p.is_file() and not p.is_symlink() and p.stat().st_size <= 65536
    x = json.loads(p.read_bytes())
    assert isinstance(x, list) and len(x) == 4 and all(type(v) in (int, float) for v in x)
    a = np.asarray(x, dtype=float)
    ref = np.asarray(REF["ref"], dtype=float)
    assert np.isfinite(a).all() and a[3] > 0 and float(np.max(np.abs(a - ref))) <= 1e-5
