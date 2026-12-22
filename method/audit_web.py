"""Opt-in browser regression with synthetic inventory and no network. No CLI calls."""
import argparse
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import dashboard
import health


def sample(folder):
    audit = health.Audit(folder)
    for i, (name, desc) in enumerate([
        ("sheets", "核对汇总表与明细数据"),
        ("slides", "根据素材制作演示文稿"),
        ("video", "生成视频剪辑清单"),
        ("notes", "整理会议纪要"),
    ]):
        path = folder / name / "SKILL.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"---\nname: {name}\ndescription: {desc}\n---", "utf8")
        audit.add(path, "个人", "Codex")
        if i != 3:
            today = date.today().isoformat()
            evidence = "待核实线索" if i == 2 else "读取成功"
            audit.events.append(("Codex", name, today, health.norm(path), evidence))
    data = audit.summarize()
    for row in data["rows"]:
        row["path"] = "demo/" + row["name"] + "/SKILL.md"
    dashboard.build(folder, data)
    return (folder / "index.html").read_text("utf8")


class WebTests(unittest.TestCase):
    def test_offline_report(self):
        for width in (390, 1260):
            page = self.browser.new_page(viewport={"width": width, "height": 850})
            self.addCleanup(page.close)
            errors, requests = [], []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on("request", lambda req: requests.append(req.url))
            page.route("**/*", lambda route: route.abort())
            page.set_content(self.html)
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
            self.assertIn("notes", page.locator("#list").inner_text())
            # No horizontal overflow
            no_overflow = page.evaluate(
                "document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"
            )
            self.assertTrue(no_overflow, f"Horizontal overflow at {width}px")
            self.assertEqual(page.locator("dialog, form, #choices, #settings").count(), 0)
            self.assertEqual(errors, [])
            self.assertEqual(requests, [])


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
