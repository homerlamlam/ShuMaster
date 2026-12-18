"""Compute the three historical selection features and draw the frozen parent form."""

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
