"""Read-only report regressions. No browser, network or real model calls."""

import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import run30

# isort: split
import web_report
from method.audit_web import sample


def screen_report(diff=10.0, reads="demo", off_tot=1000, on_tot=1200):
    spec = run30.papers.read("screen")
    tasks = spec["chosen"]
    rows = [
        dict(
            task=t,
            off=dict(
                model="gpt-6.3-astra",
                effort="medium",
                prompt_hash="h",
                seconds=10.0,
                total=off_tot,
                input_tokens=off_tot,
                cached_input_tokens=0,
                output_tokens=0,
                uncached_plus_output=off_tot,
                passed=5,
                tests=10,
                score=0,
                continuous=70.0,
                reads="",
                injected="",
                skill_count=0,
                assignment_status="关闭",
                skill_records="",
            ),
            on=dict(
                model="gpt-6.3-astra",
                effort="medium",
                prompt_hash="h",
                seconds=12.0,
                total=on_tot,
                input_tokens=on_tot,
                cached_input_tokens=0,
                output_tokens=0,
                uncached_plus_output=on_tot,
                passed=6 if diff > 0 else 4,
                tests=10,
                score=0,
                continuous=70.0 + diff,
                reads=reads if i == 0 else "",
                injected="",
                skill_count=5,
                assignment_status="自主选择",
                skill_records=reads if i == 0 else "",
            ),
        )
        for i, t in enumerate(tasks)
    ]
    m = dict(
        off=dict(
            seconds=30.0,
            commands=3,
            total=off_tot * 3,
            input_tokens=off_tot * 3,
            cached_input_tokens=0,
            output_tokens=0,
            uncached_plus_output=off_tot * 3,
            passed=15,
            tests=30,
            score=0.0,
            continuous=70.0,
            median_seconds=10.0,
            reads=0,
            full=0,
        ),
        on=dict(
            seconds=36.0,
            commands=4,
            total=on_tot * 3,
            input_tokens=on_tot * 3,
            cached_input_tokens=0,
            output_tokens=0,
            uncached_plus_output=on_tot * 3,
            passed=18 if diff > 0 else 12,
            tests=30,
            score=0.0,
            continuous=70.0 + diff,
            median_seconds=12.0,
            reads=1 if reads else 0,
            full=0,
        ),
        score=dict(delta=0.0, win=0, tie=3, loss=0, sign_p=1.0),
        continuous=dict(
            delta=diff,
            win=3 if diff > 0 else 0,
            tie=0,
            loss=3 if diff < 0 else 0,
            sign_p=0.25,
        ),
        wall=40.0,
        with_grading=45.0,
    )
    return dict(agent="codex", skill="", selection=spec, summary=m, rows=rows)


class StaticReportTests(unittest.TestCase):
    def test_catalog_note_is_in_local_report_but_not_in_safe_export(self):
        from audit_share import share_view
        from dashboard import report_data
        from method.audit_web import inventory

        with tempfile.TemporaryDirectory() as tmp:
            data = inventory(Path(tmp).resolve(), name_only=True)
            row = next(
                r for r in data["rows"]
                if r["visibility_by_client"]["Codex"] == "未在最近清单"
            )
            row["codex_catalog_exclusion"] = "explicit_only"
            report = report_data(data)
            display = next(r for r in report["rows"] if r["name"] == row["name"])
            self.assertIn("显式", display["codex_catalog_note"])
            self.assertIn("显式", report["score"]["sections"][1]["scope_note"])
            self.assertEqual(display["visibility_by_client"]["Codex"], "未在最近清单")
            safe = share_view(data, Path(tmp))
            self.assertNotIn("codex_catalog_exclusion", str(safe))
            self.assertNotIn("codex_catalog_note", str(safe))

    def test_shared_report_preserves_only_known_initiators(self):
        from audit_share import share_view

        for name in ("Antigravity", "Gemini CLI", "Claude Code", "Codex"):
            view = share_view({"rows": [], "report_agent": name}, Path("demo"))
            self.assertEqual(view["report_agent"], name)
        view = share_view({"rows": [], "report_agent": "private/home"}, Path("demo"))
        self.assertEqual(view["report_agent"], "unknown")
        self.assertNotIn("report_agent", share_view({"rows": []}, Path("demo")))

    def test_report_has_no_execution_surface(self):
        with tempfile.TemporaryDirectory() as tmp:
            html = sample(Path(tmp).resolve())
            for token in (
                "__ADVICE__",
                "__DATA__",
                "fetch(",
                "XMLHttpRequest",
                "confirmRun",
                "syncModels",
                "addModel",
                "localhost",
                "127.0.0.1",
                "<form ",
                "<dialog",
                "innerHTML",
                "grade-badge",
                "体检状态",
                "score-priority",
                "issue-jump",
                "一键复制给 AI 批量停用/卸载",
            ):
                self.assertNotIn(token, html)
            for label in (
                "原对话",
                "优先处理",
                "按插件管理",
                "全部清单",
                "三步状态",
                "名词说明",
                "复制问 AI",
                "复制问 AI 跑分",
                "复制问 AI 测这个",
                "浏览全部清单",
                "说明偏长",
                "数据范围与统计方法",
                "--skill ",
                "自然科学",
                "网络安全",
                "domains-all",
                "overview-panel",
                'id="coverage-toggle" aria-controls="radar diagnostics" '
                'aria-expanded="false"',
                "diag-radar",
                "历史覆盖",
                "有使用证据",
                "目录容量",
                "长期无记录",
            ):
                self.assertIn(label, html)
            self.assertNotIn('id="bench-cue"', html)
            self.assertFalse(hasattr(web_report, "make_server"))

    def test_papers(self):
        info = web_report.papers_info()
        self.assertEqual(set(info), set(run30.papers.CORE_PROFILES))
        self.assertLessEqual(len({v["category"] for v in info.values()}), 5)
        for key, item in info.items():
            n = run30.papers.COUNTS[key]
            self.assertEqual(item["answers"], 2 * n)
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

        import report30
        import share

        for diff, reads, off_tot, on_tot in [
            (10.0, "spreadsheets,data-analysis", 1000, 1200),
            (-5.0, "", 0, 500),
        ]:
            data = screen_report(diff, reads, off_tot, on_tot)
            rows, m = data["rows"], data["summary"]
            cfg = dict(provider="codex", workers=5, profile="screen")
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp).resolve()
                report30.render(out, rows, m, cfg)
                html = (out / "index.html").read_text("utf8")
                for bad in (
                    "fetch(",
                    "XMLHttpRequest",
                    "<form ",
                    "<dialog",
                    "innerHTML",
                ):
                    self.assertNotIn(bad, html)
                for ok in (
                    "逐题成绩",
                    "成绩与用量",
                    "展开完整 Token 与耗时明细",
                    "如何解读",
                ):
                    self.assertIn(ok, html)
                png = out / "share.png"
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
        from PIL import Image

        import papers
        import platform_utils
        import share

        self.assertFalse(
            platform_utils.is_network_or_unc_path("/Users/alice/ShuMaster")
        )
        self.assertFalse(platform_utils.is_network_or_unc_path("/home/alice/ShuMaster"))
        self.assertTrue(platform_utils.is_network_or_unc_path("//server/share"))
        self.assertTrue(platform_utils.is_network_or_unc_path("\\\\server\\share"))

        spec = papers.read("screen")
        rows = [
            dict(
                task=t,
                off=dict(
                    model="demo",
                    effort="medium",
                    prompt_hash="h",
                    seconds=5.0,
                    total=100,
                    input_tokens=100,
                    cached_input_tokens=0,
                    output_tokens=0,
                    uncached_plus_output=100,
                    passed=1,
                    tests=1,
                    score=100,
                    continuous=100.0,
                    reads="",
                    injected="",
                    skill_count=0,
                    assignment_status="关闭",
                    skill_records="",
                ),
                on=dict(
                    model="demo",
                    effort="medium",
                    prompt_hash="h",
                    seconds=6.0,
                    total=120,
                    input_tokens=120,
                    cached_input_tokens=0,
                    output_tokens=0,
                    uncached_plus_output=120,
                    passed=1,
                    tests=1,
                    score=100,
                    continuous=100.0,
                    reads="",
                    injected="",
                    skill_count=1,
                    assignment_status="自主选择",
                    skill_records="",
                ),
            )
            for t in spec["chosen"]
        ]
        m = dict(
            off=dict(
                seconds=15.0,
                commands=1,
                total=300,
                input_tokens=300,
                cached_input_tokens=0,
                output_tokens=0,
                uncached_plus_output=300,
                passed=3,
                tests=3,
                score=100.0,
                continuous=100.0,
                median_seconds=5.0,
                reads=0,
                full=3,
            ),
            on=dict(
                seconds=18.0,
                commands=1,
                total=360,
                input_tokens=360,
                cached_input_tokens=0,
                output_tokens=0,
                uncached_plus_output=360,
                passed=3,
                tests=3,
                score=100.0,
                continuous=100.0,
                median_seconds=6.0,
                reads=0,
                full=3,
            ),
            score=dict(delta=0.0, win=0, tie=3, loss=0, sign_p=1.0),
            continuous=dict(delta=0.0, win=0, tie=3, loss=0, sign_p=1.0),
            wall=20.0,
            with_grading=22.0,
        )
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(platform_utils, "find_cjk_font", return_value=None),
        ):
            png = Path(tmp).resolve() / "fallback.png"
            share.draw(
                dict(agent="codex", skill="", selection=spec, summary=m, rows=rows), png
            )
            with Image.open(png) as img:
                self.assertEqual(img.width, 1080)

    def page(self, data, *, links=None, **changes):
        config = dict(provider=data["agent"], workers=5, profile="screen")
        config.update(skill=data["skill"], **changes)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            run30.report30.render(folder, data["rows"], data["summary"], config, links)
            return (folder / "index.html").read_text("utf8")

    def test_old_client_fields_do_not_mutate_saved_summaries(self):
        for provider, note in (
            ("agy", "旧版 Antigravity 的文件读取与激活记录无法拆分"),
            ("gemini", "旧版记录未区分 Gemini 输出"),
        ):
            data = screen_report()
            data["agent"] = provider
            original = deepcopy(data)
            with self.subTest(provider=provider):
                html = self.page(data, regraded=True)
                self.assertIn(note, html)
                self.assertIn("离线复判", html)
                self.assertIn("读取或激活的题数（去重）", html)
                self.assertEqual(data, original)

    def test_missing_legacy_usage_never_becomes_a_measured_zero(self):
        data = screen_report()
        for arm in ("off", "on"):
            data["summary"][arm].pop("uncached_plus_output")
            data["summary"][arm].pop("total")
        html = self.page(data)
        self.assertIn("— → —", html)
        self.assertNotIn("未缓存输入加输出变化", html)
        self.assertIn("<td>总 Token</td><td>—</td><td>—</td>", html)

    def test_missing_or_invalid_inventory_count_is_not_a_measured_zero(self):
        for count, shown in ((None, "—"), ("<i>unknown</i>", "—"), (0, "0")):
            with self.subTest(count=count):
                data = screen_report()
                if count is None:
                    data["rows"][0]["on"].pop("skill_count")
                else:
                    data["rows"][0]["on"]["skill_count"] = count
                html = self.page(data)
                self.assertNotIn("<i>unknown</i>", html)
                self.assertIn(f"开启组清单 {shown} 条", html)

    def test_review_links_and_untrusted_names_stay_separate(self):
        data = screen_report()
        data["skill"] = "target<&>"
        data["rows"][0]["on"].update(
            model="model<&>", reads="target<&>", injected=["target<&>"]
        )
        plain = self.page(data)
        self.assertIn("target&lt;&amp;&gt;", plain)
        self.assertIn("model&lt;&amp;&gt;", plain)
        self.assertNotIn("target<&>", plain)
        self.assertNotIn("请勿直接外发", plain)
        link = '<a href="local/trace.html">复核</a>'
        task = data["rows"][0]["task"]
        local = self.page(data, links={task: link})
        self.assertIn("请勿直接外发", local)
        self.assertIn(link, local)
        self.assertNotIn(link, plain)

    def test_html_parses_each_answer_evidence_once(self):
        import report_values

        data = screen_report()
        with patch.object(
            report_values, "activations", wraps=report_values.activations
        ) as parse:
            self.page(data)
        items = [call.args[0] for call in parse.call_args_list]
        expected = [r[a] for r in data["rows"] for a in ("off", "on")]
        self.assertCountEqual(map(id, items), map(id, expected))

    def test_target_records_are_deduplicated_in_html_and_share_card(self):
        from PIL import ImageDraw

        import share

        data = screen_report()
        data["skill"] = "target"
        first, second, third = [r["on"] for r in data["rows"]]
        first.update(
            reads="alias,target",
            injected=["alias", "target"],
            skill_aliases={"alias": "target"},
        )
        second.update(reads="", injected=["other"])
        third.update(reads="target", injected=[])
        original = deepcopy(data)
        html = self.page(data)
        self.assertIn("2 <em>/ 3 题", html)
        self.assertIn("<td>2 / 3</td>", html)
        self.assertNotIn("零触发提示", html)
        drawn = []
        original_text = ImageDraw.ImageDraw.text

        def record(canvas, xy, value, *args, **kwargs):
            drawn.append(value)
            return original_text(canvas, xy, value, *args, **kwargs)

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(ImageDraw.ImageDraw, "text", record),
        ):
            share.draw(data, Path(tmp) / "card.png")
        self.assertIn("2 / 3 题", drawn)
        self.assertEqual(drawn.count("指定   target"), 1)
        self.assertLess(drawn.index("指定   target"), drawn.index("other"))
        self.assertEqual(data, original)

    def test_long_names_expand_card_and_failed_save_preserves_previous_png(self):
        from PIL import Image

        import share

        data = screen_report()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "card.png"
            share.draw(data, path)
            with Image.open(path) as image:
                original_size = image.size
            data["skill"] = "demo-long-name-" * 8
            data["rows"][0]["on"]["model"] = "example/model-" * 20
            share.draw(data, path)
            with Image.open(path) as image:
                self.assertEqual(image.width, original_size[0])
                self.assertGreater(image.height, original_size[1])
            before = path.read_bytes()
            with (
                patch.object(Image.Image, "save", side_effect=OSError("disk full")),
                self.assertRaises(OSError),
            ):
                share.draw(data, path)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_card_wrap_never_loses_a_character_when_a_glyph_is_wider_than_the_box(self):
        from itertools import islice

        import share

        class WideFont:
            @staticmethod
            def getlength(value):
                return len(value) * 50

        value = "ab-/中"
        lines = share._wrap(value, 31, lambda *_: WideFont(), limit=4)
        self.assertEqual(list(islice(lines, len(value) + 1)), list(value))

    def test_misordered_card_does_not_replace_a_prior_report(self):
        import share

        data = screen_report()
        data["rows"].reverse()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "existing.png"
            path.write_bytes(b"previous")
            with self.assertRaisesRegex(ValueError, "Mismatched form"):
                share.draw(data, path)
            self.assertEqual(path.read_bytes(), b"previous")
