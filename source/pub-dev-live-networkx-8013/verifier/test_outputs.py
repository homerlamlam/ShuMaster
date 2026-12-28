"""Upstream issue and regression cases are graded together."""

from dev_checks import check_live


def test_issue_and_regressions():
    check_live(
        12, ["breadth_first_search.py"],
        "afff5342b5267634c829fae76b6d7443bd858863a59d61c4ab10bd0f99fc5c3f",
    )
