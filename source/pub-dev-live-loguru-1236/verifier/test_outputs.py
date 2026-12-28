"""Upstream issue and regression cases are graded together."""

from dev_checks import check_live


def test_issue_and_regressions():
    check_live(
        21, ["loguru/_colorizer.py"],
        "38a39cd771c69cecc34056c02b47497cd8c1f75d85275c2d579d4c45f5c5a5ef",
    )
