"""Grading artifacts shared by the verifier, resume checks and report builder."""

import json
import math
import time
import xml.etree.ElementTree as ET

if __package__:
    from .local_io import atomic_path, file_hash, read_json, write_json
else:
    from local_io import atomic_path, file_hash, read_json, write_json


def pytest_score(task, passed, tests, success):
    """Keep the two partial-credit exceptions distinct from binary pytest scores."""
    if task in ("dialogue-parser", "lab-unit-harmonization"):
        return round(passed / tests, 3)
    return int(success)


def _delivery_fraction(task, score, counts):
    if counts is None:
        return score
    hits, checks = counts
    if (
        type(hits) is not int
        or type(checks) is not int
        or not (checks > 0 and 0 <= hits <= checks)
    ):
        raise ValueError("Invalid grade counts")
    return score if task.startswith(("exp-", "enron-")) else hits / checks


def field_measurement(tree, passed, tests):
    """A field result is a single delivery check plus an independent quality score."""
    values = tree.findall(".//property[@name='field']")
    if (
        len(values) != 1
        or tests != 1
        or any(c.find("error") is not None for c in tree.iter("testcase"))
    ):
        raise ValueError("Missing field measurements")
    measurement = json.loads(values[0].get("value", ""))
    if not isinstance(measurement, dict) or not isinstance(
        measurement.get("metrics"), dict
    ):
        raise ValueError("Invalid field measurements")
    metrics = measurement["metrics"]
    if bool(metrics) != bool(passed) or not all(
        type(v) in (int, float) and 0 <= v <= 100
        for v in (measurement.get("points"), *metrics.values())
    ):
        raise ValueError("Invalid field measurements")
    if not passed and measurement["points"] != 0:
        raise ValueError("Missing delivery cannot earn field points")
    return measurement


def _check_score(task, tree, cases, grade):
    """Check raw scores before reusing or publishing a cached record."""
    score, passed, tests = grade["score"], grade["passed"], grade["tests"]
    if task.startswith("field-") or "field" in grade:
        field = field_measurement(tree, passed, tests)
        if (
            "fraction" in grade
            or grade.get("field") != field
            or score != field["points"] / 100
        ):
            raise ValueError("Invalid field score: " + task)
    elif "fraction" in grade:
        name, status = next(iter(cases.items()))
        owner, _, case = name.rpartition("::")
        counts = None
        if "check_hits" in grade or "check_count" in grade:
            counts = grade.get("check_hits"), grade.get("check_count")
        if (
            tests != 1
            or case != "delivery"
            or status != ("pass" if score == 1 else "failure")
            or grade["fraction"] != _delivery_fraction(owner or task, score, counts)
        ):
            raise ValueError("Invalid delivery score: " + task)
    else:
        success = pytest_success(cases)
        if score != pytest_score(task, passed, tests, success):
            raise ValueError("Invalid pytest score: " + task)


def read_tests(folder):
    try:
        return ET.parse(folder / "tests.xml")
    except ET.ParseError as exc:
        raise ValueError("Unreadable grade XML") from exc


def case_results(tree):
    """Use the same XML identity and outcome rules for new and saved grades."""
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
    if not cases or all(x == "skipped" for x in cases.values()):
        raise ValueError("No active checks")
    return cases


def pytest_success(cases):
    return all(status in ("pass", "skipped") for status in cases.values())


def verified_cases(folder, grade):
    """Require an intact score and one distinct XML entry per recorded check."""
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
    tree = read_tests(folder)
    cases = case_results(tree)
    if (
        len(cases) != grade["tests"]
        or sum(v == "pass" for v in cases.values()) != grade["passed"]
    ):
        raise ValueError("Inconsistent grade")
    _check_score(folder.name, tree, cases, grade)
    return tree, cases


def cached_grade(folder, verifier):
    """Incomplete records can be archived. A changed verifier must halt the run."""
    try:
        grade = read_json(folder / "score.json")
        verified_cases(folder, grade)
    except (FileNotFoundError, ValueError):
        return None
    if file_hash(verifier) != grade["verifier"]:
        raise ValueError("Changed verifier: " + folder.name)
    return grade


def save_delivery(dest, task, *, score, verifier, start, note, counts=None):
    """Both external adapters report a single delivery case and a separate fraction."""
    fraction = _delivery_fraction(task, score, counts)
    if type(score) not in (float, int) or not 0 <= score <= 1:
        raise ValueError("Invalid delivery grade")
    suite = ET.Element("testsuite", tests="1")
    case = ET.SubElement(suite, "testcase", classname=task, name="delivery")
    if score < 1:
        ET.SubElement(case, "failure", message="Partial or missing delivery")
    with atomic_path(dest / "tests.xml") as tmp:
        ET.ElementTree(suite).write(tmp, encoding="utf-8")
    grade = dict(
        score=score,
        fraction=fraction,
        passed=int(score == 1),
        tests=1,
        note=note,
        verifier=verifier,
        start=start,
        end=time.time(),
    )
    if counts is not None:
        grade["check_hits"], grade["check_count"] = counts
    write_json(dest / "score.json", grade)
    return grade
