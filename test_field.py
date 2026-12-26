"""Protocol and report tests for the integrated video field tasks."""

import contextlib
import io
import json
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from run30 import a, papers, pilot30, report30
import field_bundle


class FieldTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.form = papers.read("video-quick")
        self.keys = self.form["chosen"]
        self.target = "video-polish-qa"

    def test_frozen_assets(self):
        papers.validate()
        self.assertEqual(5, len(papers.FIELD_TASKS))
        self.assertTrue(set(self.keys) <= set(papers.read("all")["chosen"]))
        for k in papers.FIELD_TASKS:
            src = papers.BASE / "source" / k / "verifier"
            field_bundle.verifier(k, src)
        key = "field-rough"
        shutil.copytree(papers.BASE / "source" / key, self.root / key)
        (self.root / key / "environment/approved.txt").write_text("edited")
        with self.assertRaises(ValueError):
            field_bundle.verifier(key, self.root / key / "verifier")

    @unittest.skipUnless(shutil.which("ffmpeg"), "Needs FFmpeg to decode the frozen fixture")
    def test_privacy_label_and_digit_leaks(self):
        import numpy as np

        src = papers.BASE / "source/field-privacy/verifier"
        g = {"__file__": str(src / "test_outputs.py")}
        exec(field_bundle.verifier("field-privacy", src), g)
        boxes = g["REF"]["boxes"]
        active = [i for i, rects in enumerate(boxes) if len(rects) == 2]
        self.assertEqual(active, list(range(62, 139)))
        # Exercise the real scoring loop on first, middle and last code frames.
        ids = [active[0], active[len(active) // 2], active[-1]]
        raw = g["decode"](g["SRC"] / "demo.mp4", "-vf",
                          "select=" + "+".join(f"eq(n\\,{i})" for i in ids)
                          + ",format=gray", "-fps_mode", "passthrough", "-f", "rawvideo")
        frames = np.frombuffer(raw, np.uint8).reshape(3, 360, 640)
        g["REF"]["boxes"] = [boxes[i] for i in ids]
        g.update(audio=lambda path: None, preserved_audio=lambda *args: 1)
        masked = frames.copy()
        for frame, i in zip(masked, ids):
            x, y, w, h = boxes[i][0]
            frame[y:y+h, x:x+w] = 44
        # Independent of the rubric. Preserve the label, cover only the six digits.
        masked[:, 225:258, 137:242] = 44

        def grade(output):
            g["decode"] = lambda path, *args: raw if path != g["OUT"] else output.tobytes()
            return g["privacy"](None)

        # Tight masks and non-rectangular replacements must not inherit
        # the surrounding background contrast as residual text.
        from scipy.ndimage import gaussian_filter
        for x, y, w, h in boxes[ids[0]]:
            a = frames[0, y:y+h, x:x+w].astype(float)
            n = 11 if w == 156 else 6
            def protection(b):
                return g["digit_protection"](a, b, n)
            iy, ix = np.where(a < 130)
            for fill in (0, 51, 66, 245):
                tight = a.copy()
                tight[iy.min():iy.max()+1, ix.min():ix.max()+1] = fill
                self.assertEqual(protection(tight), 1)
            tiles = np.indices(a.shape)
            mosaic = ((tiles[0] // 12 + tiles[1] // 12) % 2) * 120 + 80
            self.assertGreater(protection(mosaic), .95)
            self.assertGreater(protection(gaussian_filter(a, 7)), .9)
            self.assertLess(protection(gaussian_filter(a, .6)), .1)
            self.assertLess(protection(a * .15 + 80), .3)
            self.assertEqual(protection(255 - a), 0)
            for axis in (0, 1):
                self.assertLess(protection(np.roll(a, 3, axis=axis)), .1)
        self.assertEqual(grade(masked[:-1])[1], 0)
        self.assertEqual(grade(np.zeros_like(masked))[1], 0)
        good, score = grade(masked)
        self.assertGreater(good["核销码遮挡"], 0.99)
        self.assertGreater(score, 0.98)
        wide = masked.copy()
        wide[:, 225:258, 56:137] = 44
        metrics, wide_score = grade(wide)
        self.assertGreater(metrics["核销码遮挡"], 0.99)
        self.assertLess(wide_score, score)
        for start, end in ((142, 152), (208, 218), (137, 242)):
            with self.subTest(leak=(start, end)):
                leak = masked.copy()
                leak[1, 225:258, start:end] = frames[1, 225:258, start:end]
                partial, lower = grade(leak)
                self.assertLess(partial["最弱帧"], 0.9)
                self.assertLess(lower, score)
        label_only = wide.copy()
        label_only[:, 225:258, 137:242] = frames[:, 225:258, 137:242]
        self.assertEqual(grade(label_only)[0]["核销码遮挡"], 0)
        self.assertEqual(grade(frames)[1], 0)

    def test_flexible_edits_and_key_failures(self):
        import numpy as np

        src = papers.BASE / "source/field-captions/verifier"
        g = {"__file__": str(src / "test_outputs.py")}
        exec(field_bundle.verifier("field-captions", src), g)
        g["REF"]["lines"] = [(0, 4, "甲乙丙丁戊己庚辛")]
        whole = "1\n00:00:00,000 --> 00:00:04,000\n甲乙丙丁戊己庚辛"
        split = ("1\n00:00:00,000 --> 00:00:02,000\n甲乙丙丁\n\n"
                 "2\n00:00:02,000 --> 00:00:04,000\n戊己庚辛")
        self.assertEqual(g["subtitles"](whole), g["subtitles"](split))
        self.assertLess(g["subtitles"](whole.replace("00:00:", "00:01:"))[1], .1)
        clip = np.random.default_rng(42).normal(size=8000)
        self.assertGreater(g["preserved_audio"](clip, clip * .95), .99)
        self.assertLess(g["preserved_audio"](clip, clip * .01), .02)
        fade = g["fade_quality"]
        self.assertGreater(fade([.6, .5, .35, .17, .01]), .95)
        self.assertGreater(fade([.2, .1, .05, .02, 0]), .95)
        self.assertEqual(fade([.3, .3, .3, 0, 0]), 0)
        self.assertEqual(fade([0] * 5), 0)

    def test_default_prompts_are_unmodified(self):
        for arm in report30.ARMS:
            (self.root / arm).mkdir()
            a.save(self.root / "evidence" / f"probe{arm}.json", {"count": int(arm == "on")})
        for k in papers.FIELD_TASKS:
            shutil.copytree(papers.BASE / "source" / k, self.root / "source" / k)
        pilot30.setup(self.root, papers.FIELD_TASKS)
        for k in papers.FIELD_TASKS:
            for arm in report30.ARMS:
                prompt = a.read(self.root / "preflight" / arm / (k + ".json"))["prompt"]
                self.assertNotIn("本题指定使用", prompt)

    def test_assignment_is_identical_in_both_arms(self):
        for arm in report30.ARMS:
            (self.root / arm).mkdir()
            a.save(
                self.root / "evidence" / f"probe{arm}.json", {"count": int(arm == "on")}
            )
        for k in self.keys:
            shutil.copytree(papers.BASE / "source" / k, self.root / "source" / k)
        pilot30.setup(self.root, self.keys, skill=self.target)
        for k in self.keys:
            left, right = [
                a.read(self.root / "preflight" / arm / (k + ".json"))
                for arm in report30.ARMS
            ]
            self.assertEqual(left["prompt"], right["prompt"])
            self.assertEqual(left["prompt_hash"], right["prompt_hash"])
            self.assertIn("本题指定使用 " + self.target, left["prompt"])
            self.assertIn("禁止搜索", left["prompt"])
            self.assertNotIn("rubric.json", left["prompt"])
            self.assertFalse((self.root / "on" / k / "verifier").exists())

    def prepare_report(self, step=1):
        root = self.root
        a.save(root / "frozen.json", self.form)
        a.save(
            root / "config.json",
            dict(profile=self.form["profile"], skill=self.target, provider="codex", workers=5),
        )
        for arm in report30.ARMS:
            on = arm == "on"
            names = ["video-polish-qa", "remotion-captions"] if on else []
            ev = dict(
                count=len(names),
                names=names,
                path_hashes_verified=True,
                read_paths=[],
                injected=[],
            )
            a.save(root / "evidence" / f"probe{arm}.json", ev)
            for i, k in enumerate(self.keys):
                f = k + ".json"
                reads = [self.target] if on and i == 0 else []
                a.save(root / "evidence" / arm / f, dict(ev, confirmed=reads))
                a.save(
                    root / "runs" / arm / f,
                    dict(
                        exit_code=0,
                        usage=[
                            dict(
                                input_tokens=10, cached_input_tokens=2, output_tokens=3
                            )
                        ],
                        model="demo",
                        effort="low",
                        prompt_hash="hash",
                        start=1,
                        end=2,
                        total=13,
                        seconds=1,
                        commands=1,
                        skill_count=len(names),
                    ),
                )
                dest = root / "verify" / arm / "checks" / k
                pts = 71.125 + i * step if on else 67.75
                field = dict(points=pts, metrics={"示例": pts})
                a.save(
                    dest / "score.json",
                    dict(
                        field=field,
                        score=pts / 100,
                        passed=1,
                        tests=1,
                        verifier="v",
                        end=3,
                    ),
                )
                case = ET.Element("testcase", name="test_delivery")
                ET.SubElement(case, "property", name="field", value=json.dumps(field))
                ET.ElementTree(case).write(dest / "tests.xml")

    def test_continuous_results_survive_export(self):
        self.prepare_report()
        with contextlib.redirect_stdout(io.StringIO()):
            report30.build(self.root)
        report = self.root / "report"
        data = a.read(report / "results.json")
        self.assertAlmostEqual(data["summary"]["continuous"]["delta"], 5.1875)
        self.assertEqual(data["rows"][5]["on"]["continuous"], 76.125)
        text = (report / "index.html").read_text("utf8")
        for token in (
            "有读取或激活记录",
            "未检测到指定项读取",
            "76.12",
            "示例",
        ):
            self.assertIn(token, text)
        self.assertNotIn("逐题测试通过数", text)
        self.assertIn("on_metrics", (report / "pairs.csv").read_text("utf-8-sig"))

    def test_full_bank_report_keeps_network_exclusion_scores(self):
        self.form = papers.read("all")
        self.keys = self.form["chosen"]
        self.prepare_report(step=0)
        with contextlib.redirect_stdout(io.StringIO()):
            report30.build(self.root)
        report = self.root / "report"
        scores = a.read(report / "results.json")["summary"]["continuous_offline"]
        # 57 ordinary full marks and five measured results remain.
        self.assertAlmostEqual(scores["off"], (5700 + 5 * 67.75) / 62)
        self.assertAlmostEqual(scores["on"], (5700 + 5 * 71.125) / 62)
        text = (report / "index.html").read_text("utf8")
        self.assertRegex(text, r"供需[^<]+97\.40[^<]+97\.67")

    def test_changed_scores_or_control_reads_abort(self):
        self.prepare_report()
        k = "field-rough"
        file = self.root / "verify/on/checks" / k / "score.json"
        data = a.read(file)
        data["field"]["points"] = 99
        a.save(file, data)
        with self.assertRaises(ValueError):
            report30.collect(self.root, "on", k)
        file = self.root / "evidence/off" / (k + ".json")
        a.save(file, dict(a.read(file), confirmed=[self.target]))
        with self.assertRaises(ValueError):
            report30.collect(self.root, "off", k)
