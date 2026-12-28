"""Offline integration checks. No model, user submission or private asset required."""
import contextlib
import csv
import io
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import run30 as app

bank = app.domain_bridge


class DomainTests(unittest.TestCase):
    def test_partial_delivery_keeps_a_distinct_fraction_and_cached_record(self):
        from report_values import verified_cases
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            task = next(iter(bank.TASKS))
            src = root / "source" / task
            src.mkdir(parents=True)
            (src / "verifier.json").write_bytes(bank.binding(task))
            (root / "on" / task).mkdir(parents=True)
            checks = root / "verify/on/checks" / task
            with patch.object(
                bank, "invoke", return_value=dict(score=37.5, detail="partial")
            ):
                app.grade30.grade(root, "on", task)
            grade = app.a.read(checks / "score.json")
            self.assertEqual(
                (grade["fraction"], grade["score"], grade["passed"]), (0.375, 0.375, 0)
            )
            self.assertEqual(
                verified_cases(checks, grade)[1], {task + "::delivery": "failure"}
            )
            with patch.object(
                bank, "invoke", side_effect=AssertionError("must reuse grade")
            ):
                app.grade30.grade(root, "on", task)
            self.assertEqual(app.a.read(checks / "score.json"), grade)

    def test_inventory(self):
        app.papers.validate()
        with (app.BASE / "research/integrated.csv").open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        tasks = set(bank.TASKS) | bank.REGISTRY["legacy"].keys()
        self.assertEqual(len(rows), len(tasks))
        self.assertEqual(len({x["题号"] for x in rows}), len(rows))
        self.assertEqual(tasks, {x["运行编号"] for x in rows})
        self.assertEqual(tasks, set().union(*bank.FORMS.values()))
        for code in bank.DOMAINS:
            key = "bank-" + code.lower()
            brief = Counter(app.papers.read(key)["topics"])
            full = (
                Counter(app.papers.read(key + "-all")["topics"])
                if key + "-all" in bank.FORMS
                else brief
            )
            self.assertEqual(brief, {t:min(n, 3) for t,n in full.items()})

    def test_boundaries(self):
        for bad in [True, -1, 101, float("nan"), "42", None]:
            with self.assertRaises(ValueError):
                bank.validate_grade(dict(score=bad, detail=""))
        with self.assertRaises(ValueError):
            bank.folder("fin-../task")
        self.assertEqual(bank.validate_grade(dict(score=12.5, detail="")), 0.125)

    def test_report(self):
        profile = "bank-sec"
        spec = app.papers.read(profile)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            save = app.a.save
            save(
                root / "config.json", dict(profile=profile, workers=1, provider="codex")
            )
            save(root / "frozen.json", spec)
            for arm, fraction in [("on", 0.75), ("off", 0.25)]:
                names = ["fixture"] if arm == "on" else []
                meta = dict(names=names, count=len(names))
                save(root / "evidence" / ("probe"+arm+".json"), meta)
                for k in spec["chosen"]:
                    save(
                        root / "evidence" / arm / (k + ".json"),
                        dict(
                            **meta,
                            confirmed=[],
                            native_inventory_verified=True,
                            read_paths=[],
                            injected=[],
                        ),
                    )
                    save(
                        root / "runs" / arm / (k + ".json"),
                        dict(
                            model="fixture",
                            effort="test",
                            prompt_hash="fixture",
                            seconds=1,
                            start=1,
                            end=2,
                            total=1,
                            commands=0,
                            skill_count=len(names),
                            exit_code=0,
                            usage=[
                                dict(
                                    input_tokens=1,
                                    output_tokens=0,
                                    cached_input_tokens=0,
                                )
                            ],
                        ),
                    )
                    target = root / "verify" / arm / "checks" / k
                    save(
                        target / "score.json",
                        dict(
                            score=fraction,
                            fraction=fraction,
                            tests=1,
                            passed=0,
                            end=3,
                            verifier=bank.fingerprint(k),
                        ),
                    )
                    (target / "tests.xml").write_text(
                        "<testsuite><testcase name='delivery'>"
                        "<failure/></testcase></testsuite>"
                    )
            with contextlib.redirect_stdout(io.StringIO()):
                app.report30.build(root)
            report = root / "report"
            self.assertIn("专项成绩", (report/"index.html").read_text("utf8"))
            with (report/"topics.csv").open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), len(set(spec["topics"])))
            for row in rows:
                self.assertEqual(float(row["关闭均分"]), 25)
                self.assertEqual(float(row["开启均分"]), 75)
