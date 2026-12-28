"""Offline ports of SWE-bench-Live resolution and SWT-Bench fail-to-pass checks."""

import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET


def _outcomes(work, test):
    # The outer pytest process belongs to ShuMaster. Run the upstream suite
    # separately so it cannot reuse its imports or discover workspace tests.
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        config = scratch / "pytest.ini"
        config.write_text("[pytest]\n", encoding="utf8")
        xml = scratch / "cases.xml"
        result = subprocess.run(
            [
                sys.executable, "-I", "-B", "-X", "utf8", "-m", "pytest",
                "-q", "--tb=short", "--noconftest", "-p", "no:cacheprovider",
                "-c", str(config), "--rootdir", str(test.parent),
                "--basetemp", str(scratch / "temp"),
                "--junitxml", str(xml), str(test),
            ],
            cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf8", errors="replace", timeout=90,
        )
        print(result.stdout[-2400:])
        assert result.returncode in (0, 1) and xml.is_file(), "Suite did not run"
        outcomes = {}
        for case in ET.parse(xml).iter("testcase"):
            name = (case.get("classname"), case.get("name"))
            assert name not in outcomes, "Duplicate test"
            assert case.find("error") is None and case.find("skipped") is None, name
            outcomes[name] = case.find("failure") is None
        assert outcomes and (result.returncode == 0) == all(outcomes.values())
        return outcomes


def _fixture(name, digest):
    # official.verify stages text files with native newlines on Windows.
    text = Path(__file__).with_name(name).read_text(encoding="utf8")
    assert hashlib.sha256(text.encode()).hexdigest() == digest, "Fixture mismatch"
    return text


def check_live(expected, required, digest):
    """One resolved issue requires both the targeted cases and regressions."""
    _fixture("upstream.py", digest)
    assert all(Path(path).is_file() for path in required), "Missing project source"
    results = _outcomes(Path.cwd(), Path(__file__).with_name("upstream.py"))
    assert len(results) == expected, "Unexpected upstream test count"
    assert all(results.values()), [key for key, ok in results.items() if not ok]


def check_swt(module, before_digest, after_digest):
    """Apply only the submitted test to clean copies of the two Django snapshots."""
    before = _fixture("before.py", before_digest)
    after = _fixture("after.py", after_digest)
    assert (Path("django/utils") / module).read_text(encoding="utf8") == before, "Test-only task"
    submission = Path("test_regression.py").read_bytes()

    def evaluate(source):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            target = work / "django/utils" / module
            target.parent.mkdir(parents=True)
            (work / "django/__init__.py").touch()
            (work / "django/utils/__init__.py").touch()
            target.write_bytes(source.encode("utf8"))
            (work / "test_regression.py").write_bytes(submission)
            return _outcomes(work, work / "test_regression.py")

    old = evaluate(before)
    new = evaluate(after)
    assert old.keys() == new.keys(), "Test selection changed between versions"
    assert not all(old.values()) and all(new.values()), "Expected fail-to-pass test"
