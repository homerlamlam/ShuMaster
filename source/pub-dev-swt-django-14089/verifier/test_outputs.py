"""SWT-Bench Verified: reproduce the issue without changing production code."""

from dev_checks import check_swt


def test_reproduces_issue():
    check_swt(
        "datastructures.py",
        "f76723cd0ff0f4f85329703a3a0c0e6149e62295f9bea7e8ac7a342622f612c0",
        "9e6f68d6ac6488b5486e6645e01cf66c424e1e7aaa2e343284e0c8268b2909cf",
    )
