"""Upstream issue and regression cases are graded together."""

from dev_checks import check_live


def test_issue_and_regressions():
    check_live(
        12, ["attr/__init__.py", "attrs/__init__.py", "attr/_make.py"],
        "cb397564eefa930a9fffc7218505fa692fc568f61241c36d47e5768fe33ef9a5",
    )
