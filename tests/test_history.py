"""Synthetic local runs only. Incomplete pairs must not look like finished scores."""
import json
import tempfile
import unittest
from pathlib import Path

from run30 import a, papers

# isort: split
import run_history
import web_report


class HistoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "runs" / "sample"
        self.report = self.root / "report"
        self.report.mkdir(parents=True)
        (self.report / "index.html").write_text("report", "utf8")
        form = papers.read("screen")
        self.rows = [
            {"task": task, "on": {"verifier": "current", "continuous": 80},
             "off": {"verifier": "current", "continuous": 60}}
            for task in form["chosen"]
        ]
        self.summary = {
            "off": {"continuous": 60, "total": 90},
            "on": {"continuous": 80, "total": 150},
        }
        self.result = dict(selection=form, summary=self.summary, rows=self.rows)
        self.current = dict.fromkeys(form["chosen"], "current")

    def read_entry(self):
        a.save(self.report / "results.json", self.result)
        item, _ = run_history.entry(self.root, None, run_history.FILES, self.current)
        return item

    def test_selection_identifies_form_without_private_config(self):
        item = self.read_entry()
        self.assertEqual(item["title"], "极速体检")
        self.assertEqual((item["status"], item["tokens"]), ("已完成", 240))

    def test_evidence_counts_distinct_tasks_and_ignores_serialized_empty_lists(self):
        self.rows[0]["on"].update(reads="alpha", injected="['alpha', 'beta']")
        self.rows[1]["on"].update(injected=["alpha"])
        self.rows[2]["on"].update(reads=" , ", injected="[]")
        self.assertEqual(self.read_entry()["evidence"], 2)
        self.rows[2]["on"]["injected"] = "[bad"
        item = self.read_entry()
        self.assertEqual((item["status"], item["evidence"]), ("已完成", 2))

    def test_active_then_complete_then_stop_take_precedence_over_partial_output(self):
        self.read_entry()
        (self.root.parent / (".stop-" + self.root.name)).touch()
        running, _ = run_history.entry(
            self.root, self.root, run_history.FILES, self.current
        )
        self.assertEqual(running["status"], "运行中")
        self.assertIsNone(running["on"])
        self.assertEqual(self.read_entry()["status"], "已完成")
        self.rows.pop()
        self.assertEqual(self.read_entry()["status"], "已停止")

    def test_regrade_uses_its_timestamp_and_root_archive(self):
        self.root = self.root.parent / "web-20260514-024510-example-regraded"
        self.report = self.root / "report"
        self.report.mkdir(parents=True)
        (self.report / "index.html").touch()
        (self.root / (self.root.name + "-return.zip")).touch()
        item = self.read_entry()
        self.assertEqual(item["date"], "2026-05-14 02:45:10")
        self.assertEqual(item["status"], "复判")
        self.assertIn("return.zip", item["files"])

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

    def test_legacy_report_still_requires_two_arms_and_unique_tasks(self):
        del self.result["selection"]
        for invalid in ({"task": "other", "on": {"continuous": 50}}, self.rows[0]):
            with self.subTest(row=invalid):
                self.result["rows"] = [*self.rows, invalid]
                item = self.read_entry()
                self.assertEqual(item["status"], "报告不完整")
                self.assertIsNone(item["tokens"])

    def test_embedded_subset_cannot_override_the_original_paper(self):
        form = self.result["selection"]
        a.save(self.root / "frozen.json", form)
        self.result["selection"] = dict(form, chosen=form["chosen"][:-1])
        self.rows.pop()
        item = self.read_entry()
        self.assertEqual((item["status"], item["count"]), ("报告不完整", 3))
        self.assertFalse(web_report.progress(self.root)["complete"])

    def test_conflicting_profile_cannot_advertise_another_papers_score(self):
        form = self.result["selection"]
        a.save(self.root / "frozen.json", form)
        for key in ("config", "selection"):
            with self.subTest(source=key):
                self.result["selection"] = dict(
                    form, profile="quick" if key == "selection" else "screen"
                )
                a.save(
                    self.root / "config.json",
                    dict(profile="quick" if key == "config" else "screen"),
                )
                item = self.read_entry()
                self.assertEqual(item["status"], "报告不完整")
                self.assertIsNone(item["on"])
                self.assertFalse(web_report.progress(self.root)["complete"])

    def test_bad_selection_does_not_widen_the_tasks_counted_by_status(self):
        a.save(self.root / "runs/on/unrelated.json", dict(total=650, seconds=15))
        trace = self.root / "trace/on"
        trace.mkdir(parents=True)
        for name in ("unrelated", "pending", "probe-a123456789"):
            (trace / (name + ".jsonl")).touch()
        for broken in (None, [], ["x", "x"], "task"):
            with self.subTest(chosen=broken):
                self.result["selection"] = dict(profile="screen", chosen=broken)
                self.read_entry()
                status = web_report.progress(self.root)
                self.assertFalse(status["complete"])
                self.assertEqual(status["completed_answers"], 0)
                self.assertEqual(status["spent_tokens"], 0)
                self.assertEqual(status["in_progress"], ["on/pending"])

    def test_impossible_row_or_conflicting_summary_is_not_a_score(self):
        for bad in (float("nan"), True, -1, 100.1, 20):
            with self.subTest(value=bad):
                self.rows[-1]["on"]["continuous"] = bad
                item = self.read_entry()
                self.assertEqual(item["status"], "报告不完整")
                self.assertIsNone(item["on"])

    def test_finished_parallel_run_uses_report_wall_time_and_omits_probe_traces(self):
        self.summary.update(wall=14.8, with_grading=15.6)
        self.read_entry()
        for arm in ("on", "off"):
            trace = self.root / "trace" / arm / "probe-a123456789.jsonl"
            trace.parent.mkdir(parents=True)
            trace.touch()
            for row in self.rows:
                a.save(self.root / "runs" / arm / (row["task"] + ".json"),
                       dict(exit_code=0, total=50 if arm == "on" else 30, seconds=8))
        progress = web_report.progress(self.root)
        self.assertEqual(progress["elapsed_seconds"], 15.6)
        self.assertEqual(progress["in_progress"], [])
        self.assertEqual(
            (progress["completed_answers"], progress["spent_tokens"]), (6, 240)
        )

    def test_report_alone_preserves_answer_and_token_totals(self):
        self.summary["wall"] = 9.2
        self.read_entry()
        progress = web_report.progress(self.root)
        self.assertTrue(progress["complete"])
        self.assertEqual(
            (progress["completed_answers"], progress["expected_answers"]), (6, 6)
        )
        self.assertEqual(
            (progress["spent_tokens"], progress["elapsed_seconds"]), (240, 9.2)
        )

    def test_only_form_answers_and_task_traces_count_toward_progress(self):
        form = self.result["selection"]
        a.save(self.root / "frozen.json", form)
        good, unfinished, failed = form["chosen"]
        for name in (good, unfinished, failed, "probe-a123456789", "foreign"):
            path = self.root / "trace/on" / (name + ".jsonl")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        for name, record in (
            (good, dict(total=120, seconds=10)),
            ("foreign", dict(total=500, seconds=100)),
            (failed, dict(exit_code=1, total=0)),
            (unfinished, dict(exit_code=0, k="wrong", total=200)),
        ):
            a.save(self.root / "runs/on" / (name + ".json"), record)
        progress = web_report.progress(self.root)
        self.assertEqual(
            (progress["completed_answers"], progress["spent_tokens"]), (1, 120)
        )
        self.assertEqual(progress["in_progress"], ["on/" + unfinished])
        self.assertEqual(progress["estimated_remaining_seconds"], 10.0)

    def test_incomplete_record_cannot_raise_the_answer_count(self):
        a.save(self.root / "frozen.json", self.result["selection"])
        for record in (
            {"exit_code": 0},
            {"exit_code": False, "total": 4},
            {"total": -1},
            {"total": True},
            {"arm": "off", "total": 17},
            {"exit_code": 0, "total": 12, "usage": []},
        ):
            with self.subTest(record=record):
                task = self.rows[0]["task"]
                a.save(self.root / "runs/on" / (task + ".json"), record)
                self.assertEqual(web_report.progress(self.root)["completed_answers"], 0)
