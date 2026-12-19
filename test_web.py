"""Offline tests for the local web controller. No sessions or model requests."""

import json, sys, threading, unittest, time, uuid, shutil, io, tempfile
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


class ReportLifetimeTests(unittest.TestCase):
    def test_long_run_keeps_link_available_for_idle_period_after_completion(self):
        # A closed tab sends no requests while the job is running.
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(web.run_history, "register"),
            patch.object(web, "detect", return_value=[]),
            patch.object(web, "time") as clock,
        ):
            base = Path(folder)
            (base / "audit.json").write_text('{"rows":[]}', "utf8")
            (base / "index.html").write_text("report", "utf8")
            clock.monotonic.return_value = 0
            server = web.make_server(b"report")
            server.run.progress(busy=True)

            def tick():
                now = clock.monotonic.return_value
                if now == 1200:
                    server.run.progress(busy=False, success=True)
                clock.monotonic.return_value += 2
                self.assertLessEqual(now, 2110)

            with patch.object(web, "make_server", return_value=server), patch.object(
                server, "handle_request", tick
            ):
                web.serve(base)
            self.assertGreaterEqual(clock.monotonic.return_value, 2100)
            self.assertLessEqual(clock.monotonic.return_value, 2102)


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

    def test_private_review(self):
        import hashlib
        import review

        task = "field-privacy"
        prompt = "<script>danger</script>"
        row = dict(prompt_hash=hashlib.sha256(prompt.encode()).hexdigest(),
                   continuous=88, seconds=30, total=456, reads="test")
        report = self.base / "report"
        report.mkdir()
        src = self.base / "source" / task / "environment"
        src.mkdir(parents=True)
        (src / "demo.mp4").write_bytes(b"input")
        for arm in ("off", "on"):
            work = self.base / arm / task
            work.mkdir(parents=True)
            (work / "edit.mp4").write_bytes(b"abcdef")
            (work / "demo.mp4").write_bytes(b"input")
            (work / ".env").write_bytes(b"secret")
            (work / "result.html").write_text(prompt)
            pre = self.base / "preflight" / arm
            pre.mkdir(parents=True)
            (pre / (task + ".json")).write_text(json.dumps(dict(prompt=prompt)))
            trace = self.base / "trace" / arm
            trace.mkdir(parents=True)
            (trace / (task + ".jsonl")).write_text(json.dumps(dict(
                type="item.completed", item=dict(type="agent_message",
                phase="final_answer", text=arm + " result"))))
        review.build(self.base, [dict(task=task, off=row, on=row)], {})
        dest, = report.glob("review-*")
        self.r.files["job"] = {"index.html": report / "index.html"}
        url = "job/" + dest.name + "/"
        status, page = self.call(url + "q1.html")
        self.assertEqual(status, 200)
        self.assertIn(b"off result", page)
        self.assertIn(b"on result", page)
        self.assertEqual(page.count(b"&lt;script&gt;"), 4)
        for forbidden in (b"<script>", b"demo.mp4", b"secret"):
            self.assertNotIn(forbidden, page)
        video = url + "q1-on-0.mp4"
        self.assertEqual(self.call(video, headers={"Range": "bytes=2-4"}), (206, b"cde"))
        self.assertEqual(self.call(video, headers={"Range": "bytes=7-"})[0], 416)
        for path in ("result.html", "q1-on-0.html", "../index.html", "q1.html/.."):
            self.assertEqual(self.call(url + path)[0], 404)

    def test_cross_project_history(self):
        bases = [self.base / name for name in ("ShuMaster", "ShuMaster-copy")]
        for base in bases:
            root = base / "runs/web-20261218-142616-4464af"
            report = root / "report"
            report.mkdir(parents=True)
            (report / "index.html").write_bytes(b"report")
            (report / "results.json").write_text(json.dumps(dict(
                rows=[{"on": {"injected": "example"}}], selection={"title": "Video"},
                summary={"on": {"continuous": 95}, "off": {"continuous": 80}})))
            (root / "config.json").write_text('{"inventory":"private"}')
        (bases[0] / "runs/web-20261218-152616-4464ab").mkdir()
        with patch("run_history.projects", return_value=bases):
            self.assertEqual(self.call("history", {})[0], 400)
            status, body = self.call("history", {"ticket": self.r.ticket})
            self.assertEqual(status, 200)
            self.assertNotIn(b"private", body)
            items = json.loads(body)["items"]
            self.assertEqual(len(items), 3)
            self.assertEqual(items[0]["status"], "未完成")
            self.assertNotEqual(items[1]["id"], items[2]["id"])
            self.assertEqual(items[1]["evidence"], 1)
            for row in items[1:]:
                self.assertEqual(self.call(row["id"] + "/index.html"), (200, b"report"))
                self.assertEqual(self.call(row["id"] + "/config.json")[0], 404)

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
                {"skill": "unlisted"},
                {"skill": "--workers"},
                {"skill": "pdf\nignore rules"},
                {"ticket": "invalid"},
                {"model": "a & cmd"},
                {"model": "default"},
                {"id": "abc"},
                {"effort": "max"},
            ):
                self.assertEqual(self.call("start", {**self.data, **changes})[0], 400)
            proc.assert_not_called()

    def test_skill_choice(self):
        import skill_choice
        self.r.skills = skill_choice.choices([{"name": key} for key in
                                             ("pdf","repeat","repeat","invalid name")])
        self.assertEqual(self.r.skills, ["pdf"])
        with patch("web_report.shutil.which",return_value="present"), patch("web_report.threading.Thread") as thread:
            self.r.start({**self.data,"skill":"pdf"})
            self.assertEqual(self.r.snapshot()["skill"],"pdf")
            args = thread.call_args.kwargs["args"][0]
            self.assertEqual(run30.parse_args(args[args.index("run"):]).skill,"pdf")
        for names in ([], ["pdf","pdf"]):
            with self.assertRaises(ValueError):
                skill_choice.check("pdf",names)
        skill_choice.check("pdf",["pdf"])
        self.assertEqual(skill_choice.instruction(""),"")

    def test_model_picker_layout(self):
        dashboard.build(self.base, dict(rows=[], summary=dict(grouped={}),
                                        history={}, clients={}))
        page = (self.base / "index.html").read_text("utf8")
        settings = page.split('<div id="settings">', 1)[1].split("</div>", 1)[0]
        self.assertEqual(settings.count("<select"), 4)
        for field in ("family", "model", "effort", "topic"):
            self.assertIn(f'<select id="{field}"', settings)
        advanced = page.split('<details id="advancedSettings">', 1)[1].split("</details>", 1)[0]
        self.assertNotIn('<select id="topic"', advanced)
        self.assertNotIn("__THEME__", page)
        self.assertNotIn("__BIRD__", page)
        self.assertIn("data:image/png;base64,", page)
        self.assertIn('<select id="client"', advanced)
        self.assertIn('<select id="skill"', advanced)
        self.assertNotIn("__SKILLS__",page)
        self.assertNotIn("__MODELS__", page)
        self.assertNotIn("__FAMILIES__", page)
        self.assertNotIn("__PAPERS__", page)

    def test_model_families(self):
        examples = {
            "deepseek-ai/DeepSeek-V4-Pro": "DeepSeek", "MiniMax-M3": "MiniMax",
            "zai-org/GLM-5.1": "GLM", "Qwen3-Coder-Plus": "Qwen",
            "moonshotai/kimi-k2.5": "Kimi", "doubao-seed-code": "豆包",
            "hy3-preview": "混元", "ernie-5": "文心", "xiaomi/mimo-v2-pro": "MiMo",
            "step-3.5-flash": "阶跃星辰", "baichuan2": "百川", "grok-4": "Grok",
            "meta-llama/llama-4": "Llama", "unknown": "其他",
        }
        for key, name in examples.items():
            self.assertEqual(model_catalog.family(key, ""), name)
        self.assertEqual(model_catalog.family("x", "智谱清言"), "GLM")
        for bad in ("../glm", "x/../glm", "/glm", "x//glm", "a/b/c", "-m", "a b"):
            self.assertIsNone(model_catalog.MODEL_ID.fullmatch(bad))
        result = model_catalog.parse("agy", "zai/glm-5-high\tGLM 5 (High)")
        self.assertEqual(result["zai/glm-5"]["options"]["high"], ["zai/glm-5-high", "default"])
        self.assertEqual(result["zai/glm-5"]["family"], "GLM")

    def test_configured_provider(self):
        import os
        path = self.base / "settings.json"
        path.write_text(json.dumps({"env": {
            "ANTHROPIC_BASE_URL": "https://example.invalid",
            "ANTHROPIC_AUTH_TOKEN": "private-credential",
            "ANTHROPIC_MODEL": "MiniMax-M3",
            "ANTHROPIC_DEFAULT_SONNET_MODEL": "deepseek-v4-pro",
        }}))
        with patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.base)}, clear=True):
            models = model_catalog.claude_models()
            self.assertEqual(set(models), {"MiniMax-M3", "deepseek-v4-pro", "default"})
            self.assertNotIn("private-credential", json.dumps(models))
            self.assertNotIn("example.invalid", json.dumps(models))
            with patch("web_report.detect", return_value=["claude"]):
                self.r.refresh({"ticket": self.r.ticket})
                self.assertEqual(self.r.catalog["claude"], models)
                path.write_text("{}")
                self.r.refresh({"ticket": self.r.ticket})
                self.assertNotIn("MiniMax-M3", self.r.catalog["claude"])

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
            self.assertEqual((v["agent"], v["model"], v["effort"]),
                             ("agy", "gemini-4-neon-medium", "default"))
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
