"""Offline acceptance, alternate submissions and constraint regressions."""

import copy
import io
import json
import tempfile
from pathlib import Path
import hashlib

import numpy as np
import adapter as a


def alternate(t, d, ref):
    x = copy.deepcopy(ref)
    topic = t["topic"]
    if topic == "IND-01":
        from scipy.optimize import least_squares

        pts = np.loadtxt(d / "points.ds", skiprows=1)
        q = np.linalg.lstsq(
            np.c_[2 * pts, np.ones(len(pts))], (pts**2).sum(axis=1), rcond=None
        )[0]
        q[3] = 2 * np.sqrt(q[3] + q[:3] @ q[:3])
        return least_squares(
            lambda v: np.linalg.norm(pts - v[:3], axis=1) - v[3] / 2,
            q,
            ftol=1e-14,
            gtol=1e-14,
            xtol=1e-14,
        ).x.tolist()
    if topic == "IND-02":
        from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs

        writer = STEPControl_Writer()
        writer.Transfer(a.solid(ref), STEPControl_AsIs)
        out = io.BytesIO()
        writer.WriteStream(out)
        return out.getvalue()
    if topic == "IND-08":
        return {k: [s + 10, e + 10, m] for k, (s, e, m) in x.items()}
    if topic in ("IND-04", "IND-05"):
        x[0] += 0.01
        x[1] -= 0.01
    elif topic == "IND-07":
        x[0] = 1 - x[0]
    elif topic == "IND-06":
        if isinstance(x[0], list):
            return (np.array(x) * 0.99).tolist()
        return [round(y, 1) for y in x]
    elif "cruise" in t["id"]:
        x["pid_speed"]["kp"] *= 1.001
    elif "mountaincar" in t["id"]:
        x[-1] = 0 if "continuous" in t["id"] else 1
    elif "r2r" in t["id"]:
        for k in ["Q_diag", "R_diag"]:
            x[k] = [v * 2 for v in x[k]]
    elif "nd-62" in t["id"]:
        return [4, 2.5 * (np.exp(-0.4) - np.exp(-2))]
    else:
        return [350]
    return x


def violations(ref, judge):
    bad = copy.deepcopy(ref)
    del bad["0"]
    cases = [(bad, "集合")]
    for field in [0, 1]:
        bad = copy.deepcopy(ref)
        bad["0"][field] += 1
        cases.append((bad, "工时"))
    bad = copy.deepcopy(ref)
    bad["0"][:2] = [v + 1000 for v in bad["0"][:2]]
    cases.append((bad, "前序"))
    # Preserve duration and dependencies while overlapping another job.
    for i in sorted(ref, key=int):
        s, e, m = ref[i]
        for j, (s2, e2, m2) in ref.items():
            if m != m2 or s2 < s + 1:
                continue
            candidate = copy.deepcopy(ref)
            candidate[i] = [s2, s2 + e - s, m]
            try:
                judge(candidate)
            except a.Invalid as error:
                if "冲突" in str(error):
                    cases.append((candidate, "冲突"))
                    break
        if cases[-1][1] == "冲突":
            break
    assert cases[-1][1] == "冲突"
    for bad, reason in cases:
        try:
            judge(bad)
        except a.Invalid as err:
            assert reason in str(err)
        else:
            raise AssertionError(reason)


def run(i):
    t = a.TASKS[i]
    result = a.selftest(i)
    with tempfile.TemporaryDirectory(dir=a.W) as td:
        d = Path(td)
        prompt = a.prepare(i, d)
        assert prompt and not (d / a.filename(i)).exists()
        _, judge, ref, _ = a.problem(i)
        if t["topic"] == "IND-08":
            violations(ref, judge)
        other = alternate(t, d, ref)
        inputs = {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in d.iterdir()
        }
        review = a.W / "review" / i
        review.mkdir(exist_ok=True, parents=True)
        (review / a.filename(i)).write_bytes(
            ref if isinstance(ref, bytes) else a.dump(ref)
        )
        for file in d.iterdir():
            file.write_bytes(b"changed")
        p = d / a.filename(i)
        p.write_bytes(other if isinstance(other, bytes) else a.dump(other))
        alt = a.grade(i, d)
        assert 0 < alt["score"] <= 100, (i, alt)
        if p.suffix == ".json":
            p.write_bytes(b"[NaN]")
            assert a.grade(i, d)["score"] == 0
        report = dict(
            task=t,
            prompt=prompt,
            input_sha256=inputs,
            reference=a.filename(i),
            validation=result,
            alternative=alt,
        )
        (review / "review.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
        )
        print(
            i,
            result["reference"]["detail"],
            result["invalid"]["detail"],
            alt["score"],
            flush=True,
        )


if __name__ == "__main__":
    import sys
    import traceback

    assert len(a.TASKS) == len(json.loads((a.HERE / "tasks.json").read_bytes()))
    failed = []
    for key in sys.argv[1:] or a.TASKS:
        try:
            run(key)
        except Exception:
            traceback.print_exc()
            failed.append(key)
    if failed:
        raise SystemExit(str(failed))
