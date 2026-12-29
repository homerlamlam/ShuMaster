"""Audit a paired native run, then publish aggregate metrics and per-task evidence."""

import csv
import json
import math
import re
import sys
from pathlib import Path
from statistics import mean, median

import papers
import skill_choice
from check_details import speed_checks
from local_io import atomic_csv
from local_io import read_json as read
from local_io import write_json as save
from report_values import (
    ARMS,
    NETWORK_TASKS,
    activations,
    active_check_count,
    csv_value,
    pair_mismatch,
    read_skills,
    score_delta,
    skill_records,
    topic_scores,
    verified_cases,
)
from results_page import render as render
from trial_records import (
    EVIDENCE_METHODS,
    inventory_matches,
    inventory_verified,
    successful_answer,
    token_metrics,
    valid_access,
    valid_inventory,
)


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
    names = {
        p.parent.name for p in paths if p.name.lower() == "skill.md" and p.parent.name
    }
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
    reads = activated = recorded = 0
    for item in group:
        read = bool(read_skills(item))
        active = bool(activations(item))
        reads += read
        activated += active
        recorded += read or active
    return dict(
        reads=None if mixed else reads,
        activations=None if mixed else activated,
        recorded=recorded,
    )


METHOD_PROVIDERS = {method: agent for agent, method in EVIDENCE_METHODS.items()}


def _evidence_client(ev, probe, provider, arm, k):
    observed = {provider} if provider else set()
    for record in (ev, probe):
        if record.get("method") in METHOD_PROVIDERS:
            observed.add(METHOD_PROVIDERS[record["method"]])
        if record.get("agy_mask_checked"):
            observed.add("agy")
        if record.get("path_hashes_verified"):
            observed.add("codex")
        if not valid_access(record, arm):
            raise ValueError(("invalid skill evidence", arm, k))
    if len(observed) > 1:
        raise ValueError(("mixed clients", arm, k))
    return next(iter(observed), None)


def _check_visibility(run, ev, probe, arm, k, client):
    # Legacy probes may contain only the inventory. An explicit failed check
    # or a different verification mechanism is never equivalent to omission.
    for key in ("native_inventory_verified", "path_hashes_verified"):
        if key in probe and (probe[key] is not True or ev.get(key) is not True):
            raise ValueError(("unverified probe", arm, k))
    if not valid_inventory(probe.get("names"), probe.get("count")):
        raise ValueError(("inventory", arm, k))
    # Before probes carried verification metadata, a generic native inventory
    # flag was also used for old Codex exports. Explicit methods take precedence.
    legacy = probe.keys() == {"names", "count"} and "method" not in ev
    if client is None or (
        client == "codex" and legacy and "path_hashes_verified" not in ev
    ):
        verified = ev.get("native_inventory_verified") is True
    else:
        verified = inventory_verified(ev, client)
        if client == "agy":
            verified = verified and inventory_verified(probe, client)
    if not (
        verified
        and inventory_matches(run, ev, sorted(probe["names"]), probe["count"])
        and (arm != "off" or ev["count"] == 0)
    ):
        raise ValueError(("visibility", arm, k))


def _check_session(run, ev, probe, arm, k):
    if (
        not successful_answer(run)
        or not run.get("usage")
        or run.get("arm", arm) != arm
        or run.get("k", k) != k
        or ev.get("model", run["model"]) != run["model"]
        or probe.get("model", run["model"]) != run["model"]
        or "injected" not in ev
        or "read_paths" not in ev
    ):
        raise ValueError(("session", arm, k))


def collect(root, arm, k, probe=None, *, provider=None):
    file = k + ".json"
    run = read(root / "runs" / arm / file)
    ev = read(root / "evidence" / arm / file)
    dest = root / "verify" / arm / "checks" / k
    grade = read(dest / "score.json")
    if probe is None:
        probe = read(root / "evidence" / ("probe" + arm + ".json"))
    client = _evidence_client(ev, probe, provider, arm, k)
    agy = client == "agy"
    _check_visibility(run, ev, probe, arm, k, client)
    _check_session(run, ev, probe, arm, k)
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
    data.update(token_metrics(run, agy, gemini=client == "gemini"))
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
        data.update(metrics=field["metrics"], continuous=field["points"])
    return data


def assignment(row, skill, inventory=(), *, resolved=None):
    for arm in ARMS:
        item = row[arm]
        status = "关闭" if arm == "off" else "自主选择"
        seen = skill_records(item)
        if arm == "on" and skill and "," in skill:
            targets = skill_choice.group(skill)
            scope = skill_choice.resolve_group(skill, list(inventory))
            scoped = skill_choice.group(scope)
            actual = skill_choice.group(resolved) if resolved else scoped
            by_name = dict(zip(scoped, targets, strict=True))
            by_name.update(zip(actual, targets, strict=True))
            aliases = {}
            for name in seen:
                try:
                    match = skill_choice.resolve(name, list(by_name))
                except ValueError:
                    continue
                aliases[name] = by_name[match]
            item["skill_aliases"] = aliases
            seen = skill_records(item)
            count = len(set(targets).intersection(seen))
            status = f"检测到 {count}/{len(targets)} 项读取或激活"
        elif arm == "on" and skill:
            # The prompt uses the resolved inventory name. Retain original read
            # paths and activations while grouping unique aliases for display.
            if inventory:
                aliases = {}
                for name in seen:
                    if name == skill:
                        continue
                    # Codex may have matched the audit's folder name to a
                    # different CLI name. Both refer to the one verified path.
                    if (
                        resolved
                        and len(inventory) == 1
                        and name in (resolved, resolved.split(":", 1)[-1])
                    ):
                        aliases[name] = skill
                        continue
                    try:
                        match = skill_choice.resolve(name, inventory)
                        target = skill_choice.resolve(skill, inventory)
                    except ValueError:
                        continue
                    qualified = {
                        n.casefold() for n in (name, skill, target) if ":" in n
                    }
                    if match == target and len(qualified) <= 1:
                        aliases[name] = skill
                if aliases:
                    item["skill_aliases"] = aliases
                    seen = skill_records(item)
            status = "有读取或激活记录" if skill in seen else "未检测到指定项读取"
        item.update(
            assigned=skill, assignment_status=status, skill_records=", ".join(seen)
        )


def normalize(row):
    left, right = [row[a]["cases"] for a in ARMS]
    total = active_check_count(left, right)
    if total is None:
        raise ValueError(("test IDs", row["task"]))
    if not total:
        raise ValueError("No active paired checks")
    for a in ARMS:
        item = row[a]
        item["raw_tests"] = len(left)
        item["tests"] = total
        if "local_fraction" in item:
            item["continuous"] = 100 * item["local_fraction"]
        elif "metrics" not in item:
            item["continuous"] = 100 * item["passed"] / item["tests"]


def _config(root, profile):
    path = root / "config.json"
    config = read(path) if path.exists() else dict(provider="codex", workers=6)
    if config.get("profile", profile) != profile:
        raise ValueError("Report profile differs from frozen paper")
    return {**config, "profile": profile}


def _collect_pair(root, task, config, probes):
    row = {"task": task}
    for arm in ARMS:
        row[arm] = collect(
            root, arm, task, probes[arm], provider=config.get("provider")
        )
    mismatch = pair_mismatch(row["off"], row["on"])
    if mismatch:
        raise ValueError((task, mismatch))
    normalize(row)
    assignment(
        row,
        config.get("skill", ""),
        probes["on"]["names"],
        resolved=config.get("resolved_skill"),
    )
    return row


def _arm_metrics(group):
    m = {
        key: None if any(x[key] is None for x in group) else sum(x[key] for x in group)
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
    return m


def _summary(rows, profile):
    metrics = {a: _arm_metrics([r[a] for r in rows]) for a in ARMS}
    for key in ("score", "continuous"):
        metrics[key] = paired([score_delta(r, key) for r in rows])
    clean = [r for r in rows if r["task"] not in NETWORK_TASKS]
    if clean and len(clean) != len(rows):
        suffix = "_28" if profile == "pro" else "_offline"
        for key in ("score", "continuous"):
            metrics[key + suffix] = {a: mean(r[a][key] for r in clean) for a in ARMS}
    allruns = [r[a] for r in rows for a in ARMS]
    start = min(x["start"] for x in allruns)
    metrics["wall"] = max(x["end"] for x in allruns) - start
    metrics["with_grading"] = max(x["verified"] for x in allruns) - start
    return metrics


def _pair_record(row):
    """Keep diagnostic names out of CSV. Per-task metrics stay as JSON."""
    record = dict(task=csv_value(row["task"]), delta=score_delta(row))
    for arm in ARMS:
        for key, value in row[arm].items():
            if key in ("cases", "speed_checks"):
                continue
            if key == "metrics":
                value = json.dumps(value, ensure_ascii=False)
            record[f"{arm}_{key}"] = csv_value(value)
    return record


def _write_pairs(out, rows):
    flat = [_pair_record(row) for row in rows]
    columns = list(dict.fromkeys(key for row in flat for key in row))
    with atomic_csv(out / "pairs.csv") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(flat)


def _write_topics(out, rows, topics):
    with atomic_csv(out / "topics.csv") as stream:
        writer = csv.writer(stream)
        writer.writerow(["专项", "题数", "关闭均分", "开启均分", "题号"])
        for topic, tasks, off, on in topic_scores(rows, topics):
            writer.writerow(
                [
                    csv_value(topic),
                    len(tasks),
                    round(off, 3),
                    round(on, 3),
                    csv_value(" | ".join(tasks)),
                ]
            )


def build(root):
    freeze = read(root / "frozen.json")
    keys = freeze["chosen"]
    profile = freeze.get("profile", "pro")
    if not papers.task_list(keys) or freeze != papers.read(profile):
        raise ValueError("manifest")
    config = _config(root, profile)
    probes = {a: read(root / "evidence" / f"probe{a}.json") for a in ARMS}
    rows = [_collect_pair(root, task, config, probes) for task in keys]
    metrics = _summary(rows, profile)

    out = root / "report"
    _write_pairs(out, rows)
    if profile in papers.DOMAINS:
        _write_topics(out, rows, freeze["topics"])
    render(out, rows, metrics, config)
    save(
        out / "results.json",
        dict(
            agent=config.get("provider", "codex"),
            skill=config.get("skill", ""),
            selection=freeze,
            summary=metrics,
            rows=rows,
        ),
    )
    print(json.dumps(metrics, indent=2))


def local_review(root):
    import review

    out = root / "report"
    result = read(out / "results.json")
    selection = result["selection"]
    labels = dict(zip(selection["chosen"], selection.get("labels", []), strict=False))
    links = review.build(root, result["rows"], labels)
    config = _config(root, selection.get("profile", "pro"))
    render(out, result["rows"], result["summary"], config, links)


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
