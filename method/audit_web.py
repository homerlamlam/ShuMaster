"""Opt-in browser regression with synthetic inventory and no network. No CLI calls."""
import argparse
import csv
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import dashboard
import health

BASE = Path(__file__).resolve().parents[1]


def inventory(folder, *, with_logs=True, name_only=False, warning=False, discovery_errors=0):
    audit = health.Audit(folder)
    audit.errors = discovery_errors
    today = date.today().isoformat()
    for i, (name, desc) in enumerate([
        ("sheets", "核对汇总表与明细数据"),
        ("slides", "根据素材制作演示文稿"),
        ("video", "生成视频剪辑清单"),
        ("notes", "整理会议纪要"),
    ]):
        path = folder / ".codex" / "skills" / name / "SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\nname: {name}\ndescription: {desc}\n---", "utf8")
        if name_only and i == 0:
            audit.desktop = (today, [path])
            audit.codex_vis.update(omit_descriptions=True, used_tokens=20, budget_tokens=5440)
        if with_logs and i != 3:
            audit.stats["Codex"]["scanned"] += 1
            audit.client_dates["Codex"].append(today)
            evidence = "待核实线索" if i == 2 else "读取成功"
            audit.events.append(("Codex", name, today, health.norm(path.resolve()), evidence))
    if warning:
        audit.codex_vis.update(warning="Exceeded skills context budget.", omitted_count=1)
    data = audit.run()
    for row in data["rows"]:
        row["path"] = "demo/" + row["name"] + "/SKILL.md"
    return data


def sample(folder):
    data = inventory(folder)
    dashboard.build(folder, data)
    return (folder / "index.html").read_text("utf8")


class WebTests(unittest.TestCase):
    def page(self, html, width=390):
        page = self.browser.new_page(
            viewport={"width": width, "height": 850}, offline=True, reduced_motion="reduce",
        )
        self.addCleanup(page.close)
        page.set_default_timeout(4000)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("request", lambda req: errors.append(req.url) if not req.url.startswith("blob:") else None)
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        self.addCleanup(self.assertEqual, errors, [])
        page.set_content(html)
        return page

    def fits(self, page):
        self.assertTrue(page.evaluate(
            "document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"
        ), f"Overflow at {page.viewport_size}")

    def report(self, transform=None, **options):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            data = inventory(folder, **options)
            if transform:
                transform(data)
            dashboard.build(folder, data)
            return (folder / "index.html").read_text("utf8")

    def test_copy_failure_keyboard_and_forms(self):
        page = self.page(self.html, 320)
        page.evaluate("""() => {
            Object.defineProperty(navigator, 'clipboard', {value: {
                writeText: () => Promise.reject(new Error('denied'))
            }})
            document.execCommand = () => false
        }""")
        self.fits(page)
        page.locator("#grade-badge").click()
        self.assertTrue(page.locator("#diagnostics").is_visible())
        self.assertTrue(page.locator("#radar").is_visible())
        self.assertIn("Codex · 3 份", page.locator("#radar").inner_text())
        self.assertIn("Claude Code · 未获得", page.locator("#radar").inner_text())
        page.locator("#grade-badge").click()
        self.assertFalse(page.locator("#radar").is_visible())
        page.keyboard.press("/")
        self.assertEqual(page.evaluate("document.activeElement.id"), "query")
        page.locator("#query").fill("not-a-skill")
        self.assertTrue(page.locator("#list .empty-state").is_visible())
        page.locator("#reset").click()
        self.assertEqual(page.locator("#list .skill-row").count(), 4)
        page.locator("#more-filters summary").click()
        page.locator("#usage").select_option("read")
        self.assertEqual(page.locator("#list .skill-row").count(), 2)
        page.locator("#list .skill-row summary").first.click()
        page.locator("#list .detail button").first.click()
        self.assertIn("--skill ", page.locator("#manual textarea").input_value())
        self.fits(page)
        page.keyboard.press("Escape")
        self.assertFalse(page.locator("#manual").is_visible())
        self.assertTrue(page.locator("#list .detail button:focus").count())
        self.assertEqual(page.locator("#bench-dims button").count(), 14)
        self.assertEqual(page.locator("#bench-dims button.quick-chip").count(), 5)
        page.locator("[data-dim=domains-all]").click()
        self.assertIn("230 次", page.locator("#suggestion").inner_text())
        self.assertIn("含 2 题联网", page.locator("#suggestion").inner_text())
        page.locator("#copy-bench").click()
        self.assertIn("115 题", page.locator("#manual textarea").input_value())
        page.keyboard.press("Escape")
        page.locator("[data-dim=domains-all]").click()
        self.assertIn("帮我选", page.locator("#suggestion").inner_text())
        self.fits(page)

    def test_share_keeps_evidence_without_local_actions_or_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            data = inventory(folder)
            row = next(r for r in data["rows"] if r["name"] == "notes")
            row.update(path="D:/private-demo/notes/SKILL.md",
                       description="private-notes", suggestion="可停用观察")
            (folder / "audit.json").write_text(json.dumps(data), "utf8")
            report = health.export_sanitized(folder, home=folder)["report"].read_text("utf8")
        for width in (320, 1260):
            page = self.page(report, width)
            self.assertIn("已脱敏", page.locator("body").inner_text())
            self.assertFalse(page.get_by_text("复制整理清单", exact=True).count())
            page.keyboard.press("/")
            page.locator("#query").fill("notes")
            page.locator("#list summary").first.focus()
            page.keyboard.press("Enter")
            detail = page.locator("#list .detail")
            self.assertIn("90 天", detail.inner_text())
            self.assertIn("路径已隐藏", detail.inner_text())
            self.assertIn("Codex", detail.inner_text())
            self.assertEqual(detail.locator("button").count(), 0)
            self.assertFalse("private-" in report)
            self.fits(page)

    def test_diagnostics_fit_inside_the_mobile_card(self):
        page = self.page(self.html, 320)
        page.locator("#grade-badge").click()
        for width in (320, 390, 720, 768, 1024, 1280):
            page.set_viewport_size({"width": width, "height": 900})
            self.assertTrue(page.locator("#diagnostics").is_visible())
            cards = page.locator("#diagnostics button")
            self.assertEqual(cards.count(), 4)
            self.assertTrue(cards.evaluate_all(
                "(buttons) => buttons.every(b => b.scrollWidth <= b.clientWidth + 1 && b.clientHeight < 76)"
            ), f"Clipped diagnostic label at {width}px")
            self.fits(page)
        page.locator("#diagnostics button").first.click()
        self.assertTrue(page.locator("#panel-all").is_visible())

    def test_mobile_history_and_filter_controls(self):
        page = self.page(self.html, 390)
        page.locator("#glossary summary").press("Enter")
        self.assertTrue(page.locator("#glossary[open]").is_visible())
        page.keyboard.press("Tab")
        self.assertFalse(page.locator("#glossary[open]").count())
        self.assertTrue(page.locator(".to-suite:focus").count())
        toggle = page.locator("#coverage-toggle")
        self.assertFalse(page.locator("#radar").is_visible())
        toggle.click()
        self.assertIn("Claude Code · 未获得", page.locator("#radar").inner_text())
        self.assertEqual(page.locator("#grade-badge").get_attribute("aria-expanded"), "true")
        page.locator("#grade-badge").click()
        self.assertEqual(toggle.get_attribute("aria-expanded"), "false")
        page.locator("#tab-all").click()
        page.locator("#more-filters summary").click()
        page.locator("#usage").select_option("read")
        for width in (320, 390, 768, 1280):
            page.set_viewport_size({"width": width, "height": 900})
            self.fits(page)
            self.assertTrue(page.locator("#reset").evaluate(
                "b => b.clientWidth >= 4 * parseFloat(getComputedStyle(b).fontSize)"
            ), f"Clear button squeezed at {width}px")
        page.locator("#reset").click()
        self.assertEqual(page.locator("#list .skill-row").count(), 4)

    def test_large_inventory_and_unsafe_input_stays_text(self):
        def many(data):
            item = data["rows"][0]
            data["rows"] = [
                dict(item, name="demo-" + str(i), description="</script><img src=x>")
                for i in range(101)
            ]
            data["summary"].update(entries=101, grouped={"个人": 101})
        page = self.page(self.report(many), 670)
        page.locator("#tab-all").click()
        self.assertEqual(page.locator("#list details").count(), 40)
        page.locator("#pager button").first.click()
        self.assertEqual(page.locator("#list details").count(), 80)
        page.locator("#pager button").last.click()
        page.locator("#list .skill-row").nth(100).wait_for()
        self.assertEqual(page.locator("img").count(), 0)
        page.locator("#query").fill("demo-100")
        self.assertEqual(page.locator("#list .skill-row").count(), 1)
        self.assertIn("<img src=x>", page.locator("#list").inner_text())
        self.fits(page)

    def test_empty_inventory_and_hidden_descriptions(self):
        empty = self.page(self.report(lambda data: data.update(rows=[])), 320)
        self.assertIn("未发现", empty.locator("#verdict").inner_text())
        self.assertFalse(empty.locator("#grade-badge").is_visible())
        self.assertEqual(empty.locator("#bench-dims button:enabled").count(), 0)
        self.fits(empty)

        page = self.page(self.report(name_only=True), 320)
        self.assertEqual(page.locator("#sec-visibility").count(), 0)
        self.assertNotIn("预算告警", page.locator("#grade-badge").inner_text())
        page.locator("#sec-budget summary").click()
        page.locator("#sec-budget button").click()
        self.assertIn("sheets", page.locator("#list").inner_text())
        self.assertEqual(page.locator("#list .skill-row").count(), 1)
        self.assertEqual(page.locator("#usage").input_value(), "truncated")
        self.fits(page)

    def test_explicit_budget_warning_opens_session_evidence(self):
        page = self.page(self.report(name_only=True, warning=True), 320)
        self.assertEqual(page.locator("#grade-sub").inner_text(), "预算告警")
        page.locator("#batch-clean button").first.click()
        self.assertTrue(page.locator("#sec-visibility[open]").is_visible())
        self.assertIn("1 项", page.locator("#sec-visibility .quantity").inner_text())
        self.fits(page)

    def test_discovery_error_marks_partial_coverage_even_when_logs_are_read(self):
        page = self.page(self.report(discovery_errors=1), 390)
        page.locator("#grade-badge").click()
        self.assertIn("Codex · 部分缺失", page.locator("#radar").inner_text())

    def test_partial_codex_coverage_and_desktop_configuration(self):
        def configure(data):
            data["clients"]["Codex"].update(compressed_unavailable=12, unsupported=12)
            data["rows"][0].update(
                name="extension", clients=["VS Code"], conditional=True,
                configured_enabled=False, configuration_source="VS Code 默认配置",
            )

        page = self.page(self.report(configure), 320)
        page.locator("#sec-agents summary").click()
        page.locator("#sec-agents .diagnostic-body").wait_for()
        self.assertIn("12 份压缩日志", page.locator("#sec-agents").inner_text())
        self.fits(page)
        page.locator("#tab-all").click()
        page.locator("#query").fill("extension")
        page.locator("#list .skill-row summary").first.click()
        detail = page.locator("#list .detail").first
        detail.locator("dl").wait_for()
        self.assertIn("VS Code 默认配置", detail.inner_text())
        self.assertIn("有激活条件", detail.inner_text())
        self.assertNotIn("复制问 AI 测这个", detail.inner_text())
        self.fits(page)

    def test_missing_history_is_excluded_from_no_record_filter(self):
        page = self.page(self.report(with_logs=False), 390)
        self.assertEqual(page.locator("#grade-sub").inner_text(), "覆盖有限")
        page.locator("#tab-all").click()
        page.locator("[data-q='unused']").click()
        self.assertEqual(page.locator("#list .skill-row").count(), 0)
        page.locator("#reset").click()
        page.locator("#more-filters summary").click()
        page.locator("#usage").select_option("unknown")
        self.assertEqual(page.locator("#list .skill-row").count(), 4)

    @unittest.skipUnless((BASE / "research/domains.html").is_file(), "full checkout only")
    def test_library_browser(self):
        for filename in ("index.html", "domains.html"):
            page = self.page((BASE / "research" / filename).read_text("utf8"), 320)
            self.assertEqual(page.locator("#topics button").count(), 68)
            self.assertEqual(page.locator("#chart .blocks i").count(), 68)
            column = page.locator("#chart button").first
            column.click()
            self.assertEqual(column.get_attribute("aria-pressed"), "true")
            self.assertEqual(page.locator("#domain").input_value(), column.get_attribute("value"))
            self.assertEqual(page.locator("#topics button").count(), column.locator("i").count())
            column.click()
            self.assertEqual(page.locator("#topics button").count(), 68)
            page.locator("#q").fill("MAT-07")
            self.assertEqual(page.locator("#topics button").count(), 1)
            self.assertIn("MAT-07", page.locator("#eyebrow").inner_text())
            if page.locator("#more").is_visible():
                self.assertEqual(page.locator("article").count(), 12)
                page.locator("#more").click()
                self.assertGreater(page.locator("article").count(), 12)
            page.locator("article summary").first.click()
            page.locator("article pre").first.wait_for()
            self.fits(page)
            page.locator("#q").fill("no-results-709")
            page.locator("#reset").click()
            self.assertEqual(page.locator("#topics button").count(), 68)
            page.locator("#domain").select_option(label="自然科学")
            self.assertIn("SCI-01", page.locator("#eyebrow").inner_text())
            self.assertLess(page.locator("#topics button").count(), 68)
            self.fits(page)

    @unittest.skipUnless((BASE / "research/domains.html").is_file(), "full checkout only")
    def test_import_validation_weights_and_csv(self):
        page = self.page((BASE / "research/domains.html").read_text("utf8"))
        with (BASE / "research/integrated.csv").open(encoding="utf-8-sig", newline="") as f:
            tasks = [r["运行编号"] for r in csv.DictReader(f) if r["编号"] == "SCI-01"]
        page.locator("#import summary").click()
        files = page.locator("#files")

        def upload(name, scores):
            rows = []
            for task, score in zip(tasks, scores, strict=False):
                arm = dict(model="=unsafe", continuous=score)
                rows.append(dict(task=task, off=arm, on=arm))
            rows.append(dict(task="unscored"))
            return dict(name=name, mimeType="application/json", buffer=json.dumps(dict(rows=rows)).encode())

        first = upload("first.json", [50, 100])
        second = upload("second.json", [0])
        files.set_input_files([first, dict(first, name="copy.json"), second])
        page.locator("#save:enabled").wait_for()
        self.assertIn("跳过 2 条", page.locator("#msg").inner_text())
        self.assertEqual(page.locator("#result tr").count(), 137)
        self.assertEqual(page.locator("#result tr:visible").count(), 3)
        page.locator("#measured").uncheck()
        self.assertEqual(page.locator("#result tr:visible").count(), 137)
        self.assertEqual(page.locator("#result td").nth(7).inner_text(), "62.50")
        self.fits(page)
        with page.expect_download() as received:
            page.locator("#save").click()
        with received.value.path().open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 136)
        self.assertEqual(rows[0]["模型"], "'=unsafe")
        self.assertEqual(rows[0]["分数"], "62.50")
        self.assertEqual(rows[1]["分数"], "")
        files.set_input_files(upload("bad.json", [-1]))
        page.locator("#msg").filter(has_text="连续分").wait_for()
        self.assertTrue(page.locator("#save").is_disabled())
        self.assertEqual(page.locator("#result tr").count(), 0)
        files.set_input_files(dict(first, name="broken.json", buffer=b"{"))
        page.locator("#msg").filter(has_text="格式有误").wait_for()
        self.assertTrue(page.locator("#save").is_disabled())

    @unittest.skipUnless((BASE / "research/domains.html").is_file(), "full checkout only")
    def test_late_file_read_cannot_overwrite_newer_import(self):
        page = self.page((BASE / "research/domains.html").read_text("utf8"))
        page.locator("#import summary").click()
        page.evaluate("""async () => {
            let resolve
            const pending = new Promise(done => { resolve = done })
            const change = document.getElementById('files').onchange
            const old = change({target:{files:[{text:() => pending}]}})
            await change({target:{files:[{text:async () => '{"rows":[]}'}]}})
            resolve('broken')
            await old
        }""")
        self.assertIn("0 组结果", page.locator("#msg").inner_text())
        self.assertTrue(page.locator("#save").is_disabled())

    def test_filter_interrupts_expansion_without_stale_rows(self):
        def many(data):
            item = data["rows"][0]
            data["rows"] = [dict(item, name=f"demo-{i}") for i in range(1200)]
            data["summary"].update(entries=1200, grouped={"个人": 1200})
        page = self.page(self.report(many))
        page.locator("#tab-all").click()
        page.evaluate("""async () => {
            document.querySelector('#pager button:last-of-type').click()
            const query = document.getElementById('query')
            query.value = 'demo-1174'
            query.dispatchEvent(new Event('input'))
            await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))
        }""")
        self.assertEqual(page.locator("#list details").count(), 1)
        self.assertIn("demo-1174", page.locator("#list").inner_text())
        self.assertFalse(page.locator("#pager button").count())

    def test_check_details_follow_search_keyboard_and_score_filters(self):
        import results_page
        from report30 import normalize

        tasks = []
        for i in range(2):
            key = "test_index_speedup" if i == 0 else "test_" + "非常长的检查名" * 16
            identity = dict(model="demo", effort="default", prompt_hash="pair", verifier="fixture")
            off = dict(cases={key: "pass", "test_control": "pass"}, passed=2, reads="", **identity)
            on = dict(cases={key: "failure", "test_control": "pass"}, passed=1, reads="demo", **identity)
            task = dict(task="parallel-tfidf-search" if i == 0 else "other", off=off, on=on)
            normalize(task)
            tasks.append(task)
        rows = results_page.tasks_table(tasks, {}, {}, False)
        assets = BASE / "assets"
        style = "".join((assets / name).read_text("utf8") for name in ("theme.css", "results.css"))
        script = (assets / "results.js").read_text("utf8")
        html = f"""<style>{style}</style><input id="task-q"><div id="task-filters">
            <button data-f="up">上升</button><button data-f="all">全部</button></div>
            <div id="task-count"></div><div id="no-tasks" hidden><button id="clear">清除筛选</button></div>
            <div class="tasks"><table><tbody>{rows}</tbody></table></div><script>{script}</script>"""
        for width in (320, 768, 1260):
            page = self.page(html, width)
            details = page.locator(".check-detail")
            self.assertEqual(details.count(), 2)
            details.last.locator("summary").focus()
            page.keyboard.press("Enter")
            self.assertTrue(details.last.locator("li").first.is_visible())
            self.fits(page)
            for text in ("test_index_speedup", "建索引"):
                page.locator("#task-q").fill(text)
                self.assertEqual(page.locator(".task-row:visible").count(), 1)
                self.assertEqual(page.locator(".check-detail:visible").count(), 1)
                first = details.first.locator("li").first
                self.assertTrue(first.is_visible())
                self.assertIn("test_index_speedup", first.inner_text())
                self.assertIn("未通过", first.inner_text())
                self.fits(page)
            page.locator("[data-f=up]").click()
            self.assertEqual(page.locator("tbody tr:visible").count(), 0)
            page.locator("#clear").click()
            self.assertEqual(page.locator(".task-row:visible").count(), 2)
            self.assertEqual(page.locator(".check-detail[open]").count(), 1)
            self.assertTrue(details.last.locator("li").first.is_visible())
            self.assertEqual(page.evaluate("document.activeElement.id"), "task-q")

    def test_mobile_task_filters_keep_metric_rows_together(self):
        from results_page import tasks_table
        tasks = []
        for i, score in enumerate((90, 55, 70)):
            part = dict(continuous=70, reads="", passed=1, tests=1, metrics={"test": 30})
            tasks.append(dict(task="item-" + str(i), off=part, on=dict(part, continuous=score, reads="demo" if i == 1 else "")))
        assets = BASE / "assets"
        style = "".join((assets / name).read_text("utf8") for name in ("theme.css", "results.css"))
        script = (assets / "results.js").read_text("utf8")
        rows = tasks_table(tasks, {}, {}, False)
        page = self.page(f"""<style>{style}</style><input id="task-q"><div id="task-filters">
            <button data-f="up">up</button><button data-f="read">read</button></div>
            <div id="task-count"></div><div id="no-tasks"><button id="clear">清除筛选</button></div>
            <div id="tasks"><table><tbody>{rows}</tbody></table></div><script>{script}</script>""")
        for mode, key in (("up", "item-0"), ("read", "item-1")):
            page.locator(f"[data-f={mode}]").click()
            self.assertEqual(page.locator(".task-row:visible").count(), 1)
            self.assertEqual(page.locator("tr.metric:visible").get_attribute("data-parent"), key)
        page.locator("#task-q").fill("unknown")
        self.assertEqual(page.locator("tr:visible").count(), 0)
        page.locator("#clear").click()
        self.assertEqual(page.locator("tr:visible").count(), 6)

    def test_offline_report(self):
        for width in (390, 1260):
            page = self.page(self.html, width)
            self.assertIn("帮我选", page.locator("#suggestion").inner_text())
            # Default active tab is 优先处理
            self.assertEqual(page.locator("#tab-priority").get_attribute("aria-selected"), "true")
            self.assertTrue(page.locator("#panel-priority").is_visible())
            self.assertFalse(page.locator("#panel-all").is_visible())
            # Keyboard ArrowRight switches to 按插件管理
            page.locator("#tab-priority").focus()
            page.keyboard.press("ArrowRight")
            self.assertEqual(page.locator("#tab-plugins").get_attribute("aria-selected"), "true")
            self.assertTrue(page.locator("#panel-plugins").is_visible())
            # Click 全部清单 and filter
            page.locator("#tab-all").click()
            self.assertTrue(page.locator("#panel-all").is_visible())
            page.locator("#query").fill("sheets")
            self.assertIn("sheets", page.locator("#list").inner_text())
            page.locator("#query").fill("")
            page.locator("#quick-filters button[data-q='unused']").click()
            self.assertEqual(page.locator("#list .skill-row").count(), 1)
            self.assertIn("notes", page.locator("#list").inner_text())
            # No horizontal overflow
            no_overflow = page.evaluate(
                "document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"
            )
            self.assertTrue(no_overflow, f"Horizontal overflow at {width}px")
            self.assertEqual(page.locator("dialog, form, #choices, #settings").count(), 0)


def main():
    from playwright.sync_api import sync_playwright
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", choices=("chrome", "msedge", "chromium"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
        WebTests.html = sample(Path(tmp))
        WebTests.browser = playwright.chromium.launch(channel=args.channel)
        try:
            unittest.main(argv=[sys.argv[0]], verbosity=2)
        finally:
            WebTests.browser.close()


if __name__ == "__main__":
    main()
