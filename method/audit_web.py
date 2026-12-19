"""Opt-in browser regression with synthetic inventory and intercepted HTTP. No CLI calls."""
import argparse
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from time import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import dashboard
import health
import model_catalog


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


class Fixture:
    url = "http://127.0.0.1:45555/fixture/"

    def __init__(self, html):
        self.html = html
        self.starts = []
        self.history = []
        self.clients = ["codex"]
        self.state = dict(phase="idle", ticket="sample")
        self.disconnected = self.drop_reply = False

    def handle(self, route):
        req = route.request
        if not req.url.startswith(self.url):
            return route.abort()
        path = req.url[len(self.url):]
        if not path:
            return route.fulfill(content_type="text/html; charset=utf-8", body=self.html)
        if self.disconnected:
            return route.abort()
        if path == "models":
            return route.fulfill(json=dict(catalog=model_catalog.presets(),
                                           clients=self.clients, synced={}, failed=[]))
        if path == "history":
            return route.fulfill(json=dict(items=self.history, skipped=0))
        if path == "start":
            payload = req.post_data_json
            self.starts.append(payload)
            self.state = dict(phase="正在作答", ticket="started", busy=True, id="sample",
                              done=0, total=46, start=time(), tokens=0, form=payload["form"],
                              model=payload["model"], effort=payload["effort"],
                              agent=payload["agent"], skill=payload["skill"])
            if self.drop_reply:
                return route.abort()
        elif path == "stop":
            self.state.update(stopping=True)
        elif path != "state":
            return route.fulfill(status=404, json={})
        return route.fulfill(json=dict(self.state, clients=self.clients))


class WebTests(unittest.TestCase):
    def setUp(self):
        self.fixture = Fixture(self.html)
        self.page = page = self.browser.new_page(service_workers="block", reduced_motion="reduce")
        self.addCleanup(page.close)
        self.errors = []
        page.on("pageerror", lambda exc: self.errors.append(str(exc)))
        page.set_default_timeout(3500)
        page.route("**/*", self.fixture.handle)
        page.clock.install()
        self.quick = page.locator('[data-form="quick"] button')
        self.dialog = page.get_by_role("dialog")

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def open(self):
        self.page.goto(self.fixture.url)
        self.page.locator("#syncModels:enabled").wait_for()

    def test_quick_scope_and_cost_before_consent(self):
        self.open()
        self.quick.click()
        text = self.dialog.inner_text()
        self.assertRegex(text, r"30\s*题.*专业")
        self.assertRegex(text, r"23\s*题.*等权")
        self.assertRegex(text, r"46\s*次")
        self.assertIn("探针", text)
        self.page.get_by_role("button", name="返回").click()
        self.assertEqual(self.fixture.starts, [])

    def test_history_without_token_total_can_still_open_its_report(self):
        self.fixture.history = [
            dict(id="old", job="sample", title="极速体检", date="2026-12-18", status="已完成",
                 source="demo", count=3, evidence=1, on=70, off=80, tokens=None,
                 files=["index.html"])
        ]
        self.open()
        self.page.locator("#pastToggle").click()
        self.page.locator("#pastRefresh:enabled").wait_for()
        past = self.page.locator("#pastRows")
        self.assertIn("-10.00", past.inner_text())
        self.assertNotIn("0 Token", past.inner_text())
        self.assertEqual(past.get_by_role("link").count(), 1)

    def test_no_client_then_sync_first_available_family(self):
        self.fixture.clients = []
        self.open()
        self.assertTrue(self.quick.is_disabled())
        self.assertIn("客户端", self.page.locator("#modelStatus").inner_text())
        self.assertNotIn("GPT", self.page.locator("#modelStatus").inner_text())
        self.fixture.clients = ["agy"]
        self.page.locator("#syncModels").click()
        self.page.locator("#syncModels:enabled").wait_for()
        self.assertEqual(self.page.locator("#family").input_value(), "Gemini")
        self.assertTrue(self.quick.is_enabled())

    def test_all_paper_sizes_and_risks_on_narrow_screen(self):
        self.page.set_viewport_size({"width": 360, "height": 740})
        self.open()
        forms = {"screen": 3, "quick": 23, "pro": 30, "all": 64,
                 "video-screen": 3, "video-quick": 10, "video-pro": 20, "video-all": 35,
                 "sheets": 4, "office": 3, "finance": 6, "code": 2,
                 "science": 3, "design": 3, "energy": 5, "operations": 3}
        for form, count in forms.items():
            with self.subTest(form=form):
                topic = ("all" if form in ("screen", "quick", "pro", "all") else
                         "video" if form.startswith("video-") else form)
                self.page.locator("#topic").select_option(topic)
                card = self.page.locator(f'[data-form="{form}"]')
                self.assertEqual(card.locator("li").count(), count)
                card.get_by_role("button").click()
                text = self.dialog.inner_text()
                self.assertRegex(text, rf"\b{2*count}\s*次")
                self.assertEqual("联网取数" in text, form in ("finance", "pro", "all"))
                self.assertEqual("求解" in text, form in ("energy", "pro", "all"))
                self.assertTrue(self.dialog.evaluate("el=>el.scrollWidth<=el.clientWidth"))
                self.page.keyboard.press("Escape")
        self.assertEqual(self.fixture.starts, [])

    def test_disconnect_cancels_pending_confirmation(self):
        self.open()
        self.quick.click()
        self.fixture.disconnected = True
        self.page.clock.fast_forward(26000)
        self.page.locator("#warn:not(:empty)").wait_for()
        self.assertFalse(self.dialog.is_visible())
        self.assertTrue(self.quick.is_disabled())
        self.assertEqual(self.fixture.starts, [])
        self.fixture.disconnected = False
        self.page.clock.fast_forward(26000)
        self.page.locator('[data-form="quick"] button:enabled').wait_for()
        self.assertEqual(self.fixture.starts, [])

    def test_missing_start_reply_checks_state_without_resubmitting(self):
        self.open()
        self.quick.click()
        self.fixture.drop_reply = True
        self.page.locator("#go").click()
        self.page.locator("#stop").wait_for()
        self.assertEqual(len(self.fixture.starts), 1)
        self.assertTrue(self.quick.is_disabled())

    def test_another_tab_invalidates_confirmation(self):
        self.open()
        self.quick.click()
        self.fixture.state["ticket"] = "new"
        self.page.clock.fast_forward(26000)
        self.dialog.wait_for(state="hidden", timeout=1500)
        self.assertEqual(self.fixture.starts, [])

    def test_reopen_active_job_shows_the_requested_model_and_restores_controls(self):
        self.fixture.clients = ["codex", "agy"]
        self.fixture.state = dict(phase="正在作答", ticket="accepted", busy=True, id="test-job",
                                  done=4, total=6, start=time(), tokens=1234, form="screen",
                                  agent="agy", model="gemini-4-neon-medium", effort="default", skill="")
        self.page.goto(self.fixture.url)
        self.page.locator("#stop:enabled").wait_for()
        job = self.page.locator("#job").inner_text()
        for text in ("Antigravity", "gemini-4-neon-medium", "客户端默认", "4 / 6"):
            self.assertIn(text, job)
        self.assertFalse(self.page.locator("#model").is_visible())
        self.assertTrue(self.quick.is_disabled())
        self.fixture.state.update(busy=False, stopped=True, end=time(), phase="已停止")
        self.page.clock.fast_forward(3000)
        self.page.locator("#model:enabled").wait_for()
        self.assertIn("已停止", self.page.locator("#job").inner_text())
        self.assertTrue(self.quick.is_enabled())
        self.assertEqual(self.fixture.starts, [])

    def test_escape_and_repeated_confirm(self):
        self.open()
        self.quick.click()
        self.page.keyboard.press("Escape")
        self.assertEqual(self.fixture.starts, [])
        self.quick.click()
        self.page.locator("#go").dblclick()
        self.page.locator("#stop").wait_for()
        self.assertEqual(len(self.fixture.starts), 1)
        self.assertEqual(self.fixture.starts[0]["form"], "quick")

    def test_stop_unavailable_during_disconnect(self):
        self.open()
        self.quick.click()
        self.page.locator("#go").click()
        stop = self.page.locator("#stop")
        stop.wait_for()
        self.fixture.disconnected = True
        self.page.clock.fast_forward(3000)
        self.page.locator("#warn:not(:empty)").wait_for()
        self.assertTrue(stop.is_disabled() or not stop.is_visible())
        self.fixture.disconnected = False
        self.page.clock.fast_forward(26000)
        self.page.locator("#stop:enabled").click()
        self.page.locator("#stop").wait_for(state="hidden")
        self.assertTrue(self.fixture.state.get("stopping"))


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
