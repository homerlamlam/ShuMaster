"""Offline checks for topic selection and paired video inputs."""
import tempfile
import unittest
from pathlib import Path

from run30 import a, papers, pilot30


class TopicTests(unittest.TestCase):
    def test_bank(self):
        papers.validate()
        self.assertEqual(len(papers.TOPICS), 9)
        self.assertEqual(papers.COUNTS["all"], 32)
        self.assertEqual(papers.read("all")["chosen"][:30], papers.read("pro")["chosen"])
        for task in papers.read("all")["chosen"]:
            src = papers.BASE / "source" / task
            self.assertTrue((src / "environment").is_dir())
            self.assertTrue((src / "verifier/test_outputs.py").is_file())
            self.assertTrue((papers.BASE / "cards" / (task + ".md")).is_file())
        with self.assertRaises(ValueError):
            papers.path("../frozen")

    def test_video_inputs(self):
        tasks = papers.read("video")["chosen"]
        self.assertEqual(tasks, ["video-silence-remover", "video-sequence", "video-reframe"])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for arm in ("on", "off"):
                (root / arm).mkdir()
                a.save(root / "evidence" / f"probe{arm}.json", {"count": int(arm == "on")})
            for task in tasks[1:]:
                src = root / "source" / task / "environment"
                src.mkdir(parents=True)
                (src / "raw.mp4").write_bytes(b"paired input")
            pilot30.setup(root, keys=tasks[1:], native="agy")
            for task in tasks[1:]:
                prompts = [a.read(root / "preflight" / arm / f"{task}.json")["prompt"]
                           for arm in ("on", "off")]
                self.assertEqual(prompts[0], prompts[1])
                self.assertIn("edit.mp4", prompts[0])
                self.assertIn("raw.mp4", prompts[0])
