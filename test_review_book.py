"""Evidence for fixed-name, in-place workbook tasks, without regrading."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run30
from scripts import review


class ReviewBookTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.dest = self.root / "report"
        self.dest.mkdir()

    def files(self, task="weighted-gdp-calc", name="gdp.xlsx"):
        locations = ["source/" + task + "/environment", "on/" + task, "verify/on/work/" + task]
        paths = []
        for folder in locations:
            f = self.root / folder / name
            f.parent.mkdir(parents=True)
            f.write_bytes(b"input")
            paths.append(f)
        self.task = task
        return paths

    def page(self):
        return review.outputs(self.root, "on", self.task, self.dest, "q1-on-")

    def test_wrong_filename_leaves_score_and_input_untouched(self):
        src, final, checked = self.files()
        final.with_name("gdp_completed.XLSX").write_bytes(b"other")
        out = self.page()
        self.assertIn("gdp.xlsx", out)
        self.assertIn("与原始输入相同", out)
        self.assertIn("另存", out)
        self.assertIn("gdp_completed.XLSX", out)
        self.assertEqual([p.read_bytes() for p in self.dest.iterdir()], [b"other"])
        self.assertEqual([p.read_bytes() for p in (src, final, checked)], [b"input"] * 3)

    def test_in_place_uses_grading_copy_not_later_changes(self):
        _, _, checked = self.files("shock-analysis-demand", "test_demand.xlsx")
        checked.write_bytes(b"other")
        out = self.page()
        self.assertIn("test_demand.xlsx", out)
        self.assertIn("与原始输入不同", out)
        self.assertNotIn("另存", out)
        self.assertNotIn("没有可展示", out)
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_missing_comparison_is_not_inferred(self):
        _, _, checked = self.files()
        checked.unlink()
        out = self.page()
        self.assertIn("无法核对", out)
        self.assertNotIn("与原始输入相同", out)

    def test_linked_file_is_not_evidence(self):
        _, _, checked = self.files()
        os.link(checked, self.root / "alias.xlsx")
        self.assertIn("无法核对", self.page())

    def test_unreadable_source_cannot_break_report(self):
        self.files()
        with patch.object(Path, "open", side_effect=PermissionError):
            self.assertIn("无法核对", self.page())

    def test_grading_uses_only_the_named_workbook(self):
        _, final, _ = self.files()
        final.with_name("another.xlsx").write_bytes(b"other")
        with (
            patch.object(run30.grade30.sp, "run") as calculate,
            patch.object(run30.grade30.o, "verify") as verify,
        ):
            run30.grade30.grade(self.root, "on", self.task)
        calculate.assert_called_once()
        self.assertEqual(Path(calculate.call_args.args[0][-1]).name, "gdp.xlsx")
        verify.assert_called_once()

    def test_other_tasks_unchanged(self):
        self.files("unrelated")
        self.assertEqual(self.page(), "没有可展示的新增文件。")
        self.assertFalse(list(self.dest.iterdir()))
