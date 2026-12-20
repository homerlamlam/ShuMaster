"""Offline counterexamples for the SpreadsheetBench selection audit."""

import subprocess
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from method import audit_sheet_candidates as audit

try:
    from openpyxl import Workbook
except ImportError:
    Workbook = None


def sheet(value, second=None, color=False):
    book = Workbook()
    book.active["A1"] = value
    if color:
        from openpyxl.styles import PatternFill

        book.active["A1"].fill = PatternFill("solid", fgColor="FF0000")
    if second is not None:
        book.create_sheet("Two words")["C3"] = second
    out = BytesIO()
    book.save(out)
    return out.getvalue()


class Catalog(unittest.TestCase):
    def test_reject_unpinned_package_before_opening_tar(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td, "spreadsheetbench_verified_400.tar.gz")
            f.write_bytes(b"not an archive")
            with self.assertRaisesRegex(ValueError, "SHA256"):
                list(audit.cases(f))

    def test_missing_dependency_stops_before_inspecting_workbooks(self):
        # -I -S disables user and site packages even when run from the test venv.
        run = subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                "-B",
                audit.__file__,
                "missing-package.tar.gz",
                "--output",
                "unused.json",
            ],
            capture_output=True,
            check=False,
        )
        self.assertNotEqual(run.returncode, 0)
        self.assertIn(b"openpyxl", run.stderr)
        self.assertNotIn(b"Traceback", run.stderr)

    def test_pair_nonstandard_names(self):
        parse = audit.pair_key
        self.assertEqual(parse("initial.xlsx"), ("1", "input"))
        self.assertEqual(parse("1_45_init.xlsx"), ("1", "input"))
        self.assertEqual(parse("2_45_input .xlsx"), ("2", "input"))
        self.assertEqual(parse("1_12-3_golden.xlsx"), ("1", "answer"))
        with self.assertRaises(ValueError):
            parse("unrelated.xlsx")


@unittest.skipIf(Workbook is None, "requires openpyxl from env.txt")
class Counterexamples(unittest.TestCase):
    def probe(self, a, b, ranges="A1"):
        return audit.probe(a, b, ranges)

    def test_style_only_and_rounded_values_can_pass_unchanged(self):
        r = self.probe(sheet("1.234"), sheet(1.231, color=True))
        self.assertTrue(r["unchanged"])
        self.assertFalse(r["blank"])
        self.assertFalse(r["wrong_cell"])

    def test_multi_range_uses_every_sheet(self):
        r = self.probe(sheet(9, 1), sheet(9, 2), "A1,'Two words'!C3")
        self.assertFalse(r["unchanged"])
        self.assertEqual((r["targets"], r["changed"]), (2, 1))
        self.assertTrue(r["reference"])
        self.assertFalse(r["wrong_cell"])

    def test_nonexistent_sheet_is_not_a_passing_input(self):
        r = self.probe(sheet(2), sheet(2, 9), "'Two words'!C3")
        self.assertFalse(r["unchanged"])
        self.assertEqual(r["missing_sheets"], 1)

    def test_empty_formula_cache_is_not_evidence_of_correctness(self):
        r = self.probe(sheet(None), sheet("=1+1"))
        self.assertTrue(r["blank"])
        self.assertTrue(r["unchanged"])
        self.assertEqual((r["formulas"], r["uncached"]), (1, 1))

    def test_bad_or_empty_ranges_never_score(self):
        for bad in (
            "Z1:A1",
            "A:G",
            "A1:30",
            "",
            "A1,B0",
            "A1:XFD1048576",
            "B1,'No sheet'!A1",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.probe(sheet(1), sheet(2), bad)

    def test_blanking_result_test_catches_an_empty_expected_region(self):
        r = self.probe(sheet(10), sheet(None))
        self.assertTrue(r["blank"])
        self.assertFalse(r["unchanged"])
        self.assertFalse(r["wrong_cell"])

    def test_only_complete_named_examples_are_reported_as_copyable(self):
        from openpyxl import load_workbook

        gold = sheet(25, 16)
        book = load_workbook(BytesIO(gold))
        book["Sheet"]["A2"] = 17
        target = BytesIO()
        book.save(target)
        book["Sheet"]["A1"] = None
        book["Sheet"]["A2"] = None
        demo = book.create_sheet("result sheet1")
        demo["A1"] = 25
        demo["A2"] = 17
        for name, value, matches in (
            ("result sheet1", 17, 1),
            ("Input", 17, 0),
            ("Output", 18, 0),
        ):
            with self.subTest(name=name):
                demo.title = name
                demo["A2"] = value
                original = BytesIO()
                book.save(original)
                result = self.probe(original.getvalue(), target.getvalue(), "A1:A2")
                self.assertEqual(result.get("example_sheets"), matches)

    def test_invalid_workbook_is_a_check_error_not_a_zero(self):
        row = audit.inspect_case(
            ("1", "1", {"answer_position": "A1"}, b"bad", sheet(3))
        )
        self.assertTrue(row["error"])
        self.assertNotIn("unchanged", row)
