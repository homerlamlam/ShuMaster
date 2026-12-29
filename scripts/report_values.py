"""Values shared by the HTML, CSV, review and portable picture."""

import ast
import math
from collections import Counter
from statistics import mean
from typing import NamedTuple

if __package__:
    from .grade_records import verified_cases as verified_cases
    from .papers import NETWORK_TASKS as NETWORK_TASKS
    from .papers import task_list as task_list
else:
    from grade_records import verified_cases as verified_cases
    from papers import NETWORK_TASKS as NETWORK_TASKS
    from papers import task_list as task_list

ARMS = ("off", "on")


def pair_mismatch(off, on):
    """Matching empty identifiers cannot establish the identity of a pair."""
    for key in ("model", "effort", "prompt_hash", "verifier"):
        value = off.get(key)
        if not isinstance(value, str) or not value.strip() or value != on.get(key):
            return key
    return None


def active_check_count(left, right):
    """Return None for mismatched checks. Only a shared skip removes a case."""
    if (
        not isinstance(left, dict)
        or not isinstance(right, dict)
        or left.keys() != right.keys()
        or any(not isinstance(key, str) or not key for key in left)
    ):
        return None
    return sum(not (left[k] == right[k] == "skipped") for k in left)


def paired_rows(rows, chosen):
    """A legacy report can omit its selection, but no answer can stand for a pair."""
    if not isinstance(rows, list) or not all(
        isinstance(row, dict)
        and all(isinstance(row.get(a), dict) and row[a] for a in ARMS)
        for row in rows
    ):
        return False
    tasks = [row.get("task") for row in rows]
    return task_list(tasks) and (chosen is None or tasks == chosen)


def _score(value):
    return type(value) in (int, float) and 0 <= value <= 100


def consistent_scores(rows, summary, key="continuous", *, allow_legacy=False):
    """Check an equal-weight mean and any published delta, without regrading."""
    if not isinstance(summary, dict) or not rows:
        return False
    legacy = allow_legacy and all(key not in row[a] for row in rows for a in ARMS)
    for arm in ARMS:
        record = summary.get(arm)
        if not isinstance(record, dict) or not _score(record.get(key)):
            return False
        if not legacy:
            values = [row[arm].get(key) for row in rows]
            if not all(map(_score, values)) or not math.isclose(
                mean(values), record[key], abs_tol=1e-8
            ):
                return False
    if key not in summary:
        return True
    pair = summary[key]
    delta = pair.get("delta") if isinstance(pair, dict) else None
    expected = summary["on"][key] - summary["off"][key]
    return (type(delta) in (int, float) and -100 <= delta <= 100
            and math.isclose(expected, delta, abs_tol=1e-8))


def csv_value(value):
    """Quote text that spreadsheet applications can mistake for a formula."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def activations(item):
    injected = item.get("injected") or []
    if isinstance(injected, str):
        try:
            injected = ast.literal_eval(injected)
        except (SyntaxError, ValueError, RecursionError) as exc:
            raise ValueError("Malformed Skill evidence") from exc
    if not isinstance(injected, (list, tuple)) or any(
        not isinstance(x, str) for x in injected
    ):
        raise ValueError("Invalid Skill evidence")
    return {name.strip() for name in injected if name.strip()}


def read_skills(item):
    reads = item.get("reads", "")
    if not isinstance(reads, str):
        raise ValueError("Malformed Skill reads")
    return {name.strip() for name in reads.split(",") if name.strip()}


def skill_records(item):
    names = activations(item) | read_skills(item)
    aliases = item.get("skill_aliases") or {}
    return sorted({aliases.get(name, name) for name in names})


class SkillEvidence(NamedTuple):
    """Counts are per task, even if a Skill was both read and injected."""

    by_task: dict[str, list[str]]
    counts: Counter[str]
    recorded: int

    def for_target(self, skill):
        if skill and "," in skill:
            targets = set(skill.split(","))
            return sum(
                not targets.isdisjoint(names) for names in self.by_task.values()
            )
        return self.counts[skill] if skill else self.recorded


def on_evidence(rows):
    records = {row["task"]: skill_records(row["on"]) for row in rows}
    counts = Counter(name for names in records.values() for name in names)
    return SkillEvidence(records, counts, sum(map(bool, records.values())))


def score_delta(row, key="continuous"):
    return row["on"][key] - row["off"][key]


def token_label(value):
    return "—" if value is None else f"{value:,}"


def topic_scores(rows, topics):
    buckets = {}
    for row, tag in zip(rows, topics, strict=True):
        buckets.setdefault(tag, []).append(row)
    for tag, group in buckets.items():
        off, on = (mean(r[arm]["continuous"] for r in group) for arm in ARMS)
        yield tag, [r["task"] for r in group], off, on


def duration(seconds):
    if seconds is None:
        return "—"
    return f"{seconds / 60:.1f} 分钟" if seconds >= 60 else f"{seconds:.1f} 秒"


def percent_change(off, on):
    return f"{100 * (on / off - 1):+.1f}%" if off and on is not None else "—"


def direction(value):
    # Use the same rounding for text, color and filtering, including ties.
    shown = round(value, 2)
    return "up" if shown > 0 else "down" if shown < 0 else "tie"


def delta_label(value):
    return f"{value:+.2f}" if direction(value) != "tie" else "0.00"
