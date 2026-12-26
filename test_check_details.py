"""Check explanations against paired, synthetic verifier records."""

import io
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import run30
from run30 import a, papers, report30
from check_details import check_changes
import results_page
import web_report


def table(left, right, **extra):
    row = {"task": "example"}
    for arm, cases in (("off", left), ("on", right)):
        row[arm] = dict(cases=cases, passed=list(cases.values()).count("pass"),
                        model="demo", effort="default", prompt_hash="pair", verifier="fixture",
                        reads="", injected="", **extra)
    report30.normalize(row)
    return results_page.tasks_table([row], {}, {}, False)


class CheckDetailsTests(unittest.TestCase):
    def test_score_table_uses_the_same_paired_delta_as_the_headline(self):
        off = [60.15] + [100.0] * 9
        summary = dict(off=dict(continuous=96.015), on=dict(continuous=100.0),
                       continuous=report30.paired([100.0 - score for score in off]))
        html = results_page.score_table(summary, [("连续分", "continuous", ".2f")])
        self.assertIn("<td>+3.99</td>", html)

    def test_equal_scores_do_not_hide_offsetting_checks(self):
        html = table({"test_a": "pass", "test_b": "failure"},
                     {"test_b": "pass", "test_a": "failure"})
        self.assertIn("2 项变化", html)
        self.assertIn("test_a", html)
        self.assertIn("test_b", html)
        self.assertIn("0.00 分", html)

    def test_skip_denominator_and_error_are_distinct(self):
        html = table(
            {"one": "pass", "both": "skipped", "setup": "error"},
            {"one": "skipped", "both": "skipped", "setup": "failure"},
        )
        self.assertIn("通过 1 / 2", html)
        self.assertIn("通过 0 / 2", html)
        self.assertIn("共同跳过", html)
        self.assertIn("单边跳过", html)
        self.assertIn("报错", html)
        self.assertIn("判分环境", html)

    def test_no_pass_rate_explanation_for_quality_and_fraction_scores(self):
        for extra in ({"metrics": {"画面": 77}, "continuous": 77}, {"local_fraction": 0.42}):
            html = table({"delivery": "pass"}, {"delivery": "failure"}, **extra)
            self.assertNotIn("check-detail", html)
            self.assertNotIn("通过 1 / 1", html)

    def test_duplicate_and_untrusted_check_names(self):
        cases = {"a::test_id": "pass", "b::test_id": "pass",
                 'x::test_input[D:/private/</script><img src=x>]': "pass"}
        html = table(cases, cases)
        self.assertIn("a::test_id", html)
        self.assertIn("b::test_id", html)
        self.assertNotIn("private", html)
        self.assertNotIn("<img", html)

    def test_no_invented_checks_for_legacy_or_conflicting_evidence(self):
        part = dict(passed=1, tests=1, continuous=100.0, reads="")
        row = {"task": "old", "off": part, "on": part.copy()}
        self.assertNotIn("check-detail", results_page.tasks_table([row], {}, {}, False))
        row["off"]["cases"] = {"test_a": "pass"}
        for values in ({"test_b": "pass"}, {"test_a": "failure"}, {"test_a": "unknown"}):
            row["on"]["cases"] = values
            html = results_page.tasks_table([row], {}, {}, False)
            self.assertIn("无法逐项核对", html)
            self.assertNotIn("项变化", html)

    def test_chat_prioritizes_largest_swings_but_keeps_the_full_denominator(self):
        tasks = []
        for i in range(4):
            row = {"task": f"case-{i}"}
            for arm, passed in (("off", 0), ("on", i + 1)):
                row[arm] = dict(cases={f"check{j}": "pass" if j < passed else "failure" for j in range(4)},
                                passed=passed, model="demo", effort="low", prompt_hash="same", verifier="v")
            report30.normalize(row)
            tasks.append(row)
        summary = dict(off={"continuous": 0}, on={"continuous": 62.5}, continuous={"delta": 62.5})
        selected = [r["task"] for r in tasks]
        changes = check_changes(dict(rows=tasks, selection={"chosen": selected}, summary=summary))
        self.assertEqual([r["delta"] for r in changes], [100, 75, 50])
        self.assertEqual(changes[0]["mean_contribution"], 25)
        self.assertEqual(changes[0]["changed"], 4)
        self.assertEqual(len(changes[0]["checks"]), 3)


class CodePaperTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "sample"
        self.report = self.root / "report"
        self.paper = papers.read("code")
        self.root.mkdir()
        (self.root / "frozen.json").write_bytes(papers.path("code").read_bytes())
        self.config = dict(provider="claude", workers=2, profile="code", skill="demo")
        a.save(self.root / "config.json", self.config)
        for arm in ("off", "on"):
            active = arm == "on"
            names = ["demo"] if active else []
            ev = dict(names=names, count=len(names), read_paths=[], injected=[],
                      method="init.skills", native_inventory_verified=True)
            a.save(self.root / "evidence" / f"probe{arm}.json", ev)
            for i, task in enumerate(self.paper["chosen"]):
                f = task + ".json"
                a.save(self.root / "evidence" / arm / f, dict(ev, confirmed=names))
                a.save(self.root / "runs" / arm / f, dict(
                    exit_code=0, model="demo", effort="low", prompt_hash="same",
                    usage=[dict(input_tokens=80, output_tokens=20, cached_input_tokens=5)],
                    start=1, end=2, total=100, seconds=1, commands=1, skill_count=len(names),
                ))
                dest = self.root / "verify" / arm / "checks" / task
                suite = ET.Element("testsuite")
                if i:
                    checks = ["test_search_results_match", "test_parallel_solution_exists",
                              "test_idf_values_match", "test_index_speedup", "test_search_speedup"]
                    passed = 4 if active else 5
                else:
                    checks = [f"test_per_request_sample[{n}]" for n in range(10)]
                    passed = 5
                for n, name in enumerate(checks):
                    case = ET.SubElement(suite, "testcase", classname="test_outputs.Test", name=name)
                    if (not i and n >= 5) or (i and active and name == "test_index_speedup"):
                        msg = "AssertionError: Insufficient speedup: 1.37x (required: 1.5x)\nprivate-path"
                        ET.SubElement(case, "failure", message=msg).text = "private-trace"
                a.save(dest / "score.json", dict(passed=passed, tests=len(checks),
                       verifier="fixture", end=3, score=int(passed == len(checks))))
                ET.ElementTree(suite).write(dest / "tests.xml")
        with redirect_stdout(io.StringIO()):
            report30.build(self.root)

    def test_failure_is_explained_without_publishing_log_or_changing_scores(self):
        data = a.read(self.report / "results.json")
        self.assertEqual(data["summary"]["continuous"]["delta"], -10)
        self.assertEqual(data["summary"]["on"]["total"], 200)
        self.assertNotIn("private-", json.dumps(data))
        html = (self.report / "index.html").read_text("utf8")
        self.assertNotIn("private-", html)
        for phrase in ("通过 5 / 5", "通过 4 / 5", "1 项变化", "建索引加速",
                       "检索结果一致", "开启组内", "1.37×", "1.5×", "均分 -10.00 分"):
            self.assertTrue(phrase in html, msg=phrase)
        self.assertEqual(html.count("1.37×"), 1)
        self.assertNotIn("关闭组内", html)
        csv = (self.report / "pairs.csv").read_text("utf-8-sig")
        self.assertNotIn("test_index_speedup", csv)
        self.assertNotIn("private-", csv)

    def test_local_and_portable_summaries_show_the_same_failure(self):
        cfg = dict(self.config, model="demo", form=run30.sha(self.root / "frozen.json"))
        output = io.StringIO()
        (self.report / "share.png").write_bytes(b"test placeholder")
        with (patch.object(run30.sp, "run"), patch.object(report30, "local_review"),
              redirect_stdout(output)):
            run30.export_report(self.root, cfg, python=sys.executable)
        exported = json.loads(output.getvalue().split("CHAT_RESULT=")[-1])
        changes = exported.get("check_changes")
        self.assertTrue(changes)
        self.assertEqual(changes, web_report.progress(self.root)["check_changes"])
        self.assertEqual(changes[0]["checks"][0]["speed"]["on"], {"shown": "1.37", "required": "1.5"})
        with zipfile.ZipFile(self.root / "sample-return.zip") as z:
            self.assertEqual(set(z.namelist()), {
                "index.html", "results.json", "share.png", "config.json", "selection.csv", "pairs.csv"
            })
            self.assertIn(b"test_index_speedup", z.read("index.html"))
            self.assertFalse(any(b"private-" in z.read(name) for name in z.namelist()))

    def test_skip_inconsistent_summary_or_unverifiable_paired_identity(self):
        data = a.read(self.report / "results.json")
        for value in (10, "unknown", float("nan"), 10**400):
            with self.subTest(delta=value):
                data["summary"]["continuous"]["delta"] = value
                self.assertFalse(check_changes(data))
        data["summary"]["continuous"]["delta"] = -10
        self.assertTrue(check_changes(data))
        data["rows"][1]["off"].pop("verifier")
        data["rows"][1]["on"].pop("verifier")
        self.assertFalse(check_changes(data))

    def test_untrusted_measurement_never_leaks_into_html_or_chat(self):
        data = a.read(self.report / "results.json")
        measurements = data["rows"][1]["on"]["speed_checks"]
        value = next(iter(measurements.values()))
        for invalid in (1.37, "1.37<script>", "nan", "1.37\n", "9.99"):
            with self.subTest(invalid=invalid):
                value["shown"] = invalid
                (change,) = check_changes(data)
                self.assertNotIn("speed", change["checks"][0])
                html = results_page.tasks_table(data["rows"], {}, {}, False)
                self.assertNotIn("开启组内", html)

    def test_invalid_speed_text_does_not_create_a_measurement(self):
        task = "parallel-tfidf-search"
        xml = self.root / "verify/on/checks" / task / "tests.xml"
        tree = ET.parse(xml)
        for text in ("RuntimeError: timeout", "Insufficient speedup: nanx (required: 1.5x)",
                     "Insufficient speedup: 1.37x (required: 1.5x) from /tmp/private",
                     "Insufficient speedup: 9.99x (required: 1.5x)"):
            with self.subTest(message=text):
                tree.find(".//failure").set("message", text)
                tree.write(xml)
                row = report30.collect(self.root, "on", task)
                self.assertNotIn("speed_checks", row)
                self.assertEqual(row["continuous"], 80)

    def test_speed_rounded_to_threshold_does_not_reverse_the_verdict(self):
        task = "parallel-tfidf-search"
        xml = self.root / "verify/on/checks" / task / "tests.xml"
        tree = ET.parse(xml)
        tree.find(".//failure").set("message", "Insufficient speedup: 1.50x (required: 1.5x)")
        tree.write(xml)
        with redirect_stdout(io.StringIO()):
            report30.build(self.root)
        data = a.read(self.report / "results.json")
        (change,) = check_changes(data)
        self.assertEqual(change["checks"][0]["on"], "failure")
        self.assertEqual(change["mean_contribution"], -10)
        html = (self.report / "index.html").read_text("utf8")
        self.assertTrue("两位小数" in html)

    def test_status_recovers_existing_checks_without_replaying_or_rewriting(self):
        results = self.report / "results.json"
        data = a.read(results)
        for row in data["rows"]:
            for arm in ("off", "on"):
                row[arm].pop("speed_checks", None)
        a.save(results, data)
        before = results.read_bytes()
        info = web_report.progress(self.root)
        self.assertTrue(info["complete"])
        self.assertEqual(results.read_bytes(), before)
        self.assertEqual(len(info.get("check_changes", [])), 1)
        task = info["check_changes"][0]
        self.assertEqual((task["task"], task["delta"], task["mean_contribution"]),
                         ("parallel-tfidf-search", -20, -10))
        self.assertEqual(task["changed"], 1)
        (check,) = task["checks"]
        self.assertEqual((check["name"], check["off"], check["on"]),
                         ("test_index_speedup", "pass", "failure"))
        self.assertNotIn("1.37", json.dumps(task))

    def test_completed_status_uses_one_snapshot_for_scores_and_explanation(self):
        history = web_report.run_history
        reads = []
        load = history.data

        def snapshot(file):
            if file.name == "results.json":
                reads.append(file)
                if len(reads) > 1:
                    return {}
            return load(file)

        with patch.object(history, "data", snapshot):
            info = web_report.progress(self.root)
        self.assertEqual(info["on"], 65)
        self.assertTrue(info["check_changes"])
        self.assertEqual(reads, [self.report / "results.json"])

    def test_status_rejects_inconsistent_counts_scores_or_pair_identity(self):
        results = self.report / "results.json"
        data = a.read(results)
        for key, value in (("tests", 6), ("passed", 5), ("continuous", 90),
                           ("prompt_hash", "different"), ("verifier", "other"),
                           ("cases", {"bad": []})):
            with self.subTest(key=key):
                row = data["rows"][1]["on"]
                old = row[key]
                row[key] = value
                a.save(results, data)
                self.assertFalse(web_report.progress(self.root).get("check_changes"))
                row[key] = old
