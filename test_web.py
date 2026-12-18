"""Offline tests for the local web controller. No sessions or model requests."""

import json, sys, threading, unittest, time, uuid, shutil, io
from pathlib import Path
from unittest.mock import patch
from http.client import HTTPConnection
import run30
import web_report as web
import dashboard


class LocalTests(unittest.TestCase):
    def setUp(self):
        self.base = Path.cwd() / ("test-web-" + uuid.uuid4().hex)
        self.base.mkdir()
        self.addCleanup(shutil.rmtree, self.base)
        self.r = web.Run(self.base)
        self.r.clients = ["agy"]
        self.s = web.make_server(b"page", self.r)
        t = threading.Thread(target=self.s.serve_forever, daemon=True)
        t.start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)
        self.data = dict(
            form="screen",
            agent="agy",
            model="gemini-4-neon-medium",
            effort="default",
            ticket=self.r.ticket,
        )

    def call(self, path="", post=None, headers=None):
        conn = HTTPConnection(self.s.host, timeout=5)
        try:
            h = {
                "Origin": "http://" + self.s.host,
                "Content-Type": "application/json",
                "X-ShuMaster": "1",
            }
            if headers:
                h.update(headers)
            conn.request(
                "GET" if post is None else "POST",
                self.s.prefix + path,
                body=None if post is None else json.dumps(post),
                headers=h,
            )
            res = conn.getresponse()
            return res.status, res.read()
        finally:
            conn.close()

    def test_rejections(self):
        self.assertEqual(self.call()[1], b"page")
        self.assertEqual(self.call("state", headers={"Host": "other.invalid"})[0], 404)
        self.assertEqual(self.call("../manifest.json")[0], 404)
        self.assertEqual(
            self.call("start", self.data, {"Origin": "https://other.invalid"})[0], 403
        )
        with patch("web_report.sp.Popen") as proc:
            for changes in (
                {"agent": "codex"},
                {"form": "x"},
                {"ticket": "invalid"},
                {"model": "a & cmd"},
                {"model": "default"},
                {"id": "abc"},
                {"effort": "max"},
            ):
                self.assertEqual(self.call("start", {**self.data, **changes})[0], 400)
            proc.assert_not_called()

    def test_stop_and_lock(self):
        with (
            patch.object(self.r, "watch"),
            patch("web_report.shutil.which", return_value="present"),
        ):
            code, body = self.call("start", self.data)
            self.assertEqual(code, 200)
            v = json.loads(body)
            self.assertEqual(v["total"], 6)
            self.assertEqual(
                self.call("start", {**self.data, "ticket": v["ticket"]})[0], 400
            )
            self.assertEqual(self.call("stop", {"id": v["id"]})[0], 200)
            with self.assertRaisesRegex(RuntimeError, "SHU_USER_STOP"):
                run30.checkpoint(self.base / "runs" / v["id"], "trial")

    def test_three_forms(self):
        with patch("web_report.shutil.which", return_value="present"):
            for form, n in web.FORMS.items():

                def simulate(cmd, job):
                    self.assertEqual(cmd[cmd.index("--form") + 1], form)
                    root = self.base / "runs" / job
                    report = root / "report"
                    report.mkdir(parents=True)
                    for name in web.FILES:
                        dest = (
                            root / (job + "-return.zip")
                            if name == "return.zip"
                            else report / name
                        )
                        dest.write_text("test")
                    (report / "results.json").write_text(
                        json.dumps(
                            {
                                "rows": [{}] * (n // 2),
                                "summary": {
                                    "on": {"continuous": 82},
                                    "continuous": {"delta": 2},
                                },
                            }
                        )
                    )
                    with patch("web_report.sp.Popen") as proc:
                        fake = proc.return_value.__enter__.return_value
                        fake.stdout = io.StringIO(
                            "SHU probe\nSHU prepare\nSHU export\n"
                        )
                        fake.wait.return_value = 0
                        web.Run.watch(self.r, cmd, job)

                with patch.object(self.r, "watch", side_effect=simulate):
                    code, body = self.call(
                        "start", {**self.data, "ticket": self.r.ticket, "form": form}
                    )
                    self.assertEqual(code, 200)
                    for _ in range(200):
                        if not self.r.snapshot()["busy"]:
                            break
                        time.sleep(0.01)
                    v = self.r.snapshot()
                    self.assertEqual((v["done"], v["score"], v["delta"]), (n, 82, 2))
                    self.assertEqual(self.call(v["id"] + "/return.zip")[0], 200)
                    self.assertEqual(self.call(v["id"] + "/config.json")[0], 404)


if __name__ == "__main__":
    unittest.main()
