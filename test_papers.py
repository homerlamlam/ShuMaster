"""Offline checks for topic selection and paired video inputs."""

import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from run30 import a, papers, pilot30


class TopicTests(unittest.TestCase):
    def test_third_party_trials(self):
        papers.validate()
        short, standard = (papers.read(key)["chosen"] for key in papers.TRIALS)
        self.assertEqual((len(short), len(standard)), (7, 18))
        self.assertLess(set(short), set(standard))
        self.assertTrue(set(standard) <= set(papers.read("pro")["chosen"]))
        self.assertNotIn("financial-modeling-qa", standard)
        self.assert_invalid_selection("trial7", "field-story")
        self.assert_invalid_selection("trial18", "financial-modeling-qa")

    def test_local_trial_membership(self):
        import local_trials
        papers.validate()
        union = set()
        for key, count in papers.LOCAL.items():
            paper = papers.read(key)
            self.assertEqual(len(set(paper["chosen"])), count)
            self.assertEqual(len(paper["origins"]), count)
            union.update(paper["chosen"])
            self.assert_invalid_selection(key, "field-story")
        self.assertEqual(len(union), 37)
        self.assertEqual(union - set(papers.read("trial18")["chosen"]), set(local_trials.TASKS))
        for task in local_trials.TASKS:
            self.assertTrue((papers.BASE / "cards" / (task + ".md")).is_file())
            self.assertTrue((papers.BASE / "source" / task / "verifier/test_outputs.py").is_file())

    def test_local_comparison_uses_raw_fraction(self):
        import report30
        row = {arm: dict(cases={"delivery": "failure"}, passed=0,
                         local_fraction=ratio) for arm, ratio in [("off", 0.25), ("on", 0.75)]}
        report30.normalize(row)
        self.assertEqual([row[a]["continuous"] for a in ("off", "on")], [25, 75])

    def test_bank(self):
        papers.validate()
        self.assertEqual(len(papers.TOPICS), 9)
        self.assertEqual(papers.COUNTS["all"], 64)
        self.assertEqual(
            papers.read("all")["chosen"][:30], papers.read("pro")["chosen"]
        )
        for task in papers.read("all")["chosen"]:
            src = papers.BASE / "source" / task
            self.assertTrue((src / "environment").is_dir())
            self.assertTrue((src / "verifier/test_outputs.py").is_file())
            self.assertTrue((papers.BASE / "cards" / (task + ".md")).is_file())
        with self.assertRaises(ValueError):
            papers.path("../frozen")

    def assert_invalid_selection(self, form, first):
        read = papers.read
        changed = read(form)
        changed["chosen"][0] = first
        with patch.object(papers, "read", lambda key: changed if key == form else read(key)):
            with self.assertRaises(ValueError):
                papers.validate()

    def test_screen_cannot_include_a_pro_only_task(self):
        # First in pro, so this replacement preserves order and size.
        self.assertNotIn("shock-analysis-demand", papers.read("quick")["chosen"])
        self.assert_invalid_selection("screen", "shock-analysis-demand")

    def test_core_and_experimental_partition(self):
        core = set(papers.CORE_PROFILES)
        exp = set(papers.EXPERIMENTAL)
        self.assertEqual(core | exp, set(papers.PROFILES))
        self.assertTrue(core.isdisjoint(exp))
        for key in (*papers.PUBLIC_DOMAINS, "domains-all"):
            self.assertIn(key, core)
        self.assertEqual(papers.COUNTS["domains-all"], sum(papers.COUNTS[k] for k in papers.PUBLIC_DOMAINS))
        self.assertFalse(papers.needs_media("sec"))
        self.assertFalse(papers.needs_media("mat"))
        self.assertTrue(papers.needs_media("med"))
        self.assertTrue(papers.needs_media("domains-all"))
        from run30 import parse_args
        self.assertEqual(parse_args(["run", "--form", "bank-sci"]).form, "bank-sci")
        self.assertEqual(parse_args(["run", "--form", "domains-all"]).form, "domains-all")

    def test_fresh_topic_selection_cannot_overlap_another_topic(self):
        # A new, still ordered selection on disk must not use cached membership.
        self.assert_invalid_selection("code", "exceltable-in-ppt")

    def test_combined_previews(self):
        from dashboard import combined_previews

        previews = combined_previews()
        self.assertEqual(set(previews), {*papers.STANDARD, "all"})
        for key, rows in previews.items():
            self.assertEqual(len(rows), papers.COUNTS[key])
            for task, row in zip(papers.read(key)["chosen"], rows, strict=True):
                self.assertTrue(row["topic"])
                self.assertEqual(row, previews["all"][papers.read("all")["chosen"].index(task)])

    def test_video_tiers(self):
        last = []
        for tier, n in zip(papers.VIDEO, [3, 10, 20, 35], strict=True):
            spec = papers.read(tier)
            self.assertEqual(n, len(spec["chosen"]))
            self.assertEqual(n, len(set(spec["labels"])))
            self.assertEqual(last, [t for t in spec["chosen"] if t in last])
            last = spec["chosen"]
        from run30 import parse_args

        self.assertEqual(parse_args(["run", "--form", "video"]).form, "video-screen")

    def test_video_fingerprints(self):
        template = (papers.BASE / "method/video_checks.py").read_text("utf8")
        for task in papers.read("video-all")["chosen"][3:]:
            if task in papers.FIELD_TASKS:
                continue
            with self.subTest(task=task):
                folder = papers.BASE / "source" / task
                files = sorted((folder / "environment").iterdir())
                digest = hashlib.sha256()
                for path in [papers.BASE / "cards" / (task + ".md"), *files]:
                    digest.update(
                        path.name.encode() + hashlib.sha256(path.read_bytes()).digest()
                    )
                checks = folder / "verifier"
                body = (checks / "test_outputs.py").read_text("utf8")
                self.assertIn(digest.hexdigest(), body)
                self.assertIn(template, body)
                data = (checks / "reference.json").read_bytes()
                self.assertIn(hashlib.sha256(data).hexdigest(), body)
                spec = json.loads(data)
                self.assertEqual(len(spec["bands"]), 8 * spec["seconds"])

    def test_mix_reference(self):
        # Independent expected gain envelopes, with one distinct band per source.
        for key in ("duck", "promo"):
            ref = papers.BASE / "source" / ("video-" + key) / "verifier/reference.json"
            for i, bands in enumerate(json.loads(ref.read_bytes())["bands"]):
                t = (i + 0.5) / 8
                if key == "duck":
                    gains = (0.15, 0.7) if 1 <= t < 2.5 or 4 <= t < 5.5 else (0.65, 0)
                else:
                    gains = (0.6 if 2 <= t < 4 else 0, 0.4 * min(1, 6 - t))
                for offset, gain in zip((3, 19), gains):
                    for channel in (0, 1):
                        band = offset + 2 * int(t) + channel
                        self.assertAlmostEqual(
                            bands[band][channel], 0.24 * gain, delta=0.008
                        )

    def test_video_inputs(self):
        tasks = papers.read("video-all")["chosen"]
        self.assertEqual(
            tasks[:3], ["video-silence-remover", "video-sequence", "video-reframe"]
        )
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            for arm in ("on", "off"):
                (root / arm).mkdir()
                a.save(
                    root / "evidence" / f"probe{arm}.json", {"count": int(arm == "on")}
                )
            for task in tasks[1:]:
                src = root / "source" / task / "environment"
                shutil.copytree(papers.BASE / "source" / task / "environment", src)
            pilot30.setup(root, keys=tasks[1:], native="agy")
            for task in tasks[1:]:
                records = [
                    a.read(root / "preflight" / arm / f"{task}.json")
                    for arm in ("on", "off")
                ]
                prompts = [r["prompt"] for r in records]
                self.assertEqual(records[0]["inputs"], records[1]["inputs"])
                self.assertTrue(records[0]["inputs"])
                self.assertEqual(prompts[0], prompts[1])
                self.assertIn("edit.mp4", prompts[0])
                if task not in papers.FIELD_TASKS:
                    self.assertIn("raw.mp4", prompts[0])
                    self.assertEqual(records[0]["inputs"]["raw.mp4"], hashlib.sha256(
                        (root / "on" / task / "raw.mp4").read_bytes()).hexdigest())
                self.assertNotIn("本题指定使用", prompts[0])
