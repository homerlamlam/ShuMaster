"""Build fixed mini-forms using training configurations only. Offline, NumPy 2."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

POLICY = {
    "mae": 5,
    "p90": 10,
    "gap": 5,
    "accuracy": 90,
    "min_pairs": 10,
    "min_configs": 5,
    "tokens": 5_000_000,
    "seconds5": 1200,
    "workers": 5,
}


def validate(d, n):
    rows = d["rows"]
    names = d["train"] + d["test"]
    if (
        not 5 <= n <= len(rows)
        or n % 5
        or min(len(d[x]) for x in ("train", "test")) < 2
        or len(names) != len(set(names))
        or len({r["id"] for r in rows}) != len(rows)
    ):
        raise ValueError("Invalid size, overlapping configs or duplicate IDs")
    paired = any("train_off" in r or "test_off" in r for r in rows)
    for r in rows:
        for part in ("train", "test"):
            for suffix in ("", "_off") if paired else ("",):
                a = np.asarray(r.get(part + suffix), dtype=float)
                if a.shape != (len(d[part]),) or not ((a >= 0) & (a <= 1)).all():
                    raise ValueError(f"Invalid score vector for {r['id']}")
        for k in ("tokens", "seconds", "tokens_off", "seconds_off", "cost"):
            x = r.get(k)
            if x is not None and (
                not np.isfinite(x) or x < 0 or (k != "cost" and x == 0)
            ):
                raise ValueError("Invalid usage")
    return paired


def metrics(truth, pred):
    a, b = np.array(truth), np.array(pred)
    e = abs(a - b) * 100
    i, j = np.triu_indices(len(a), 1)
    gap = a[i] - a[j]
    signs = np.sign(np.round(b[i] - b[j], 10) * gap)[
        abs(gap) >= POLICY["gap"] / 100 - 1e-10
    ]
    hits = int((signs > 0).sum())
    near = signs[abs(gap)[abs(gap) >= POLICY["gap"] / 100 - 1e-10] < 0.10 - 1e-10]
    return {
        "bias": float((b - a).mean() * 100),
        "near_hits": int((near > 0).sum()),
        "near_pairs": len(near),
        "mae": float(e.mean()),
        "p90": float(np.quantile(e, 0.9)),
        "pairs": len(signs),
        "correct": hits,
        "reverse": int((signs < 0).sum()),
        "tie": int((signs == 0).sum()),
        "accuracy": 100 * hits / len(signs) if len(signs) else None,
    }


def choose(x, groups, costs, off, n, draws, rng):
    # The optimizer cannot access holdout scores or usage.
    mean = x.mean(1) if off is None else (x + off).mean(1) / 2
    strata = np.array_split(np.lexsort((rng.random(len(mean)), mean)), 5)
    k = n // 5
    samples = np.concatenate(
        [
            pool[np.argpartition(rng.random((draws, len(pool))), k - 1, axis=1)[:, :k]]
            for pool in strata
        ],
        axis=1,
    )

    def residual(matrix):
        return abs(matrix[samples].mean(1) - matrix.mean(0)).mean(1)

    loss = residual(x)
    if off is not None:
        loss = (loss + residual(off) + residual(x - off)) / 3
    # Preserve response patterns, discrimination and topic proportions.
    discrimination = x.std(1)
    loss += 0.25 * abs(discrimination[samples].mean(1) - discrimination.mean())
    labels = np.unique(groups, return_inverse=True)[1]
    target = np.bincount(labels) / len(labels)
    tv = sum(abs((labels[samples] == i).mean(1) - v) for i, v in enumerate(target)) / 2
    loss += 0.06 * tv
    if np.isfinite(costs).all() and costs.mean() > 0:
        loss += 0.035 * costs[samples].mean(1) / costs.mean()
    best = int(loss.argmin())
    idx = samples[best].reshape(5, k).T.flatten()
    return idx, float(tv[best])


def usage(rows, paired):
    keys = ["", "_off"] if paired else [""]

    def values(k):
        return [r.get(k + s) for s in keys for r in rows]

    tokens, times = values("tokens"), values("seconds")
    total = None if None in tokens else sum(tokens)
    if None in times:
        return {"tokens": total, "seconds5": None, "serial": None}
    workers = [0.0] * POLICY["workers"]
    for t in times:
        workers[workers.index(min(workers))] += t
    return {"tokens": total, "seconds5": max(workers), "serial": sum(times)}


def gate(r):
    blocked = []
    if r["configs"] < POLICY["min_configs"] or r["pairs"] < POLICY["min_pairs"]:
        blocked.append("evidence")
    if (
        r["mae"] > POLICY["mae"]
        or r["p90"] > POLICY["p90"]
        or r.get("lift_mae", 0) > POLICY["mae"]
    ):
        blocked.append("error")
    if (r["accuracy"] or 0) < POLICY["accuracy"]:
        blocked.append("ranking")
    if any(r[k] is None for k in ("tokens", "seconds5")):
        blocked.append("usage")
    if any(r[k] is not None and r[k] > POLICY[k] for k in ("tokens", "seconds5")):
        blocked.append("budget")
    return blocked


def evaluate(data, n, draws, seed):
    paired = validate(data, n)
    rows = data["rows"]

    def arr(k):
        return np.array([r.get(k) for r in rows], dtype=float)

    train = arr("train")
    idx, tv = choose(
        train,
        [r["group"] for r in rows],
        arr("cost"),
        arr("train_off") if paired else None,
        n,
        draws,
        np.random.default_rng(seed),
    )
    selected = [rows[i] for i in idx]
    test = arr("test")
    truth = test.mean(0)
    pred = test[idx].mean(0)
    rng = np.random.default_rng(seed + 1)
    random_idx = np.argpartition(rng.random((draws, len(rows))), n - 1, axis=1)[:, :n]
    estimates = test[random_idx].mean(1)
    r = dict(
        name=data["name"],
        n=n,
        total=len(rows),
        configs=len(truth),
        ids=[s["id"] for s in selected],
        topic_tv=tv,
        random_mae=float(100 * abs(estimates - truth).mean()),
        **metrics(truth, pred),
        **usage(selected, paired),
    )
    r["scores"] = {
        key: {"full": float(a * 100), "form": float(b * 100)}
        for key, a, b in zip(data["test"], truth, pred)
    }
    if paired:
        diff = test - arr("test_off")
        lift = diff.mean(0) * 100
        estimate = diff[idx].mean(0) * 100
        r.update(
            lift_full=lift.tolist(),
            lift_form=estimate.tolist(),
            lift_mae=float(abs(lift - estimate).mean()),
            lift_random_mae=float(abs(diff[random_idx].mean(1) * 100 - lift).mean()),
        )
    r["blocked"] = gate(r)
    return r


def attach_probe(r, probe):
    rows = probe["rows"]
    if (
        probe["name"] != r["name"]
        or probe["workers"] != POLICY["workers"]
        or [x["id"] for x in rows] != r["ids"]
        or "lift_mae" in r
    ):
        raise ValueError("Only exact single-arm form probes are accepted")
    vals = [v for x in rows for v in (x["seconds"], x["tokens"])] + [probe["elapsed"]]
    if not all(np.isfinite(v) and v > 0 for v in vals) or not 0 <= probe[
        "check_seconds"
    ] < float("inf"):
        raise ValueError("Missing measurement")
    r.update(
        usage_model=probe["model"],
        probe_note=probe.get("note", ""),
        tokens=sum(x["tokens"] for x in rows),
        serial=sum(x["seconds"] for x in rows),
        seconds5=probe["elapsed"] + probe["check_seconds"],
        generation_seconds=probe["elapsed"],
        check_seconds=probe["check_seconds"],
    )
    r["blocked"] = gate(r)


def stability(b, n, draws, seed, count):
    # Sensitivity analysis, never used to replace the initial fixed form.
    runs = [evaluate(b, n, draws, seed + 10000 + j) for j in range(count)]
    return {
        "repeats": count,
        "quality_pass": sum(
            not (set(r["blocked"]) - {"budget", "usage"}) for r in runs
        ),
        "median_mae": float(np.median([r["mae"] for r in runs])),
    }


def render(runs):
    from html import escape

    reasons = {
        "error": "误差大",
        "ranking": "排名不稳",
        "evidence": "对比数不足",
        "usage": "缺少用量",
        "budget": "超预算",
    }
    cells = []
    notes = []
    for r in runs:
        blocked = " · ".join(reasons[x] for x in r["blocked"])
        name = escape(r["name"])
        cls = "" if blocked else " class=ok"
        tokens = "—" if r["tokens"] is None else f"{r['tokens'] / 10000:.2f}"
        mins = "—" if r["seconds5"] is None else f"{r['seconds5'] / 60:.1f}"
        mode = "本机" if "usage_model" in r else ("回放" if mins != "—" else "—")
        extra = r.get("stability")
        replay = "—" if not extra else f"{extra['quality_pass']}/{extra['repeats']}"
        cells.append(f"""<tr{cls}><td>{name}</td><td>{r["n"]}</td><td>{r["mae"]:.2f}</td>
        <td>{r["p90"]:.2f}</td><td>{r["correct"]}/{r["pairs"]}</td><td>{replay}</td>
        <td>{tokens}</td><td>{mins}</td><td>{mode}</td><td>{blocked or "候选通过"}</td></tr>""")
        if r["n"] == 20:
            lift = (
                f" · Skill 增益误差 {r['lift_mae']:.2f} 分" if "lift_mae" in r else ""
            )
            notes.append(f"""<details><summary>{name}　{r["total"]} 题 → 20 题</summary>
            <p>留出 {r["configs"]} 个配置 · 随机抽卷平均误差 {r["random_mae"]:.2f} 分 · 固定卷平均偏差 {r["bias"]:+.2f} 分{lift}</p>
            <p>全卷差 5 至不足 10 分的配置，判对 {r["near_hits"]}/{r["near_pairs"]} 组。所有计入比较的配置中，打平 {r["tie"]} 组，判反 {r["reverse"]} 组。</p>
            <p>{escape("　·　".join(r["ids"]))}</p></details>""")
    passed = sum(not r["blocked"] for r in runs)
    header = "".join(
        f"<th>{x}</th>"
        for x in [
            "题库",
            "题数",
            "平均误差",
            "P90",
            "判对",
            "换卷通过",
            "万 Token",
            "分钟",
            "用量",
            "验收",
        ]
    )
    intro = []
    for r in runs:
        if "usage_model" in r:
            intro.append(f"""<section><b>{escape(r["name"])} · {r["n"]} 题</b>
            <p>{escape(r["usage_model"])}　生成 {r["generation_seconds"]:.1f} 秒　验收合计 {r["check_seconds"]:.1f} 秒</p>
            <p>{escape(r.get("probe_note", ""))}</p></section>""")
    return f"""<!doctype html><html lang="zh"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>SkillBench · 选题回测</title>
    <style>
    *{{box-sizing:border-box}}body{{background:#f6f6f2;color:#182b26;margin:5vh auto;padding:0 4%;max-width:1410px;font:15px/1.65 system-ui,'Microsoft YaHei',sans-serif}}
    h1{{font-size:clamp(26px,4vw,40px);letter-spacing:-1px;line-height:1.25;margin:12px 0}}header,a{{font-weight:650;color:#006852}}
    p{{margin:8px 0;color:#445854}}section{{background:#153b32;padding:20px 24px;border-radius:14px;color:white;margin:22px 0}}section p{{color:#def3ea}}
    div{{overflow:auto;background:white;border-radius:14px;margin:22px 0}}table{{width:100%;border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums}}
    th,td{{text-align:right;white-space:nowrap;padding:11px 12px;border-bottom:1px solid #e6eae7}}th{{background:#e6ece8}}td:first-child,th:first-child,td:last-child,th:last-child{{text-align:left}}
    tr.ok{{background:#c7f5de;color:#07573c;font-weight:bold}}details{{padding:13px 2px;border-bottom:1px solid #dadfda}}summary{{cursor:pointer;font-weight:600}}footer{{margin:30px 0}}a{{margin-right:18px}}
    </style><header>SKILLBENCH　/　选题回测</header>
    <h1>{len(runs)} 套固定卷，{passed} 套达到试用门槛</h1>
    <p>平均误差 ≤ 5 分，九成误差 ≤ 10 分。至少 5 个验证配置、10 组可比结果，判对 ≥ 90%。预算为 500 万 Token 和 20 分钟。</p>
    {"".join(intro)}
    <div><table><thead><tr>{header}</tr></thead><tbody>{"".join(cells)}</tbody></table></div>
    <p>判对率只比较完整成绩相差至少 5 分的配置，打平也算未判对。换卷通过仅看精度与证据量。不同题量独立选取。</p>
    <p>回放按历史用时模拟五路并行，配对卷计两组开销。缺失值用横线表示。通过仅代表本次筛选结果，不能用于推断单个 Skill 的作用。</p>
    <h2>20 题卷明细</h2>{"".join(notes)}
    <footer><a href="forms.csv">全部题号</a><a href="results.json">完整结果</a></footer></html>"""


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("bank", type=Path, help="JSON list of benchmark matrices")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--sizes", nargs="+", type=int, default=[10, 20, 30, 50])
    p.add_argument("--draws", type=int, default=4096)
    p.add_argument("--seed", type=int, default=20261217)
    p.add_argument("--probe", type=Path)
    p.add_argument(
        "--repeat20", type=int, default=0, help="Extra seeds for 20-task forms"
    )
    args = p.parse_args()
    raw = args.bank.read_bytes()
    banks = json.loads(raw)
    if (
        args.draws <= 0
        or args.repeat20 < 0
        or len(set(args.sizes)) != len(args.sizes)
        or len({b["name"] for b in banks}) != len(banks)
        or not banks
    ):
        p.error("Expected unique benchmark names and positive draw count")
    runs = [
        evaluate(b, n, args.draws, args.seed + n) for b in banks for n in args.sizes
    ]
    if args.probe:
        probe = json.loads(args.probe.read_bytes())
        matches = [
            r
            for r in runs
            if r["name"] == probe["name"] and len(probe["rows"]) == r["n"]
        ]
        if len(matches) != 1:
            p.error("No matching probe")
        attach_probe(matches[0], probe)
    if args.repeat20:
        lookup = {b["name"]: b for b in banks}
        for r in runs:
            if r["n"] == 20:
                r["stability"] = stability(
                    lookup[r["name"]], 20, args.draws, args.seed, args.repeat20
                )
    payload = {
        "input_sha256": hashlib.sha256(raw).hexdigest(),
        "probe_sha256": hashlib.sha256(args.probe.read_bytes()).hexdigest()
        if args.probe
        else None,
        "draws": args.draws,
        "seed": args.seed,
        "policy": POLICY,
        "results": runs,
    }
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), "utf8"
    )
    with (args.out / "forms.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["benchmark", "size", "order", "task", "blocked"])
        for r in runs:
            w.writerows(
                [r["name"], r["n"], i, k, "|".join(r["blocked"])]
                for i, k in enumerate(r["ids"], 1)
            )
    (args.out / "index.html").write_text(render(runs), "utf8")
    for r in runs:
        print(
            r["name"],
            r["n"],
            round(r["mae"], 2),
            r["correct"],
            "/",
            r["pairs"],
            r["blocked"],
        )


if __name__ == "__main__":
    main()
