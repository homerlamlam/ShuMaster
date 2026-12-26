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
            html = sample(Path(tmp).resolve())
            for token in ("__ADVICE__", "__DATA__", "fetch(", "XMLHttpRequest", "confirmRun",
                          "syncModels", "addModel", "localhost", "127.0.0.1", "<form ", "<dialog", "innerHTML"):
                self.assertNotIn(token, html)
            for label in ("原对话", "优先处理", "按插件管理", "全部清单", "三步状态", "名词说明", "复制问 AI", "复制问 AI 跑分", "复制问 AI 测这个", "一键复制给 AI 批量停用/卸载", "说明偏长", "数据范围与统计方法", "--skill ", "自然科学", "网络安全", "domains-all", "overview-panel", "grade-badge", "diag-radar", "历史覆盖", "体检状态", "有使用证据", "目录容量", "长期无记录"):
                self.assertIn(label, html)
            self.assertNotIn('id="bench-cue"', html)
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
            self.assertFalse(item["requires_external_assets"])
        all_info = web_report.papers_info(include_experimental=True)
        self.assertEqual(set(all_info), set(run30.papers.COUNTS))
        self.assertTrue(all_info["bank-off"]["requires_external_assets"])
        self.assertTrue(all_info["bank-dev"]["requires_external_assets"])
        self.assertTrue(all_info["office8"]["requires_external_assets"])

    def test_benchmark_report_and_share_card(self):
        from PIL import Image
        import papers, report30, share

        spec = papers.read("screen")
        tasks = spec["chosen"]
        for diff, reads, off_tot, on_tot in [
            (10.0, "spreadsheets,data-analysis", 1000, 1200),
            (-5.0, "", 0, 500),
        ]:
            rows = [
                dict(
                    task=t,
                    off=dict(model="gpt-6.3-astra", effort="medium", prompt_hash="h", seconds=10.0, total=off_tot, input_tokens=off_tot, cached_input_tokens=0, output_tokens=0, uncached_plus_output=off_tot, passed=5, tests=10, score=0, continuous=70.0, reads="", injected="", skill_count=0, assignment_status="关闭", skill_records=""),
                    on=dict(model="gpt-6.3-astra", effort="medium", prompt_hash="h", seconds=12.0, total=on_tot, input_tokens=on_tot, cached_input_tokens=0, output_tokens=0, uncached_plus_output=on_tot, passed=6 if diff > 0 else 4, tests=10, score=0, continuous=70.0 + diff, reads=reads if i == 0 else "", injected="", skill_count=5, assignment_status="自主选择", skill_records=reads if i == 0 else ""),
                )
                for i, t in enumerate(tasks)
            ]
            m = dict(
                off=dict(seconds=30.0, commands=3, total=off_tot * 3, input_tokens=off_tot * 3, cached_input_tokens=0, output_tokens=0, uncached_plus_output=off_tot * 3, passed=15, tests=30, score=0.0, continuous=70.0, median_seconds=10.0, reads=0, full=0),
                on=dict(seconds=36.0, commands=4, total=on_tot * 3, input_tokens=on_tot * 3, cached_input_tokens=0, output_tokens=0, uncached_plus_output=on_tot * 3, passed=18 if diff > 0 else 12, tests=30, score=0.0, continuous=70.0 + diff, median_seconds=12.0, reads=1 if reads else 0, full=0),
                score=dict(delta=0.0, win=0, tie=3, loss=0, sign_p=1.0),
                continuous=dict(delta=diff, win=3 if diff > 0 else 0, tie=0, loss=3 if diff < 0 else 0, sign_p=0.25),
                wall=40.0,
                with_grading=45.0,
            )
            cfg = dict(provider="codex", workers=5, profile="screen")
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp).resolve()
                report30.render(out, rows, m, cfg)
                html = (out / "index.html").read_text("utf8")
                for bad in ("fetch(", "XMLHttpRequest", "<form ", "<dialog", "innerHTML"):
                    self.assertNotIn(bad, html)
                for ok in ("逐题成绩", "成绩与用量", "展开完整 Token 与耗时明细", "如何解读"):
                    self.assertIn(ok, html)
                png = out / "share.png"
                data = dict(agent="codex", skill="", selection=spec, summary=m, rows=rows)
                share.draw(data, png)
                with Image.open(png) as img:
                    self.assertEqual(img.width, 1080)
                    self.assertGreater(img.height, 800)
                with self.assertRaises(ValueError):
                    share.draw(dict(data, rows=rows[:-1]), out / "bad.png")
                self.assertNotIn("仅反映同模型随机波动", html)
                for row in rows:
                    report30.assignment(row, "not-in-records")
                report30.render(out, rows, m, dict(cfg, skill="not-in-records"))
                targeted = (out / "index.html").read_text("utf8")
                self.assertIn("未检测到指定 Skill", targeted)
                self.assertIn("读取或激活的题数", targeted)
                self.assertNotIn("仅反映同模型随机波动", targeted)

    def test_cross_platform_helpers_and_font_fallback(self):
        from unittest.mock import patch
        from PIL import Image
        import papers, platform_utils, share

        self.assertFalse(platform_utils.is_network_or_unc_path("/Users/alice/ShuMaster"))
        self.assertFalse(platform_utils.is_network_or_unc_path("/home/alice/ShuMaster"))
        self.assertTrue(platform_utils.is_network_or_unc_path("//server/share"))
        self.assertTrue(platform_utils.is_network_or_unc_path("\\\\server\\share"))

        spec = papers.read("screen")
        rows = [
            dict(
                task=t,
                off=dict(model="demo", effort="medium", prompt_hash="h", seconds=5.0, total=100, input_tokens=100, cached_input_tokens=0, output_tokens=0, uncached_plus_output=100, passed=1, tests=1, score=100, continuous=100.0, reads="", injected="", skill_count=0, assignment_status="关闭", skill_records=""),
                on=dict(model="demo", effort="medium", prompt_hash="h", seconds=6.0, total=120, input_tokens=120, cached_input_tokens=0, output_tokens=0, uncached_plus_output=120, passed=1, tests=1, score=100, continuous=100.0, reads="", injected="", skill_count=1, assignment_status="自主选择", skill_records=""),
            )
            for t in spec["chosen"]
        ]
        m = dict(
            off=dict(seconds=15.0, commands=1, total=300, input_tokens=300, cached_input_tokens=0, output_tokens=0, uncached_plus_output=300, passed=3, tests=3, score=100.0, continuous=100.0, median_seconds=5.0, reads=0, full=3),
            on=dict(seconds=18.0, commands=1, total=360, input_tokens=360, cached_input_tokens=0, output_tokens=0, uncached_plus_output=360, passed=3, tests=3, score=100.0, continuous=100.0, median_seconds=6.0, reads=0, full=3),
            score=dict(delta=0.0, win=0, tie=3, loss=0, sign_p=1.0),
            continuous=dict(delta=0.0, win=0, tie=3, loss=0, sign_p=1.0),
            wall=20.0,
            with_grading=22.0,
        )
        with tempfile.TemporaryDirectory() as tmp, patch.object(platform_utils, "find_cjk_font", return_value=None):
            png = Path(tmp).resolve() / "fallback.png"
            share.draw(dict(agent="codex", skill="", selection=spec, summary=m, rows=rows), png)
            with Image.open(png) as img:
                self.assertEqual(img.width, 1080)
