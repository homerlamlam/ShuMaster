"""Exercise the sales verifier with the benchmark environment's pinned dependencies."""

import importlib.util
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile


@unittest.skipUnless(
    importlib.util.find_spec("openpyxl") and importlib.util.find_spec("pytest"),
    "Run with the env.txt interpreter for workbook fixtures",
)
class QuarterTests(unittest.TestCase):
    def test_quarter_cache(self):
        from openpyxl import Workbook, load_workbook

        path = Path(__file__).parents[1] / "source/sales-pivot-analysis/verifier/test_outputs.py"
        spec = importlib.util.spec_from_file_location("sales_verifier", path)
        verifier = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(verifier)
        check = verifier.TestSourceDataContent().test_quarter_values_are_valid

        with tempfile.TemporaryDirectory() as tmp:
            book = Workbook()
            sheet = book.active
            sheet.append(["Income", "Quarter"])
            sheet.append([1, "Q1"])
            sheet.append([2, None])
            sheet.append([3, '=IF(A4>2,"Q4","Q1")'])
            raw = Path(tmp) / "raw.xlsx"
            book.save(raw)
            verifier.OUTPUT_FILE = Path(tmp) / "output.xlsx"
            for cached, error in [("Q4", None), ("Q9", "Invalid Quarter"), (None, "Missing Quarter")]:
                with self.subTest(cached=cached):
                    # openpyxl writes formulas without caches. Supply Excel's string result.
                    with ZipFile(raw) as src, ZipFile(verifier.OUTPUT_FILE, "w") as dest:
                        for name in src.namelist():
                            data = src.read(name)
                            if name == "xl/worksheets/sheet1.xml" and cached:
                                tree = ET.fromstring(data)
                                cell = tree.find(".//{*}c[@r='B4']")
                                cell.set("t", "str")
                                cell.find("{*}v").text = cached
                                data = ET.tostring(tree)
                            dest.writestr(name, data)
                    output = load_workbook(verifier.OUTPUT_FILE)
                    if error:
                        with self.assertRaisesRegex(AssertionError, error):
                            check(output.active, ["income", "quarter"])
                    else:
                        check(output.active, ["income", "quarter"])
                    output.close()
