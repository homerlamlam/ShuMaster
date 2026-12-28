"""Upstream issue and regression cases are graded together."""

from dev_checks import check_live


def test_issue_and_regressions():
    check_live(
        12, ["attr/__init__.py", "attrs/__init__.py", "attr/_make.py"],
        "9e1b4013fc8e74a9117fc9c7c4a416a66be616878e18ee77048da6863a8240e7",
    )
