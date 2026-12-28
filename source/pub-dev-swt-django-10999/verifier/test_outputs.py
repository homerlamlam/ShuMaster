"""SWT-Bench Verified: reproduce the issue without changing production code."""

from dev_checks import check_swt


def test_reproduces_issue():
    check_swt(
        "dateparse.py",
        "14d6b6fecf02fb1f1e24abc3f70402df575a70ab5d9e0e1a72bde212f5623fcb",
        "16cf3b03a6567fa50b859d9fe060520b5763d97cf7912655441e97877521ff3b",
    )
