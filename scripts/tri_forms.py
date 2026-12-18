"""Offline stratified form selection and holdout comparisons."""

import argparse
import csv
import json
from pathlib import Path

import forms
import numpy as np


def signal(rows, part):
    """Estimate E[effect^2] minus sampling noise, retaining harm and benefit."""

    def variance(r, key):
        trials = r[key + "_trials"]
        if len(trials) != len(r[key]):
            raise ValueError("Trial count mismatch")
        result = []
        for v, m in zip(trials, r[key]):
            if (
                len(v) < 2
                or not all(0 <= x <= 1 for x in v)
                or not np.isclose(np.mean(v), m)
            ):
                raise ValueError("Expected two or more matching trials per condition")
            result.append(np.var(v, ddof=1) / len(v))
        return np.asarray(result)

    if not all(part + s + "_trials" in r for r in rows for s in ("", "_off")):
        return None
    return np.array(
        [
            np.mean(
                (np.array(r[part]) - r[part + "_off"]) ** 2
                - variance(r, part)
                - variance(r, part + "_off")
            )
            for r in rows
        ]
    )


def features(rows, part):
    y = np.array([r[part] for r in rows])
    if part + "_off" in rows[0]:
        y = (y + np.array([r[part + "_off"] for r in rows])) / 2
    # Rank configurations by the OTHER tasks. Normalize weights, pooling ties.
    other = y.sum(0) - y
    weights = other - other.mean(1, keepdims=True)
    denom = np.maximum(1e-9, np.maximum(weights, 0).sum(1))
    discr = (weights * y).sum(1) / denom
    bands = np.minimum(4, np.floor(y.mean(1) * 5 + 1e-10)).astype(int)
    return y.mean(1), bands, discr, signal(rows, part)


def quota(bands, n, adaptive=False):
    limits = np.bincount(bands, minlength=5)
    if n > sum(limits):
        raise ValueError("Not enough tasks")
    desired = n * (
        limits / len(bands) if adaptive else np.array([0.1, 0.2, 0.4, 0.2, 0.1])
    )
    counts = (limits > 0).astype(int) if adaptive else np.zeros(5, dtype=int)
    for _ in range(n - counts.sum()):
        counts[np.argmax(np.where(counts < limits, desired - counts, -np.inf))] += 1
    return counts


def draw(bands, n, draws, seed, adaptive=False):
    rng = np.random.default_rng(seed)
    chunks = []
    for i, k in enumerate(quota(bands, n, adaptive)):
        if k:
            pool = np.flatnonzero(bands == i)
            chunks.append(
                pool[
                    np.argpartition(rng.random((draws, len(pool))), k - 1, axis=1)[
                        :, :k
                    ]
                ]
            )
    return np.concatenate(chunks, axis=1)


def select(rows, feat, n, draws, seed, adaptive=False):
    # This function never uses an evaluation configuration or its charges.
    _, bands, model, skill = feat
    candidates = draw(bands, n, draws, seed, adaptive)
    y = np.asarray([r["train"] for r in rows])

    def deviation(x):
        return np.abs(x[candidates].mean(1) - x.mean(0)).mean(1)

    loss = deviation(y)
    if "train_off" in rows[0]:
        off = np.array([r["train_off"] for r in rows])
        loss = (loss + deviation(off) + deviation(y - off)) / 3
    groups = np.unique([r["group"] for r in rows], return_inverse=True)[1]
    loss += 0.03 * sum(
        abs((groups[candidates] == i).mean(1) - v)
        for i, v in enumerate(np.bincount(groups) / len(rows))
    )
    cost = np.array([r.get("cost") for r in rows], float)
    if np.isfinite(cost).all() and cost.mean() > 0:
        loss += 0.035 * cost[candidates].mean(1) / cost.mean()
    loss -= 0.15 * model[candidates].mean(1)
    result = {"two": candidates[loss.argmin()]}
    if skill is not None:
        # Signed noise adjustment avoids rewarding volatile tasks.
        result["three"] = candidates[(loss - 0.25 * skill[candidates].mean(1)).argmin()]
    return result


def assess(rows, idx, feat, held):
    y = np.asarray([r["test"] for r in rows])
    pred = y[idx].mean(0)
    metrics = forms.metrics(y.mean(0), pred)
    metrics["model_gap"] = float(held[2][idx].mean() * 100)
    metrics["bands"] = np.bincount(feat[1][idx], minlength=5).tolist()
    metrics["ids"] = [rows[i]["id"] for i in idx]
    paired = "test_off" in rows[0]
    metrics.update(forms.usage([rows[i] for i in idx], paired))
    if paired:
        effect = y - np.array([r["test_off"] for r in rows])
        metrics["lift_mae"] = float(
            abs(effect[idx].mean(0) - effect.mean(0)).mean() * 100
        )
        metrics["lift_bias"] = float((effect[idx].mean() - effect.mean()) * 100)
        if held[3] is not None:
            metrics["skill_signal"] = float(held[3][idx].mean() * 10000)
    return metrics


def compare(bank, n, draws, repeats, seed):
    paired = forms.validate(bank, n)
    rows = bank["rows"]
    feat = features(rows, "train")
    held = features(rows, "test")
    x = np.asarray([r["train"] for r in rows])
    off = np.asarray([r["train_off"] for r in rows]) if paired else None
    costs = np.array([r.get("cost") for r in rows], float)
    groups = [r["group"] for r in rows]
    runs = []
    for j in range(repeats):
        s = seed + n + j
        old, _ = forms.choose(x, groups, costs, off, n, draws, np.random.default_rng(s))
        choices = {"old": old, **select(rows, feat, n, draws, s)}
        other = select(rows, feat, n, draws, s, True)
        choices["adaptive_two"] = other["two"]
        if "three" in other:
            choices["adaptive_three"] = other["three"]
        scores = {k: assess(rows, idx, feat, held) for k, idx in choices.items()}
        runs.append(scores)
    summary = {}
    for k in runs[0]:
        summary[k] = {
            key: float(np.mean([r[k][key] for r in runs]))
            for key, v in runs[0][k].items()
            if isinstance(v, (float, int)) and all(r[k][key] is not None for r in runs)
        }
    return {
        "name": bank["name"],
        "n": n,
        "train": len(bank["train"]),
        "test": len(bank["test"]),
        "capacity": np.bincount(feat[1], minlength=5).tolist(),
        "summary": summary,
        "runs": runs,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("bank", type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--sizes", nargs="+", type=int, default=[20])
    p.add_argument("--draws", type=int, default=4096)
    p.add_argument("--repeats", type=int, default=20)
    p.add_argument("--seed", type=int, default=20261217)
    a = p.parse_args()
    if min(a.repeats, a.draws) < 1:
        p.error("Require positive repeats and draws")
    banks = json.loads(a.bank.read_bytes())
    results = [
        compare(b, n, a.draws, a.repeats, a.seed) for b in banks for n in a.sizes
    ]
    a.out.mkdir(parents=True, exist_ok=False)
    (a.out / "comparison.json").write_text(
        json.dumps(
            {
                "seed": a.seed,
                "draws": a.draws,
                "repeats": a.repeats,
                "results": results,
            },
            indent=2,
            allow_nan=False,
        ),
        "utf8",
    )
    with (a.out / "forms.csv").open("w", encoding="utf-8-sig", newline="") as file:
        w = csv.writer(file)
        w.writerow(
            ["bank", "n", "method", "id", "train_pass", "model_gap", "skill_signal_pp2"]
        )
        for b in banks:
            f = features(b["rows"], "train")
            ix = {r["id"]: i for i, r in enumerate(b["rows"])}
            for r in results:
                if r["name"] != b["name"]:
                    continue
                for method, x in r["runs"][0].items():
                    for task in x["ids"]:
                        i = ix[task]
                        w.writerow(
                            [
                                b["name"],
                                r["n"],
                                method,
                                task,
                                f[0][i],
                                f[2][i],
                                f[3][i] * 10000 if f[3] is not None else None,
                            ]
                        )
    print(a.out / "comparison.json")


if __name__ == "__main__":
    main()
