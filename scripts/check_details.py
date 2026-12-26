"""Explain per-check evidence without grading a second time or copying logs."""

import math
import re
from collections import Counter
from statistics import mean

if __package__:
    from .report_values import ARMS
else:
    from report_values import ARMS


LABELS = {
    "parallel-tfidf-search": {
        "test_parallel_solution_exists": "并行实现可导入",
        "test_idf_values_match": "逆文档频率一致",
        "test_search_results_match": "检索结果一致",
        "test_index_speedup": "建索引加速",
        "test_search_speedup": "批量检索加速",
    },
    "llm-prefix-cache-replay": {
        "test_schema_and_totals": "报告字段、请求总数和输入量",
        "test_total_hit_tokens": "命中 Token 总数",
        "test_overall_hit_rate": "总命中率",
        "test_final_cache_blocks": "最终缓存块数",
        "test_per_request_sample": "单次请求抽查",
        "test_per_request_self_consistency": "逐条记录与汇总一致",
    },
}
STATES = {"pass": "通过", "failure": "未通过", "error": "报错", "skipped": "跳过"}
SPEED_CHECKS = ("test_index_speedup", "test_search_speedup")
SPEED = re.compile(r"(?:AssertionError: )?Insufficient speedup: ([0-9.]+)x \(required: ([0-9.]+)x\)")


def _measurement(shown, required):
    # The assertion rounds to two decimals. A failed check can display the threshold itself.
    if (isinstance(shown, str) and re.fullmatch(r"[0-9]{1,6}\.[0-9]{2}", shown)
            and isinstance(required, str) and re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6})?", required)
            and float(shown) <= float(required) and float(required) > 0):
        return dict(shown=shown, required=required)


def speed_checks(task, tree):
    """Only the two bundled performance assertions report a within-arm ratio."""
    if task != "parallel-tfidf-search":
        return {}
    measurements = {}
    for case in tree.iter("testcase"):
        failure = case.find("failure")
        if case.get("name") not in SPEED_CHECKS or failure is None:
            continue
        match = SPEED.fullmatch(failure.get("message", "").partition("\n")[0].rstrip("\r"))
        if match and (reading := _measurement(*match.groups())):
            key = case.get("classname", "") + "::" + case.get("name")
            measurements[key] = reading
    return measurements


def _name(key, duplicates, number):
    # Parametrized checks may include machine-specific paths or arbitrary text.
    name = key.rsplit("::", 1)[-1]
    display = key if duplicates[name] > 1 else name
    if re.fullmatch(r"(?:[\w.]+::)?[\w.-]+(?:\[[0-9]+\])?", display):
        return display
    return f"检查项 {number}"


def paired_checks(row):
    """None for a different scoring rule or legacy summary, [] for contradictory records."""
    off, on = (row[arm] for arm in ARMS)
    if any("metrics" in item or "local_fraction" in item for item in (off, on)):
        return None
    if "cases" not in off and "cases" not in on:
        return None
    left, right = off.get("cases"), on.get("cases")
    if (not isinstance(left, dict) or not isinstance(right, dict) or left.keys() != right.keys()
            or any(not isinstance(key, str) or not key for key in left)
            or any(not isinstance(off.get(k), str) or not off[k].strip() or off[k] != on.get(k)
                   for k in ("prompt_hash", "verifier", "model", "effort"))):
        return []
    total = len(left) - sum(left[k] == right[k] == "skipped" for k in left)
    for item in (off, on):
        values = item["cases"].values()
        passed = sum(state == "pass" for state in values)
        score = item.get("continuous")
        raw_count = item.get("raw_tests", len(left))
        if (not total or any(not isinstance(v, str) or v not in STATES for v in values)
                or type(item.get("tests")) is not int or item["tests"] != total
                or type(item.get("passed")) is not int or item["passed"] != passed
                or type(raw_count) is not int or raw_count != len(left)
                or type(score) not in (int, float) or not 0 <= score <= 100
                or not math.isclose(score, 100 * passed / total, abs_tol=1e-8)):
            return []
    duplicates = Counter(key.rsplit("::", 1)[-1] for key in left)
    labels = LABELS.get(row["task"], {})
    result = []
    for i, key in enumerate(left, 1):
        name = _name(key, duplicates, i)
        check = dict(name=name, off=left[key], on=right[key])
        if title := labels.get(name.partition("[")[0]):
            check["label"] = title
        if row["task"] == "parallel-tfidf-search" and name in SPEED_CHECKS:
            for arm in ARMS:
                values = row[arm].get("speed_checks")
                reading = values.get(key) if isinstance(values, dict) else None
                if check[arm] == "failure" and isinstance(reading, dict):
                    if valid := _measurement(reading.get("shown"), reading.get("required")):
                        check.setdefault("speed", {})[arm] = valid
        result.append(check)
    # Changed first, then common problems, passes, and excluded skips.
    return sorted(result, key=lambda c: (c["off"] == c["on"], c["on"] == "skipped", c["on"] == "pass"))


def check_changes(data):
    """Bound the chat response. Only give contributions for an intact equal-weight set."""
    rows, selection, summary = (data.get(k) for k in ("rows", "selection", "summary"))
    if not (rows and isinstance(rows, list) and isinstance(selection, dict) and isinstance(summary, dict)):
        return []
    if not all(isinstance(r, dict) and isinstance(r.get("task"), str)
               and all(isinstance(r.get(arm), dict) for arm in ARMS) for r in rows):
        return []
    keys = [r["task"] for r in rows]
    if keys != selection.get("chosen") or len(set(keys)) != len(rows):
        return []
    for arm in ARMS:
        values = [r[arm].get("continuous") for r in rows]
        total = summary.get(arm)
        if (not all(type(v) in (float, int) and 0 <= v <= 100 for v in values)
                or not isinstance(total, dict) or type(total.get("continuous")) not in (int, float)
                or not 0 <= total["continuous"] <= 100
                or not math.isclose(mean(values), total["continuous"], abs_tol=1e-8)):
            return []
    if "continuous" in summary:
        pair = summary["continuous"]
        delta = pair.get("delta") if isinstance(pair, dict) else None
        expected = summary["on"]["continuous"] - summary["off"]["continuous"]
        if (type(delta) not in (float, int) or not -100 <= delta <= 100
                or not math.isclose(expected, delta, abs_tol=1e-8)):
            return []
    changes = []
    for row in rows:
        checks = [c for c in paired_checks(row) or [] if c["off"] != c["on"]]
        if checks:
            diff = row["on"]["continuous"] - row["off"]["continuous"]
            changes.append(dict(task=row["task"], delta=diff, mean_contribution=diff / len(rows),
                                changed=len(checks), checks=checks[:3]))
    return sorted(changes, key=lambda t: -abs(t["delta"]))[:3]
