"""Upstream issue and regression cases are graded together."""

from dev_checks import check_live


def test_issue_and_regressions():
    check_live(
        6, ["attr/__init__.py", "attrs/__init__.py", "attr/_make.py"],
        "6215532d1259ee248ba47802a3500aa91c70c2944ae9f824266baf860ccf8e09",
    )
