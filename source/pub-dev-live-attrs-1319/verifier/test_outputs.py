"""Upstream issue and regression cases are graded together."""

from dev_checks import check_live


def test_issue_and_regressions():
    check_live(
        10, ["attr/__init__.py", "attrs/__init__.py", "attr/_make.py"],
        "6baa9f0cb28e6c9754fe12f28166c58c937abdebdc10a15ec13b91b06a24b75e",
    )
