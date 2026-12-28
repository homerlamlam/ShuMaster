"""Compare synthetic return archives via the public CLI in a temporary directory."""
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

import run30


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.csv = self.base / "comparison.csv"
        self.csv.write_bytes(b"previous comparison")
        paper = run30.papers.read("screen")
        self.cfg = dict(
            id="demo",
            profile="screen",
            provider="codex",
            model="demo",
            effort="low",
            skills="example",
            counts={"on": 1, "off": 0},
            form=run30.sha(run30.papers.path("screen")),
        )
        rows = []
        for i, task in enumerate(paper["chosen"]):
            record = dict(
                model="demo",
                effort="low",
                prompt_hash=task,
                total=10,
                seconds=1,
                start=i * 2,
                end=i * 2 + 1,
                verified=i * 2 + 2,
                uncached_plus_output=10,
                verifier=run30.sha(
                    run30.BASE / "source" / task / "verifier/test_outputs.py"
                ),
            )
            rows.append(
                dict(
                    task=task,
                    on=dict(record, skill_count=1, score=0, continuous=50),
                    off=dict(record, skill_count=0, score=100, continuous=100),
                )
            )
        side = dict(total=30, seconds=3, uncached_plus_output=30)
        summary = dict(
            on=dict(side, score=0, continuous=50),
            off=dict(side, score=100, continuous=100),
            score={"delta": -100},
            continuous={"delta": -50},
            wall=5,
            with_grading=6,
        )
        self.data = dict(selection=paper, rows=rows, summary=summary, agent="codex")

    def archive(self, name):
        with ZipFile(self.base / name, "w") as archive:
            archive.writestr("config.json", json.dumps(self.cfg))
            archive.writestr("results.json", json.dumps(self.data))
        return name

    def compare(self, empty=False, first=None):
        files = [first] if first else []
        if not empty:
            files.append(self.archive("test.zip"))
        return subprocess.run(
            [sys.executable, "-B", str(run30.BASE / "compare.py"), *files],
            cwd=self.base,
            capture_output=True,
            timeout=15,
        )

    def assert_rejected(self, empty=False):
        result = self.compare(empty)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.csv.read_bytes(), b"previous comparison")

    def test_valid_loss_is_exported(self):
        result = self.compare()
        self.assertEqual(result.returncode, 0, result.stderr)
        with self.csv.open(encoding="utf-8-sig", newline="") as stream:
            row, = csv.DictReader(stream)
        self.assertEqual(float(row["delta"]), -50)
        self.assertEqual(float(row["reward_delta"]), -100)

    def test_no_archives_preserves_last_comparison(self):
        self.assert_rejected(empty=True)

    def test_bad_second_archive_preserves_last_comparison(self):
        earlier = self.archive("first.zip")
        self.cfg["id"] = "second"
        self.data["summary"]["score"]["delta"] = 100
        self.assertNotEqual(self.compare(first=earlier).returncode, 0)
        self.assertEqual(self.csv.read_bytes(), b"previous comparison")

    def test_two_valid_archives_with_unavailable_cache_metrics(self):
        earlier = self.archive("first.zip")
        self.cfg.update(id="second", provider="agy")
        self.data["agent"] = "agy"
        for arm in ("off", "on"):
            self.data["summary"][arm]["uncached_plus_output"] = None
            for row in self.data["rows"]:
                row[arm]["uncached_plus_output"] = None
        result = self.compare(first=earlier)
        self.assertEqual(result.returncode, 0, result.stderr)
        with self.csv.open(encoding="utf-8-sig", newline="") as stream:
            one, two = csv.DictReader(stream)
        self.assertEqual((one["run"], two["run"]), ("demo", "second"))
        self.assertEqual(
            (one["uncached_plus_output_on"], two["uncached_plus_output_on"]), ("30", "")
        )

    def test_wrong_uncached_total(self):
        self.data["summary"]["off"]["uncached_plus_output"] = 42
        self.assert_rejected()

    def test_wrong_wall_and_grading_duration(self):
        for key in ("wall", "with_grading"):
            with self.subTest(key=key):
                original = self.data["summary"][key]
                self.data["summary"][key] = 21
                self.assert_rejected()
                self.data["summary"][key] = original

    def test_mismatched_prompts(self):
        self.data["rows"][0]["on"]["prompt_hash"] = "another"
        self.assert_rejected()

    def test_provider_mismatch(self):
        self.data["agent"] = "agy"
        self.assert_rejected()

    def test_reported_gain_conflicts_with_pair_losses(self):
        self.data["summary"]["continuous"]["delta"] = 50
        self.assert_rejected()

    def test_wrong_token_total(self):
        self.data["summary"]["off"]["total"] = 0
        self.assert_rejected()

    def test_boolean_summary_is_not_a_zero_score(self):
        self.data["summary"]["on"]["score"] = False
        self.assert_rejected()

    def test_export_failure_does_not_truncate_the_previous_csv(self):
        self.cfg["id"] = "invalid-\ud800"
        self.assert_rejected()

    def test_text_is_quoted_for_spreadsheets_but_negative_deltas_stay_numeric(self):
        self.cfg["id"] = " -imported"
        result = self.compare()
        self.assertEqual(result.returncode, 0, result.stderr)
        with self.csv.open(encoding="utf-8-sig", newline="") as stream:
            row, = csv.DictReader(stream)
        self.assertEqual(row["run"], "' -imported")
        self.assertEqual(float(row["delta"]), -50)

    def test_changed_model_in_config(self):
        self.cfg["model"] = "another"
        self.assert_rejected()

    def test_wrong_work_duration(self):
        self.data["summary"]["on"]["seconds"] = 10
        self.assert_rejected()

    def test_importing_comparison_code_never_writes_a_file(self):
        command = f"import sys; sys.path.insert(0,{str(run30.BASE)!r}); import compare"
        result = subprocess.run([sys.executable, "-B", "-c", command], cwd=self.base,
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.csv.read_bytes(), b"previous comparison")

    def test_nonfinite_per_task_score(self):
        self.data["rows"][-1]["on"]["continuous"] = float("nan")
        self.assert_rejected()
