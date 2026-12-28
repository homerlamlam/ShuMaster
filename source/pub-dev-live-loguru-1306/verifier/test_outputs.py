"""Upstream issue and regression cases are graded together."""

from dev_checks import check_live


def test_issue_and_regressions():
    check_live(
        29, ["loguru/_colorama.py"],
        "09872f6b01de05b2b4b77463de972a468666b756d7bae97624403c4147e43a49",
    )
