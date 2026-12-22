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
                          "syncModels", "addModel", "localhost", "127.0.0.1", "<form ", "<dialog", "innerHTML"):
                self.assertNotIn(token, html)
            for label in ("原对话", "优先处理", "按插件管理", "全部清单", "三步状态", "名词说明", "复制问 AI", "复制问 AI 跑分", "复制问 AI 测这个", "数据范围与统计方法"):
                self.assertIn(label, html)
            self.assertFalse(hasattr(web_report, "make_server"))

    def test_papers(self):
        info = web_report.papers_info()
        self.assertEqual(set(info), set(run30.papers.CORE_PROFILES))
        self.assertLessEqual(len({v["category"] for v in info.values()}), 5)
        for key, item in info.items():
            n = run30.papers.COUNTS[key]
            self.assertEqual(item["answers"], 2*n)
            self.assertEqual(item["probes"], 2)
            self.assertTrue(item["scope"])
            self.assertTrue(item["scoring"])
        all_info = web_report.papers_info(include_experimental=True)
        self.assertEqual(set(all_info), set(run30.papers.COUNTS))
