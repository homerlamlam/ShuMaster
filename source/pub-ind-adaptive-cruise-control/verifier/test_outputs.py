import contextlib
import io
import json
import tempfile
from pathlib import Path
import numpy as np

REF = json.loads(Path("/verifier/reference.json").read_text("utf8"))
APP = Path("/app/")


def test_acc_controller():
    p = APP / "answer.json"
    assert p.is_file() and not p.is_symlink() and p.stat().st_size <= 65536
    x = json.loads(p.read_bytes())
    assert isinstance(x, dict)
    for key in ("pid_speed", "pid_distance"):
        assert isinstance(x.get(key), dict)
        vals = [x[key][j] for j in ("kp", "ki", "kd")]
        assert all(type(v) in (int, float) for v in vals)
        arr = np.asarray(vals, dtype=float)
        assert np.isfinite(arr).all() and float(np.max(np.abs(arr))) <= 1e4
    ns = {"__name__": "trusted"}
    for code in REF["modules"]:
        exec(code, ns)
    with tempfile.TemporaryDirectory() as td:
        yp = Path(td) / "vehicle_params.yaml"
        yp.write_text(REF["yaml"], encoding="utf8")
        with contextlib.redirect_stdout(io.StringIO()):
            f = ns["run_simulation"](yp, io.BytesIO(REF["csv"].encode("utf8")), io.StringIO(), x)
    v = f.ego_speed[f.time <= 30]
    assert max(v) >= 27 and max(v) < 31.5 and min(v) >= 0
    rise = f.time[v[v >= 27].index[0]] - f.time[v[v >= 3].index[0]]
    assert rise < 10 and abs(f.ego_speed[f.time.between(25, 30)].mean() - 30) < 0.5
    follow = f[(f["mode"] == "follow") & f.time.between(30, 60)]
    err = follow.distance_error[follow.time >= 50].astype(float).abs()
    assert len(err) >= 5 and err.mean() < 2
    assert (follow.distance.astype(float) >= 0.9 * (10 + 1.5 * follow.ego_speed)).all()
    assert min(float(i) for i in f.distance if i != "") > 5
    assert f.acceleration_cmd.between(-8, 3).all() and f.ego_speed.min() >= 0
