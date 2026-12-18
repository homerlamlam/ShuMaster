"""Offline tests for the local web controller. No sessions or model requests."""

import json, sys, threading, unittest, time, uuid, shutil, io
from pathlib import Path
from unittest.mock import patch
from http.client import HTTPConnection
import run30
import web_report as web
import dashboard
import model_catalog


class RunnerTests(unittest.TestCase):
    def test_workers(self):
        for agent in web.AGENTS:
            for form in web.FORMS:
                cmd = ["run", "--agent", agent, "--form", form]
                self.assertEqual(run30.parse_args(cmd).workers, 5)
                self.assertEqual(run30.parse_args(cmd + ["--workers", "1"]).workers, 1)

    def test_screen_parallel_pairs(self):
        barrier = threading.Barrier(5, timeout=5)
        tasks = ["a", "b", "c"]

        def answer(root, runner, cfg, arm, task):
            if (arm, task) != ("off", "c"):
                barrier.wait()
            return arm, task

        with (
            patch("run30.sha", return_value="hash"),
            patch("run30.a.read", return_value={"chosen": tasks}),
            patch("run30.trial", side_effect=answer),
            patch("run30.grade30.grade") as grade,
            patch("run30.export_report") as export,
            patch("sys.stdout", new_callable=io.StringIO),
        ):
            cfg = dict(form="hash", workers=run30.parse_args(["run", "--form", "screen"]).workers)
            run30.execute(Path.cwd(), None, cfg)
            self.assertCountEqual(
                [call.args[1:] for call in grade.call_args_list],
                [(arm, task) for task in tasks for arm in ("on", "off")],
            )
            export.assert_called_once()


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

    def test_model_picker_layout(self):
        dashboard.build(self.base, dict(rows=[], summary=dict(grouped={}),
                                        history={}, clients={}))
        page = (self.base / "index.html").read_text("utf8")
        settings = page.split('<div id="settings">', 1)[1].split("</div>", 1)[0]
        self.assertEqual(settings.count("<select"), 3)
        for field in ("family", "model", "effort"):
            self.assertIn(f'<select id="{field}"', settings)
        advanced = page.split('<details id="advancedSettings">', 1)[1].split("</details>", 1)[0]
        self.assertIn('<select id="topic"', advanced)
        self.assertIn('<select id="client"', advanced)
        self.assertNotIn("__MODELS__", page)
        self.assertNotIn("__PAPERS__", page)

    def test_catalog(self):
        raw = json.dumps({"models": [
            dict(slug="new", visibility="list", supported_reasoning_levels=[
                {"effort": "ultra"}, {"effort": "future"}]),
            dict(slug="private", visibility="hide"),
        ]})
        models = model_catalog.parse("codex", raw)
        self.assertNotIn("private", models)
        self.assertEqual(models["new"]["options"]["future"], ["new", "future"])
        self.assertNotIn("low", models["new"]["options"])
        with self.assertRaises(ValueError):
            model_catalog.parse("agy", "login required")
        agy = model_catalog.parse("agy", "x-high\tX (High)\nx-low\tX (Low)")
        self.assertEqual(agy["x"]["options"], {
            "high": ["x-high", "default"], "low": ["x-low", "default"]})
        ticket = {"ticket": self.r.ticket}
        with patch("web_report.detect", return_value=["agy"]), patch(
            "model_catalog.discover", side_effect=[agy, OSError()]
        ) as load:
            self.assertEqual(self.call("models", {})[0], 400)
            load.assert_not_called()
            self.assertEqual(self.call("models", ticket)[0], 200)
            state = json.loads(self.call("models", ticket)[1])
            self.assertEqual(state["failed"], ["agy"])
            self.assertEqual(state["catalog"]["agy"], agy)
            self.assertEqual(self.call("start", self.data)[0], 400)
            self.assertEqual(self.call("start", {**self.data, "model": "x-high",
                                                "effort": "high"})[0], 400)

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

    def test_all_forms(self):
        with patch("web_report.shutil.which", return_value="present"):
            for form, n in web.FORMS.items():

                def simulate(cmd, job):
                    args = run30.parse_args(cmd[cmd.index("run"):])
                    self.assertEqual((args.form, args.workers), (form, 5))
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
