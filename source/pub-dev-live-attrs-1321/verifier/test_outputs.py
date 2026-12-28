"""Upstream issue and regression cases are graded together."""

from dev_checks import check_live


def test_issue_and_regressions():
    check_live(
        5, ["attr/__init__.py", "attrs/__init__.py", "attr/_make.py"],
        "58decd31a93081147a4448d7e530abe60decc541b186964164dfd8df22d9a9d7",
    )
