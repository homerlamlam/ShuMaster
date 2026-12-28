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
                (dest / "tests.xml").write_text("<testsuite><testcase/></testsuite>")
                return subprocess.CompletedProcess(cmd, 0, b"", b"")

            with patch.dict("os.environ", {"PYTEST_ADDOPTS": "--collect-only"}), patch(
                "subprocess.run", run
            ), patch("sys.stdout", new_callable=io.StringIO):
                result = o.verify(root, "video", source=src, python=sys.executable)
            self.assertEqual(result["passed"], 1)
