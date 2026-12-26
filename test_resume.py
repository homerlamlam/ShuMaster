"""Check resume eligibility in an isolated fixture. No real scan, CLI or model."""
import hashlib
import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run30
from run30 import a, papers
import health
import run_history


class ProbeBoundary(Exception):
    """The next step would spend model quota."""


class ResumeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "runs" / "sample"
        form = papers.path("screen")
        shutil.copyfile(form, self.base / "screen.json")
        a.save(self.base / "manifest.json", {"screen.json": run30.sha(form)})
        self.root.mkdir(parents=True)
        shutil.copyfile(form, self.root / "frozen.json")
        self.cfg = dict(provider="codex", id="sample", requested_model="demo", skill="",
                        effort="medium", workers=5, desktop=False, cli="fixture", profile="screen",
                        model="demo", counts={"on": 1, "off": 0}, inventory={"on": ["sheets"], "off": []},
                        form=run30.sha(form), bundle=run30.sha(self.base / "manifest.json"))
        a.save(self.root / "config.json", self.cfg)
        a.save(self.root / "ready.json", True)
        for task in papers.read("screen")["chosen"]:
            for arm in ("on", "off"):
                (self.root / arm / task).mkdir(parents=True)
                a.save(self.root / "preflight" / arm / (task + ".json"), dict(
                    count=int(arm == "on"), limit=30, prompt=task, inputs={},
                    prompt_hash=hashlib.sha256(task.encode()).hexdigest()))
        self.last = "3d-scan-calc"

    def attempt(self, effort="medium", extra=()):
        args = run30.parse_args(["resume", "--confirmed", "--id", "sample", "--agent", "codex", "--model",
                                 "demo", "--form", "screen", "--effort", effort, *extra])
        with (
            patch.object(run30, "BASE", self.base),
            patch.object(run30, "parse_args", return_value=args),
            patch.object(run30.o, "BANK", self.base, create=True),
            patch.object(a, "MODEL", "demo", create=True),
            patch.object(a, "EFFORT", "medium", create=True),
            patch.dict(os.environ),
            patch.object(health, "scan", return_value=self.base),
            patch.object(run_history, "register"),
            patch.object(run30.native, "which", return_value=["fixture"]),
            patch.object(run30.shutil, "which", return_value="fixture"),
            patch.object(run30.sp, "check_output", return_value="fixture"),
            patch.object(run30, "probes", side_effect=ProbeBoundary),
            patch("sys.stdout", new_callable=io.StringIO),
        ):
            run30.main()

    def test_prepared_run_reaches_probe_boundary(self):
        with self.assertRaises(ProbeBoundary):
            self.attempt()

    def save_trial(self, arm):
        name = self.last + ".json"
        pre = a.read(self.root / "preflight" / arm / name)
        a.save(self.root / "runs" / arm / name,
               dict(k=self.last, arm=arm, model="demo", effort="medium", skill_count=pre["count"],
                    prompt_hash=pre["prompt_hash"], exit_code=0, total=5, usage=[{"input_tokens": 5}]))
        a.save(self.root / "evidence" / arm / name,
               dict(thread="finished", names=self.cfg["inventory"][arm], count=pre["count"]))

    def test_saved_model_or_effort_drift_stops_before_probes(self):
        self.save_trial("on")
        path = self.root / "runs/on" / (self.last + ".json")
        saved = a.read(path)
        for key in ("model", "effort"):
            with self.subTest(key=key):
                a.save(path, {**saved, key: "changed"})
                with self.assertRaisesRegex(RuntimeError, self.last):
                    self.attempt()

    def test_saved_answer_from_different_task_or_arm_is_rejected(self):
        self.save_trial("on")
        path = self.root / "runs/on" / (self.last + ".json")
        saved = a.read(path)
        for change in (dict(arm="off"), dict(k="another")):
            with self.subTest(change=change):
                a.save(path, {**saved, **change})
                with self.assertRaisesRegex(RuntimeError, self.last):
                    self.attempt()

    def test_saved_inventory_drift_stops_before_probes(self):
        for part, change in (("evidence", dict(names=["other"])), ("evidence", dict(count=2)),
                             ("runs", dict(skill_count=0)), ("preflight", dict(count=0))):
            with self.subTest(part=part, change=change):
                self.save_trial("on")
                path = self.root / part / "on" / (self.last + ".json")
                saved = a.read(path)
                a.save(path, {**saved, **change})
                try:
                    with self.assertRaisesRegex(RuntimeError, self.last):
                        self.attempt()
                finally:
                    a.save(path, saved)

    def test_missing_native_model_evidence_stops_before_probes(self):
        self.save_trial("on")
        a.save(self.root / "config.json", dict(self.cfg, provider="gemini"))
        with self.assertRaisesRegex(RuntimeError, self.last):
            run30.check_resume(self.root, papers.path("screen"))

    def test_valid_native_evidence_still_accepted(self):
        self.save_trial("on")
        path = self.root / "evidence/on" / (self.last + ".json")
        a.save(path, dict(a.read(path), model="demo"))
        for provider in ("claude", "gemini", "agy"):
            with self.subTest(provider=provider):
                a.save(self.root / "config.json", dict(self.cfg, provider=provider))
                run30.check_resume(self.root, papers.path("screen"))

    def test_codex_model_is_still_required_at_trial_time(self):
        self.save_trial("on")
        with patch.object(run30, "codex_context"), patch("sys.stdout", new_callable=io.StringIO):
            with self.assertRaisesRegex(RuntimeError, "Model changed"):
                run30.trial(self.root, None, self.cfg, "on", self.last)

    def test_finished_retry_is_allowed_and_default_codex_effort_is_rechecked(self):
        (self.root / "rejected/on" / self.last).mkdir(parents=True)
        self.save_trial("on")
        (self.root / "on" / self.last / "answer.txt").write_text("a finished answer", "utf8")
        with self.assertRaises(ProbeBoundary):
            self.attempt(effort="default")

    def test_new_file_in_unstarted_work_is_preserved_and_rejected(self):
        extra = self.root / "off" / self.last / "extra.txt"
        extra.write_text("extra", "utf8")
        with self.assertRaisesRegex(RuntimeError, "input"):
            self.attempt()
        self.assertEqual(extra.read_text("utf8"), "extra")

    def test_pristine_and_changed_task_inputs(self):
        for arm in ("on", "off"):
            pre = self.root / "preflight" / arm / (self.last + ".json")
            inputs = {"data.txt": hashlib.sha256(b"same").hexdigest()}
            a.save(pre, dict(a.read(pre), inputs=inputs))
            (self.root / arm / self.last / "data.txt").write_bytes(b"same")
        with self.assertRaises(ProbeBoundary):
            self.attempt()
        changed = self.root / "on" / self.last / "data.txt"
        changed.write_bytes(b"edit")
        with self.assertRaisesRegex(RuntimeError, "input"):
            self.attempt()
        self.assertEqual(changed.read_bytes(), b"edit")

    def test_missing_input_in_unstarted_work(self):
        for arm in ("on", "off"):
            pre = self.root / "preflight" / arm / (self.last + ".json")
            a.save(pre, dict(a.read(pre), inputs={"missing.txt": hashlib.sha256(b"lost").hexdigest()}))
        with self.assertRaisesRegex(RuntimeError, "input"):
            self.attempt()

    def test_finished_and_unstarted_arms_must_have_started_equal(self):
        self.save_trial("on")
        pre = self.root / "preflight/on" / (self.last + ".json")
        a.save(pre, dict(a.read(pre), inputs={"other": None}))
        with self.assertRaisesRegex(RuntimeError, "input"):
            self.attempt()

    def test_repeated_session_stops_before_probes(self):
        self.save_trial("on")
        self.save_trial("off")
        with self.assertRaisesRegex(RuntimeError, "Repeated session"):
            self.attempt()

    def test_broken_evidence_is_preserved(self):
        self.save_trial("on")
        evidence = self.root / "evidence/on" / (self.last + ".json")
        evidence.write_bytes(b'{"thread":')
        with self.assertRaisesRegex(RuntimeError, self.last):
            self.attempt()
        self.assertEqual(evidence.read_bytes(), b'{"thread":')

    def test_stop_request_is_preserved(self):
        marker = self.root.parent / ".stop-sample"
        marker.touch()
        with self.assertRaisesRegex(RuntimeError, "SHU_USER_STOP"):
            self.attempt()
        self.assertTrue(marker.exists())

    def test_incomplete_preparation_stops_before_probes(self):
        a.save(self.root / "ready.json", False)
        with self.assertRaisesRegex(RuntimeError, "Incomplete setup"):
            self.attempt()

    def test_changed_form_stops_before_probes(self):
        a.save(self.root / "frozen.json", papers.read("quick"))
        with self.assertRaisesRegex(RuntimeError, "Form changed"):
            self.attempt()

    def test_incomplete_saved_result_stops_before_probes(self):
        a.save(self.root / "runs/on" / (self.last + ".json"), {"exit_code": 1})
        with self.assertRaisesRegex(RuntimeError, self.last):
            self.attempt()

    def test_mismatched_pair_stops_before_probes(self):
        path = self.root / "preflight/off" / (self.last + ".json")
        a.save(path, dict(a.read(path), prompt="changed", prompt_hash=hashlib.sha256(b"changed").hexdigest()))
        with self.assertRaisesRegex(RuntimeError, self.last):
            self.attempt()

    def test_partial_trace_in_last_pair_stops_before_probes(self):
        trace = self.root / "trace/off" / (self.last + ".jsonl")
        trace.parent.mkdir(parents=True)
        trace.write_bytes(b"partial")
        with self.assertRaisesRegex(RuntimeError, self.last):
            self.attempt()
        self.assertEqual(trace.read_bytes(), b"partial")

    def test_unfinished_fallback_stops_before_probes(self):
        (self.root / "rejected/on" / self.last).mkdir(parents=True)
        with self.assertRaisesRegex(RuntimeError, self.last):
            self.attempt()

    def test_changed_prompt_stops_before_probes(self):
        path = self.root / "preflight/off" / (self.last + ".json")
        a.save(path, dict(a.read(path), prompt="changed"))
        with self.assertRaisesRegex(RuntimeError, self.last):
            self.attempt()

    def test_changed_explicit_effort_stops_before_probes(self):
        with self.assertRaisesRegex(RuntimeError, "Incompatible resume"):
            self.attempt(effort="high")

    def test_incompatible_retry_does_not_move_unfinished_work(self):
        partial = self.root / "on" / self.last / "draft.txt"
        partial.write_text("partial", "utf8")
        a.save(self.root / "config.json", dict(self.cfg, cli="different"))
        with self.assertRaisesRegex(RuntimeError, "Incompatible resume"):
            self.attempt(extra=["--retry-failed"])
        self.assertEqual(partial.read_text("utf8"), "partial")
        self.assertFalse((self.root / "rejected").exists())

    def test_retry_preparation_failure_preserves_partial_work_and_trace(self):
        work = self.root / "on" / self.last / "draft.txt"
        work.write_text("draft", "utf8")
        trace = self.root / "trace/on" / (self.last + ".jsonl")
        trace.parent.mkdir(parents=True)
        trace.write_bytes(b"partial")
        with (patch.object(run30.pilot30, "prepare_work", side_effect=OSError("disk full")),
              self.assertRaisesRegex(OSError, "disk full")):
            self.attempt(extra=["--retry-failed"])
        self.assertEqual(work.read_text("utf8"), "draft")
        self.assertEqual(trace.read_bytes(), b"partial")
        self.assertFalse((self.root / "rejected").exists())

    def test_unpaired_grade_is_rejected_then_archived_on_explicit_retry(self):
        grade = self.root / "verify/on/checks" / self.last / "score.json"
        (self.root / "source" / self.last / "environment").mkdir(parents=True)
        a.save(grade, {"previous": True})
        with self.assertRaisesRegex(RuntimeError, self.last):
            self.attempt()
        self.assertTrue(grade.exists())
        with self.assertRaises(ProbeBoundary):
            self.attempt(extra=["--retry-failed"])
        self.assertFalse(grade.exists())
        [saved] = (self.root / "rejected").glob("retry-*/on/*/checks/score.json")
        self.assertTrue(a.read(saved)["previous"])

    def test_retry_failed_isolates_partial_trial_and_reaches_probe_boundary(self):
        self.save_trial("on")
        src_env = self.root / "source" / self.last / "environment"
        src_env.mkdir(parents=True)
        (src_env / "data.txt").write_bytes(b"orig")
        pre = self.root / "preflight/off" / (self.last + ".json")
        inputs = {"data.txt": hashlib.sha256(b"orig").hexdigest()}
        a.save(pre, dict(a.read(pre), inputs=inputs))
        pre_on = self.root / "preflight/on" / (self.last + ".json")
        a.save(pre_on, dict(a.read(pre_on), inputs=inputs))
        (self.root / "off" / self.last / "data.txt").write_bytes(b"corrupted")
        (self.root / "off" / self.last / "partial.txt").write_text("junk", "utf8")
        trace = self.root / "trace/off" / (self.last + ".jsonl")
        trace.parent.mkdir(parents=True, exist_ok=True)
        trace.write_bytes(b"partial-trace")
        # Plain resume still strictly rejects partial trace.
        with self.assertRaisesRegex(RuntimeError, self.last):
            self.attempt()
        # With --retry-failed, partial trial is archived and clean input restored.
        with self.assertRaises(ProbeBoundary):
            self.attempt(extra=("--retry-failed",))
        self.assertTrue((self.root / "runs/on" / (self.last + ".json")).is_file())
        self.assertFalse(trace.exists())
        self.assertEqual((self.root / "off" / self.last / "data.txt").read_bytes(), b"orig")
        self.assertFalse((self.root / "off" / self.last / "partial.txt").exists())
        archived = list((self.root / "rejected").glob("retry-*/off/" + self.last + "/trace.jsonl"))
        self.assertEqual(len(archived), 1)
        self.assertEqual(archived[0].read_bytes(), b"partial-trace")
