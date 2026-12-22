"""Read-only report regressions. No browser, network or real model calls."""
import tempfile
import unittest
from pathlib import Path
import run30
import web_report
from method.audit_web import sample


class StaticReportTests(unittest.TestCase):
    def test_report_has_no_execution_surface(self):
        with tempfile.TemporaryDirectory() as tmp:
            html = sample(Path(tmp))
            for token in ("__ADVICE__", "__DATA__", "fetch(", "XMLHttpRequest", "confirmRun",
                          "syncModels", "addModel", "localhost", "127.0.0.1", "<form "):
                self.assertNotIn(token, html)
            self.assertIn("原对话", html)
            self.assertIn("Skill 清单", html)
            self.assertFalse(hasattr(web_report, "make_server"))

    def test_papers(self):
        info = web_report.papers_info()
        for key, n in run30.papers.COUNTS.items():
            self.assertEqual(info[key]["answers"], 2*n)
            self.assertEqual(info[key]["probes"], 2)
