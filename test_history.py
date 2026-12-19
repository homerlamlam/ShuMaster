"""Synthetic local runs only. Incomplete pairs must not look like finished scores."""
import json
import tempfile
import unittest
from pathlib import Path

from run30 import a, papers
import run_history
import web_report


class HistoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "runs" / "sample"
        self.report = self.root / "report"
        self.report.mkdir(parents=True)
        (self.report / "index.html").write_text("report", "utf8")
        form = papers.read("screen")
        self.rows = [
            {"task": task, "on": {"verifier": "current", "continuous": 80},
             "off": {"verifier": "current", "continuous": 60}}
            for task in form["chosen"]
        ]
        self.summary = {"off": {"continuous": 60, "total": 90}, "on": {"continuous": 80, "total": 150}}
        self.result = dict(selection=form, summary=self.summary, rows=self.rows)
        self.current = dict.fromkeys(form["chosen"], "current")

    def read_entry(self):
        a.save(self.report / "results.json", self.result)
        item, _ = run_history.entry(self.root, None, web_report.FILES, self.current)
        return item

    def test_selection_identifies_form_without_private_config(self):
        item = self.read_entry()
        self.assertEqual(item["title"], "极速体检")
        self.assertEqual((item["status"], item["tokens"]), ("已完成", 240))

    def test_partial_results_do_not_advertise_full_scores(self):
        self.rows.pop()
        item = self.read_entry()
        self.assertEqual(item["status"], "报告不完整")
        self.assertIsNone(item["on"])
        self.assertIsNone(item["off"])

    def test_missing_arm_is_not_a_completed_pair(self):
        for arm in ("off", "on"):
            with self.subTest(arm=arm):
                saved = self.rows[0].pop(arm)
                self.assertEqual(self.read_entry()["status"], "报告不完整")
                self.rows[0][arm] = saved

    def test_missing_tokens_are_not_presented_as_a_complete_total(self):
        del self.summary["on"]["total"]
        item = self.read_entry()
        self.assertEqual(item["status"], "已完成")
        self.assertIsNone(item["tokens"])

    def test_invalid_score_does_not_break_all_history_json(self):
        self.summary["on"]["continuous"] = float("nan")
        item = self.read_entry()
        json.dumps(item, allow_nan=False)
        self.assertEqual(item["status"], "报告不完整")
        self.assertIsNone(item["on"])

    def test_old_control_verifier_also_marks_different(self):
        self.rows[-1]["off"]["verifier"] = "old"
        self.assertTrue(self.read_entry()["different"])

    def test_legacy_summary_without_selection_keeps_its_scores(self):
        del self.result["selection"]
        item = self.read_entry()
        self.assertEqual((item["status"], item["on"], item["off"]), ("已完成", 80, 60))
