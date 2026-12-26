"""Values shared by the HTML, CSV, review and portable picture."""

import ast
import math
from statistics import mean

if __package__:
    from .papers import NETWORK_TASKS
else:
    from papers import NETWORK_TASKS

ARMS = ("off", "on")


def csv_value(value):
    """Quote text that spreadsheet applications can mistake for a formula."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def verified_cases(folder, grade):
    """Require an intact score and one distinct XML entry per recorded check."""
    import xml.etree.ElementTree as ET

    if (
        not isinstance(grade, dict)
        or any(type(grade.get(key)) is not int for key in ("tests", "passed"))
        or not isinstance(grade.get("verifier"), str)
        or type(grade.get("end")) not in (int, float)
    ):
        raise ValueError("Missing grade metadata")
    if isinstance(grade["end"], float) and not math.isfinite(grade["end"]):
        raise ValueError("Invalid grade timestamp")
    for key in ("score", "fraction"):
        if key == "fraction" and key not in grade:
            continue
        if type(grade.get(key)) not in (int, float) or not 0 <= grade[key] <= 1:
            raise ValueError("Invalid grade")
    try:
        tree = ET.parse(folder / "tests.xml")
    except ET.ParseError as exc:
        raise ValueError("Unreadable grade XML") from exc
    cases = {}
    for case in tree.iter("testcase"):
        name = case.get("name")
        key = case.get("classname", "") + "::" + (name or "")
        if not name or key in cases:
            raise ValueError("Missing or duplicate check")
        cases[key] = next(
            (
                tag
                for tag in ("failure", "error", "skipped")
                if case.find(tag) is not None
            ),
            "pass",
        )
    if (
        not cases
        or len(cases) != grade["tests"]
        or sum(v == "pass" for v in cases.values()) != grade["passed"]
    ):
        raise ValueError("Inconsistent grade")
    return tree, cases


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


def skill_records(item):
    names = activations(item) | {
        name.strip() for name in item["reads"].split(",") if name.strip()
    }
    aliases = item.get("skill_aliases") or {}
    return sorted({aliases.get(name, name) for name in names})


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
