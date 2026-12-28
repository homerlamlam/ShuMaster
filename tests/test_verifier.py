"""Keep verifier collection inside the current task on Windows."""

import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from run30 import o


class VerifierTests(unittest.TestCase):
    def test_cached_score_must_follow_the_task_scoring_rule(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            verifier = root / "source/test_outputs.py"
            verifier.parent.mkdir()
            verifier.write_bytes(b"# fixture")
            for task, body, score in (
                ("demo", "<failure/>", 0),
                ("demo", "<skipped/>", 1),
                ("lab-unit-harmonization", "<failure/>", 0.5),
                ("dialogue-parser", "<skipped/>", 0.5),
            ):
                dest = root / "checks" / task
                grade = dict(
                    verifier=o.digest(verifier), passed=1, tests=2, score=score, end=2
                )
                o.save(dest / "score.json", grade)
                (dest / "tests.xml").write_text(
                    '<testsuite><testcase name="ok"/><testcase name="other">' + body
                    + '</testcase></testsuite>', "utf8")
                with self.subTest(task=task, body=body):
                    self.assertEqual(o.cached_grade(dest, verifier), grade)
                    o.save(dest / "score.json", dict(grade, score=0.9))
                    self.assertIsNone(o.cached_grade(dest, verifier))

    def test_skipped_only_checks_are_not_a_cached_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            verifier = folder / "test_outputs.py"
            verifier.write_bytes(b"# fixture")
            o.save(folder / "score.json", dict(
                verifier=o.digest(verifier), passed=0, tests=1, score=0, end=2))
            (folder / "tests.xml").write_text(
                '<testcase name="check"><skipped/></testcase>', "utf8"
            )
            self.assertIsNone(o.cached_grade(folder, verifier))

    def test_direct_verification_will_not_reuse_an_unsubstantiated_grade(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            dest = root / "checks/demo"
            src = root / "source"
            src.mkdir()
            verifier = src / "test_outputs.py"
            verifier.write_bytes(b"# verifier")
            grade = dict(verifier=o.digest(verifier), score=1, passed=1, tests=1, end=2)
            o.save(dest / "score.json", grade)
            xml = dest / "tests.xml"
            for content in ("<broken", '<testcase name="check"><failure/></testcase>'):
                with self.subTest(xml=content):
                    xml.write_text(content, "utf8")
                    with self.assertRaises(ValueError):
                        o.verify(root, "demo", source=src, python=sys.executable)
                    self.assertEqual(xml.read_text("utf8"), content)
            xml.write_text('<testcase name="check"/>', "utf8")
            self.assertEqual(
                o.verify(root, "demo", source=src, python=sys.executable), grade
            )

    def test_fresh_grade_cannot_publish_xml_that_the_cache_would_reject(self):
        cases = [
            ("<testcase/>", 0),
            ('<testcase name="x"/><testcase name="x"/>', 0),
            ('<testcase name="x"><failure/></testcase>', 0),
            ('<testcase name="x"/>', 1),
            ('<testcase name="x"><skipped/></testcase>', 0),
        ]
        for xml, code in cases:
            with self.subTest(xml=xml, code=code), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                source = root / "source"
                source.mkdir()
                (source / "test_outputs.py").write_bytes(b"# fixture")
                folder = root / "checks/demo"

                def emit(cmd, *, body=xml, status=code, dest=folder, **kwargs):
                    (dest / "tests.xml").write_text(
                        "<testsuite>" + body + "</testsuite>", "utf8"
                    )
                    return subprocess.CompletedProcess(cmd, status, b"", b"")

                with patch("subprocess.run", emit), self.assertRaises(ValueError):
                    o.verify(root, "demo", source=source, python=sys.executable)
                self.assertFalse((folder / "score.json").exists())
                self.assertTrue((folder / "tests.xml").is_file())

    def test_orphaned_xml_cannot_become_a_fresh_score(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            source.mkdir()
            (source / "test_outputs.py").write_bytes(b"# fixture")
            dest = root / "checks/demo"
            dest.mkdir(parents=True)
            previous = b'<testsuite><testcase name="old"/></testsuite>'
            (dest / "tests.xml").write_bytes(previous)
            with (
                patch(
                    "subprocess.run",
                    return_value=subprocess.CompletedProcess([], 0, b"", b""),
                ) as run,
                self.assertRaises(ValueError),
            ):
                o.verify(root, "demo", source=source, python=sys.executable)
            run.assert_not_called()
            self.assertEqual((dest / "tests.xml").read_bytes(), previous)
            self.assertFalse((dest / "score.json").exists())

    def test_collection_root_is_task_directory(self):
        with tempfile.TemporaryDirectory(prefix="鍒ゅ垎 娴嬭瘯 ") as tmp:
            root = Path(tmp).resolve()
            dest = root / "checks/video"
            src = root / "source"
            src.mkdir()
            (root / "work/video").mkdir(parents=True)
            (src / "test_outputs.py").write_text("def test_one(): pass", "utf8")

            def run(cmd, **kwargs):
                config = Path(cmd[cmd.index("-c") + 1])
                self.assertEqual(config.parent, dest)
                self.assertEqual(config.read_text("utf8").strip(), "[pytest]")
                self.assertIn("--rootdir=" + str(dest), cmd)
                self.assertIn(str(dest / "test_outputs.py"), cmd)
                self.assertNotIn("PYTEST_ADDOPTS", kwargs["env"])
                (dest / "tests.xml").write_text(
                    '<testsuite><testcase name="test_one"/></testsuite>'
                )
                return subprocess.CompletedProcess(cmd, 0, b"", b"")

            with patch.dict("os.environ", {"PYTEST_ADDOPTS": "--collect-only"}), patch(
                "subprocess.run", run
            ), patch("sys.stdout", new_callable=io.StringIO):
                result = o.verify(root, "video", source=src, python=sys.executable)
            self.assertEqual(result["passed"], 1)
            self.assertEqual(o.cached_grade(dest, src / "test_outputs.py"), result)
