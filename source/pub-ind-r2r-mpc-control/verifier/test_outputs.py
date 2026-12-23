import json
import tempfile
from pathlib import Path
import numpy as np

REF = json.loads(Path("/verifier/reference.json").read_text("utf8"))
APP = Path("/app/")


def _arr(x, shape):
    assert isinstance(x, list)
    a = np.asarray(x, dtype=float)
    assert a.shape == shape and np.isfinite(a).all()
    return a


def test_r2r_controller():
    p = APP / "answer.json"
    assert p.is_file() and not p.is_symlink() and p.stat().st_size <= 262144
    x = json.loads(p.read_bytes())
    assert isinstance(x, dict) and type(x.get("horizon_N")) is int and 3 <= x["horizon_N"] <= 30
    ref = REF["ref"]
    A = _arr(x["A_matrix"], tuple(np.shape(ref["A_matrix"])))
    B = _arr(x["B_matrix"], tuple(np.shape(ref["B_matrix"])))
    assert float(np.max(np.abs(A - np.asarray(ref["A_matrix"])))) < 0.01
    assert float(np.max(np.abs(B - np.asarray(ref["B_matrix"])))) < 0.001
    q = _arr(x["Q_diag"], (12,))
    r = _arr(x["R_diag"], (6,))
    assert float(min(q.min(), r.min())) > 0
    K = _arr(x["K_lqr"], (6, 12))
    ns = {"__name__": "trusted"}
    exec(REF["sim_code"], ns)
    exec(REF["ctrl_code"], ns)
    with tempfile.TemporaryDirectory() as td:
        cp = Path(td) / "config.json"
        cp.write_text(REF["config"], encoding="utf8")
        m = ns["R2RSimulator"](str(cp))
    gain = ns["compute_lqr_gain"](A, B, np.diag(q), np.diag(r), m.dt)
    assert np.allclose(K, gain, rtol=1e-4, atol=1e-5)
    state = np.random.get_state()
    try:
        np.random.seed(42)
        log = ns["run_control_loop"](m, x)
    finally:
        np.random.set_state(state)
    met = ns["calculate_metrics"](log, m.get_reference(499)[0])
    assert met["steady_state_error"] < 2 and met["settling_time"] < 4
    assert met["max_tension"] < 50 and met["min_tension"] > 5
