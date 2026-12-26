"""Audit a paired native run, then publish aggregate metrics and per-task evidence."""

import papers
import skill_choice
import csv
import re
import json
import math
import sys
from pathlib import Path
from statistics import mean, median
from advanced import read, save
from check_details import speed_checks
from local_io import atomic_path
from report_values import ARMS, NETWORK_TASKS, activations, csv_value, skill_records, topic_scores, verified_cases
from results_page import render as render


def paired(values):
    win = sum(v > 0 for v in values)
    loss = sum(v < 0 for v in values)
    n = win + loss
    p = min(1, 2 * sum(math.comb(n, i) for i in range(min(win, loss) + 1)) / 2**n)
    return dict(delta=mean(values), win=win, tie=len(values) - n, loss=loss, sign_p=p)


def read_names(ev, trace):
    if "confirmed" in ev:
        return ",".join(ev["confirmed"])
    paths = (Path(p.replace("\\", "/")) for p in ev["read_paths"])
    names = {p.parent.name for p in paths if p.name.lower() == "skill.md" and p.parent.name}
    if any("$" in name for name in names):
        names = {name for name in names if "$" not in name}
        catalog = {n.lower() for n in ev["names"]}
        with trace.open(encoding="utf8", errors="replace") as stream:
            for line in stream:
                if not line.startswith("{") or "skill.md" not in line.lower():
                    continue
                item = json.loads(line).get("item", {})
                if (
                    item.get("exit_code") != 0
                    or "skill.md" not in item.get("command", "").lower()
                ):
                    continue
                for n in re.findall(
                    r'(?im)^name: *["\x27]?([\w.-]+)', item.get("aggregated_output", "")
                ):
                    if n.lower() in catalog:
                        names.add(n.lower())
    return ",".join(sorted(names))


def evidence_counts(group):
    # Older Antigravity evidence pooled both events into confirmed.
    mixed = any(x.get("mixed_evidence") for x in group)
    return dict(
        reads=None if mixed else sum(bool(x["reads"]) for x in group),
        activations=None if mixed else sum(bool(activations(x)) for x in group),
        recorded=sum(bool(skill_records(x)) for x in group),
    )


def token_metrics(run, agy, *, gemini=False):
    data = {}
    totals = []
    for u in run["usage"]:
        parts = (u.get("input_tokens"), u.get("output_tokens"), u.get("unclassified_tokens", 0))
        cache = u.get("cached_input_tokens")
        if (any(type(v) is not int or v < 0 for v in parts)
                or (cache is not None and (type(cache) is not int or cache < 0
                                            or (not agy and cache > parts[0])))):
            raise ValueError("Invalid token usage")
        if "total_tokens" in u and u["total_tokens"] != sum(parts):
            raise ValueError("Inconsistent turn token total")
        totals.append(sum(parts))
    if not totals or type(run.get("total")) is not int or run["total"] != sum(totals):
        raise ValueError("Inconsistent trial token total")
    for key in ("input_tokens", "cached_input_tokens", "output_tokens"):
        values = [u.get(key) for u in run["usage"]]
        data[key] = None if None in values else sum(values)
    # Old Gemini records merged the unclassified remainder into output.
    legacy = gemini and any("unclassified_tokens" not in u for u in run["usage"])
    if legacy:
        data["output_tokens"] = None
    data["unclassified_tokens"] = (
        None if legacy else sum(u.get("unclassified_tokens", 0) for u in run["usage"])
    )
    cache, inp, out = (data[k] for k in ("cached_input_tokens", "input_tokens", "output_tokens"))
    data["uncached_plus_output"] = (
        None if agy or None in (cache, inp, out) else inp - cache + out
    )
    return data


def collect(root, arm, k, probe=None, *, provider=None):
    file = k + ".json"
    run = read(root / "runs" / arm / file)
    ev = read(root / "evidence" / arm / file)
    dest = root / "verify" / arm / "checks" / k
    grade = read(dest / "score.json")
    if probe is None:
        probe = read(root / "evidence" / ("probe" + arm + ".json"))
    methods = {"init.skills": "claude", "skills list --all before and after": "gemini",
               "session paths + SHA256": "codex"}
    observed = {provider} if provider else set()
    for record in (ev, probe):
        if record.get("method") in methods:
            observed.add(methods[record["method"]])
        if record.get("agy_mask_checked"):
            observed.add("agy")
        if record.get("path_hashes_verified"):
            observed.add("codex")
        if (not isinstance(record.get("names"), list)
                or not all(isinstance(name, str) and name.strip() for name in record["names"])
                or type(record.get("count")) is not int
                or len(record["names"]) != record["count"]):
            raise ValueError(("inventory", arm, k))
        for key in ("confirmed", "injected", "read_paths"):
            values = record.get(key, [])
            if (not isinstance(values, list)
                    or not all(isinstance(v, str) and v.strip() for v in values)
                    or (arm == "off" and values)):
                raise ValueError(("invalid skill evidence", arm, k, key))
    if len(observed) > 1:
        raise ValueError(("mixed clients", arm, k))
    # Legacy probes may contain only the inventory. An explicit failed check
    # or a different verification mechanism is never equivalent to omission.
    for key in ("native_inventory_verified", "path_hashes_verified"):
        if key in probe and (probe[key] is not True or ev.get(key) is not True):
            raise ValueError(("unverified probe", arm, k))
    agy = "agy" in observed
    verified = (
        all(item.get(key) is True for item in (ev, probe)
            for key in ("agy_mask_checked", "agy_permissions_checked"))
        if agy else
        ev.get("path_hashes_verified") is True or ev.get("native_inventory_verified") is True
    )
    if not (
        verified
        and type(run.get("skill_count")) is int
        and ev["count"] == run["skill_count"] == probe["count"]
        and sorted(ev["names"]) == sorted(probe["names"])
        and (arm != "off" or ev["count"] == 0)
    ):
        raise ValueError(("visibility", arm, k))
    if (
        type(run.get("exit_code")) is not int or run["exit_code"] != 0
        or not run.get("usage")
        or run.get("arm", arm) != arm or run.get("k", k) != k
        or ev.get("model", run["model"]) != run["model"]
        or probe.get("model", run["model"]) != run["model"]
        or "injected" not in ev or "read_paths" not in ev
    ):
        raise ValueError(("session", arm, k))
    tree, result = verified_cases(dest, grade)
    data = {
        key: run[key]
        for key in (
            "model",
            "effort",
            "prompt_hash",
            "seconds",
            "start",
            "end",
            "total",
            "commands",
            "skill_count",
        )
    }
    data.update(token_metrics(run, agy, gemini="gemini" in observed))
    data["reads"] = read_names(ev, root / "trace" / arm / (k + ".jsonl"))
    if agy and data["reads"] and ev.get("evidence_version") != 2:
        data["mixed_evidence"] = True
    data["injected"] = str(ev["injected"]) if ev["injected"] else ""
    data.update(
        passed=grade["passed"],
        tests=len(result),
        score=100 * grade["score"],
        continuous=100 * grade["passed"] / len(result),
        verifier=grade["verifier"],
        verified=grade["end"],
        cases=result,
    )
    if readings := speed_checks(k, tree):
        data["speed_checks"] = readings
    if "fraction" in grade:
        data["local_fraction"] = grade["fraction"]
    if k in papers.FIELD_TASKS:
        field = grade["field"]
        values = tree.findall(".//property[@name='field']")
        if (len(values) != 1 or json.loads(values[0].attrib["value"]) != field
                or not 0 <= field["points"] <= 100 or grade["score"] != field["points"] / 100):
            raise ValueError("Invalid field score: " + k)
        data.update(metrics=field["metrics"], continuous=field["points"])
    return data


def assignment(row, skill, inventory=()):
    for arm in ARMS:
        item = row[arm]
        status = "关闭" if arm == "off" else "自主选择"
        seen = skill_records(item)
        if arm == "on" and skill:
            # The prompt uses the resolved inventory name. Retain original read
            # paths and activations while grouping unique aliases for display.
            if inventory:
                aliases = {}
                for name in seen:
                    if name == skill:
                        continue
                    try:
                        match = skill_choice.resolve(name, inventory)
                        target = skill_choice.resolve(skill, inventory)
                    except ValueError:
                        continue
                    qualified = {n.casefold() for n in (name, skill, target) if ":" in n}
                    if match == target and len(qualified) <= 1:
                        aliases[name] = skill
                if aliases:
                    item["skill_aliases"] = aliases
                    seen = skill_records(item)
            status = "有读取或激活记录" if skill in seen else "未检测到指定项读取"
        item.update(assigned=skill, assignment_status=status, skill_records=", ".join(seen))


def normalize(row):
    left, right = [row[a]["cases"] for a in ARMS]
    if left.keys() != right.keys():
        raise ValueError(("test IDs", row["task"]))
    shared = sum(left[k] == right[k] == "skipped" for k in left)
    for a in ARMS:
        item = row[a]
        item["raw_tests"] = len(left)
        item["tests"] = len(left) - shared
        if not item["tests"]:
            raise ValueError("No active paired checks")
        if "local_fraction" in item:
            item["continuous"] = 100 * item["local_fraction"]
        elif "metrics" not in item:
            item["continuous"] = 100 * item["passed"] / item["tests"]


def build(root):
    freeze = read(root / "frozen.json")
    keys = freeze["chosen"]
    profile = freeze.get("profile", "pro")
    spec = papers.path(profile)
    if len(set(keys)) != len(keys) or freeze != read(spec):
        raise ValueError("manifest")
    config = (read(root / "config.json") if (root / "config.json").exists()
              else dict(provider="codex", workers=6, profile=profile))
    skill = config.get("skill", "")
    probes = {arm: read(root / "evidence" / ("probe" + arm + ".json")) for arm in ARMS}
    rows = []
    for k in keys:
        row = dict(task=k, **{a: collect(root, a, k, probes[a], provider=config.get("provider")) for a in ARMS})
        for field in ("model", "effort", "prompt_hash", "verifier"):
            if row["on"][field] != row["off"][field]:
                raise ValueError((k, field))
        normalize(row)
        assignment(row, skill, probes["on"]["names"])
        rows.append(row)
    metrics = {}
    for a in ARMS:
        group = [r[a] for r in rows]
        m = {
            key: None
            if any(x[key] is None for x in group)
            else sum(x[key] for x in group)
            for key in (
                "seconds",
                "commands",
                "total",
                "input_tokens",
                "cached_input_tokens",
                "output_tokens",
                "unclassified_tokens",
                "uncached_plus_output",
                "passed",
                "tests",
            )
        }
        m.update({key: mean(x[key] for x in group) for key in ("score", "continuous")})
        m.update(
            median_seconds=median(x["seconds"] for x in group),
            **evidence_counts(group),
            full=sum(x["passed"] == x["tests"] for x in group),
        )
        metrics[a] = m
    for key in ("score", "continuous"):
        metrics[key] = paired([r["on"][key] - r["off"][key] for r in rows])
    clean = [r for r in rows if r["task"] not in NETWORK_TASKS]
    if clean and len(clean) != len(keys):
        for key in ("score", "continuous"):
            metrics[key + ("_28" if profile == "pro" else "_offline")] = {a: mean(r[a][key] for r in clean) for a in ARMS}
    allruns = [r[a] for r in rows for a in ARMS]
    start = min(x["start"] for x in allruns)
    metrics["wall"] = max(x["end"] for x in allruns) - start
    metrics["with_grading"] = max(x["verified"] for x in allruns) - start
    out = root / "report"
    out.mkdir(exist_ok=True)
    agent = config.get("provider", "codex")
    with atomic_path(out / "pairs.csv") as tmp, tmp.open("w", encoding="utf-8-sig", newline="") as f:
        flat = [
            dict(
                task=r["task"],
                delta=r["on"]["continuous"] - r["off"]["continuous"],
                **{
                    a + "_" + k: json.dumps(v, ensure_ascii=False) if k == "metrics" else v
                    for a in ARMS
                    for k, v in r[a].items()
                    if k not in ("cases", "speed_checks")
                },
            )
            for r in rows
        ]
        writer = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for row in flat for k in row)))
        writer.writeheader()
        writer.writerows({key: csv_value(v) for key, v in row.items()} for row in flat)
    if profile in papers.DOMAINS:
        with atomic_path(out / "topics.csv") as tmp, tmp.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["专项", "题数", "关闭均分", "开启均分", "题号"])
            for topic, tasks, off, on in topic_scores(rows, freeze["topics"]):
                writer.writerow([csv_value(topic), len(tasks), round(off, 3), round(on, 3), csv_value(" | ".join(tasks))])
    render(out, rows, metrics, config)
    save(
        out / "results.json",
        dict(agent=agent, skill=skill, selection=freeze, summary=metrics, rows=rows),
    )
    print(json.dumps(metrics, indent=2))


def local_review(root):
    import review

    out = root / "report"
    result = read(out / "results.json")
    selection = result["selection"]
    labels = dict(zip(selection["chosen"], selection.get("labels", []), strict=False))
    links = review.build(root, result["rows"], labels)
    render(out, result["rows"], result["summary"], read(root / "config.json"), links)


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
