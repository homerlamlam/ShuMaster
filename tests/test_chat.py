"""Agent conversation flow, read-only reports and native client fixtures."""
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import doctor
import run30

# isort: split
import model_catalog
import papers
import web_report


class RunnerTests(unittest.TestCase):
    def test_check_uses_validated_paper_once_and_no_client_session(self):
        for form in ("screen", "video-screen"):
            args = run30.parse_args(["check", "--agent", "codex", "--form", form])
            with (self.subTest(form=form),
                  patch.object(run30, "parse_args", return_value=args),
                  patch.object(run30, "verify"),
                  patch.object(papers, "read", wraps=papers.read) as read,
                  patch.object(run30.native, "which", return_value=["fixture"]),
                  patch.object(run30.sp, "check_output", return_value="fixture"),
                  patch.object(run30.shutil, "which", return_value="fixture") as lookup,
                  patch.object(run30, "probes", side_effect=AssertionError),
                  patch.dict(os.environ),
                  patch("sys.stdout", new_callable=io.StringIO)):
                run30.main()
                expected = ["git", "uv"] + (
                    ["ffmpeg", "ffprobe"] if form == "video-screen" else []
                )
                self.assertEqual(
                    [call.args[0] for call in lookup.call_args_list], expected
                )
                self.assertCountEqual(
                    (call.args[0] for call in read.call_args_list), papers.PROFILES
                )

    def test_workers(self):
        for agent in doctor.AGENTS:
            for form in papers.PROFILES:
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
            cfg = dict(
                form="hash",
                workers=run30.parse_args(["run", "--form", "screen"]).workers,
            )
            run30.execute(Path.cwd(), None, cfg)
            self.assertCountEqual(
                [call.args[1:] for call in grade.call_args_list],
                [(arm, task) for task in tasks for arm in ("on", "off")],
            )
            export.assert_called_once()


class ChatTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()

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
        page = (dest / "q1.html").read_bytes()
        self.assertIn(b"off result", page)
        self.assertIn(b"on result", page)
        self.assertEqual(page.count(b"&lt;script&gt;"), 4)
        for forbidden in (b"<script>", b"demo.mp4", b"secret"):
            self.assertNotIn(forbidden, page)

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
        self.assertEqual(
            result["zai/glm-5"]["options"]["high"], ["zai/glm-5-high", "default"]
        )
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

    def test_scan_identity_uses_only_explicit_or_unique_environment_signals(self):
        import health
        import platform_utils

        signals = {
            "AGY_CLI": "Antigravity",
            "CLAUDECODE": "Claude Code",
            "GEMINI_CLI": "Gemini CLI",
            "CODEX_THREAD_ID": "Codex",
        }
        mixed = dict.fromkeys(signals, "not-a-client-name")
        cases = [
            ([], {}, "unknown"),
            ([], mixed, "unknown"),
            ([], {"CLAUDECODE": "", "CODEX_THREAD_ID": ""}, "unknown"),
            *[([], {k: "session-value"}, v) for k, v in signals.items()],
            *[
                (["--agent", slug], mixed, label)
                for slug, label in platform_utils.BENCHMARK_CLIENTS.items()
            ],
        ]
        for flags, env, expected in cases:
            with (
                self.subTest(flags=flags, expected=expected),
                patch.dict(os.environ, env, clear=True),
                patch.object(platform_utils, "client_path", side_effect=AssertionError),
                patch.object(
                    health, "scan_report", return_value=(self.base, {})
                ) as run,
            ):
                doctor._scan(*doctor._parse_args(["scan", "--no-cache", *flags]))
                run.assert_called_once_with(
                    workspace=None, use_cache=False, report_agent=expected
                )

    def test_scan_identity_reaches_dashboard_and_saved_inventory(self):
        import health

        for selected in ("Gemini CLI", None):
            with self.subTest(selected=selected):
                expected = selected or "unknown"
                dest = self.base / expected
                fixture = dict(
                    rows=[],
                    history=dict(unresolved_events=0),
                    summary=dict.fromkeys(
                        (
                            "entries", "unique_names", "desktop", "used", "recent",
                            "leads", "no_trace", "usage_unknown",
                        ),
                        0,
                    ),
                )
                rendered = []

                def capture_report(_, data, output=rendered):
                    output.append(data["report_agent"])

                with (
                    patch.object(health, "Audit") as scan,
                    patch.object(
                        health.dashboard, "build", side_effect=capture_report
                    ),
                    patch("sys.stdout", new_callable=io.StringIO) as stdout,
                ):
                    scan.return_value.run.return_value = fixture
                    kwargs = dict(report_agent=selected) if selected else {}
                    _, result = health.scan_report(dest, **kwargs)
                saved = json.loads((dest / "audit.json").read_text("utf8"))
                self.assertEqual(rendered, [expected])
                self.assertEqual(result["report_agent"], expected)
                self.assertEqual(saved["report_agent"], expected)
                self.assertNotIn("Codex snapshot", stdout.getvalue())

    def test_conversation_scan(self):
        import health
        from method.audit_web import sample
        sample(self.base)
        fake = dict(
            summary=dict(entries=4, recent=2),
            headline=[
                dict(
                    kind="recent", count=2, title="近 30 天有 2 个", samples=["a", "b"]
                )
            ],
            visibility=dict(codex=dict(has_snapshot=False)),
            history=dict(errors=0),
        )
        (self.base/"audit.json").write_text(json.dumps(fake))
        with (patch.object(health,"scan_report",return_value=(self.base, fake)),
              patch.object(web_report,"detect",return_value=["codex"]),
              patch("subprocess.Popen",side_effect=AssertionError),
              patch("sys.stdout",new_callable=io.StringIO) as output):
            doctor.main([])
        result = json.loads(output.getvalue().split("CHAT_RESULT=")[1])
        self.assertEqual(result["summary"],fake["summary"])
        self.assertEqual(result["headline"], fake["headline"])
        self.assertEqual(result["visibility"], fake["visibility"])
        self.assertFalse(result["benchmark_started"])
        self.assertEqual(result["installed_clients"],["codex"])
        self.assertIn("closing_menu", "\n".join(result["next_steps"]))
        self.assertNotIn("回复末尾必带", "\n".join(result["next_steps"]))
        menu = result["closing_menu"]
        self.assertEqual(
            menu.split("\n\n"),
            [
                "### 接下来，你想做什么？",
                "**① 优化整理**\\\n检查重复安装、冗余简介和可能闲置的 Skill。",
                "**② 效果跑分**\\\n通过开启和关闭 Skill 的对照实验，"
                "看看它们是否真的提高了交付质量。",
                "**③ 暂时结束**",
                "回复编号，或者直接告诉我你的需求就行。",
            ],
        )
        protocol = (doctor.BASE / "AGENTS.md").read_text(encoding="utf8")
        self.assertIn(menu, protocol)

    def test_doctor_papers_default_vs_all(self):
        with patch.object(doctor, "verify"):
            with patch("sys.stdout", new_callable=io.StringIO) as out_core:
                doctor.main(["papers"])
            core = json.loads(out_core.getvalue().split("CHAT_RESULT=")[1])
            for hidden in ("bank-sci", "trial7", "trial36", "office8"):
                self.assertNotIn(hidden, core)
            quick = core["quick"]
            self.assertEqual(quick["questions"], 23)
            self.assertEqual(quick["answers"], 46)
            self.assertIn("30 题专业卷", quick["scope"])
            self.assertEqual(quick["est_minutes"], 68)
            self.assertEqual(quick["est_tokens_median"], 8220000)
            self.assertTrue(quick["est_source"])

            with patch("sys.stdout", new_callable=io.StringIO) as out_all:
                doctor.main(["papers", "--all"])
            all_papers = json.loads(out_all.getvalue().split("CHAT_RESULT=")[1])
            self.assertIn("bank-sci", all_papers)
            self.assertTrue(all_papers["bank-sci"]["experimental"])
            self.assertIn("trial7", all_papers)

    def test_consent_before_any_model_work(self):
        for mode in ("probe","run","resume"):
            args = [mode,"--agent","codex","--model","demo","--form","screen"]
            with (patch.object(sys,"argv",["run30.py",*args]),
                  patch.object(run30,"probes",side_effect=AssertionError),
                  self.assertRaisesRegex(RuntimeError,"confirmation in chat")):
                run30.main()

    def test_no_web_or_standalone_provider(self):
        with patch("sys.stderr",new_callable=io.StringIO):
            with self.assertRaises(SystemExit):
                doctor.main(["--serve","demo"])
            with self.assertRaises(SystemExit):
                run30.parse_args(["probe","--agent","api.demo","--confirmed"])

    def test_progress_and_stop_by_id(self):
        root = self.base/"runs"/"chat-test"
        root.mkdir(parents=True)
        (root/"frozen.json").write_text(json.dumps(papers.read("screen")))
        with patch.object(doctor,"BASE",self.base), patch.object(doctor,"verify"):
            for action in ("status","stop","status"):
                with patch("sys.stdout",new_callable=io.StringIO) as output:
                    doctor.main([action,"--id","chat-test"])
                result = json.loads(output.getvalue().split("CHAT_RESULT=")[1])
                self.assertEqual(result["expected_answers"],6)
                self.assertFalse(result["complete"])
                self.assertEqual(result["stop_requested"],(root.parent/".stop-chat-test").exists())
            self.assertTrue(result["stop_requested"])

    def test_stop_does_not_create_a_flag_for_a_completed_run(self):
        root = self.base / "runs/done"
        root.mkdir(parents=True)
        with (
            patch.object(doctor, "BASE", self.base),
            patch.object(doctor, "verify"),
            patch.object(web_report, "progress", return_value={"complete": True}),
            patch("sys.stdout", new_callable=io.StringIO) as output,
        ):
            doctor.main(["stop", "--id", "done"])
        self.assertFalse((root.parent / ".stop-done").exists())
        self.assertEqual(output.getvalue().strip(), 'CHAT_RESULT={"complete": true}')

    def test_cli_disable_and_restore_apply_only_after_explicit_flag(self):
        import optimize

        for action, args in (
            ("disable", ["--scan", "previous", "--name", "one"]),
            ("restore", ["--last"]),
        ):
            for apply in (False, True):
                with (
                    self.subTest(action=action, apply=apply),
                    patch.object(doctor, "BASE", self.base),
                    patch.object(doctor, "verify"),
                    patch.object(doctor, "_audit_for_plan", return_value={}) as read,
                    patch.object(
                        optimize, "plan_" + action, return_value={"dry_run": True}
                    ),
                    patch.object(
                        optimize, "apply_" + action, return_value={"dry_run": False}
                    ) as move,
                    patch("sys.stdout", new_callable=io.StringIO) as output,
                ):
                    doctor.main([action, *args, *(["--apply"] if apply else [])])
                    result = json.loads(output.getvalue().removeprefix("CHAT_RESULT="))
                    self.assertEqual(read.call_count, int(action == "disable"))
                    self.assertEqual(result, {"dry_run": not apply})
                    if apply:
                        move.assert_called_once_with(
                            {"dry_run": True}, self.base / "health"
                        )
                    else:
                        move.assert_not_called()

    def test_native_discovery_only_requests_selected_client(self):
        with (
            patch.object(web_report, "detect", return_value=["codex", "agy"]),
            patch.object(
                model_catalog, "discover", return_value={"demo": {}, "default": {}}
            ) as discover,
        ):
            self.assertEqual(web_report.models("codex")["catalog"],{"demo":{}})
            discover.assert_called_once_with("codex")

    def test_models_checks_only_the_requested_executable(self):
        self.assertEqual(doctor.AGENTS, web_report.AGENTS)
        self.assertCountEqual(doctor.AGENTS, run30.EVIDENCE_METHODS)
        with (
            patch.object(
                run30.platform_utils, "client_path", return_value="fixture"
            ) as lookup,
            patch.object(model_catalog, "discover", return_value={"demo": {}}),
        ):
            web_report.models("codex")
        lookup.assert_called_once_with("codex")

    def test_missing_git_only_blocks_codex_in_environment_readiness(self):
        (self.base / "source").mkdir()
        fixtures = {"codex": "fixture"}
        with (
            patch.object(run30.platform_utils, "client_path", side_effect=fixtures.get),
            patch.object(run30.platform_utils, "detect_ecosystem", return_value=[]),
            patch.object(run30.platform_utils, "environment_traces", return_value=[]),
            patch(
                "shutil.which",
                side_effect=lambda tool: None if tool == "git" else "fixture",
            ),
            patch("rollout_runtime.find_python", return_value=None),
        ):
            only_codex = web_report.environment(self.base)["readiness"]
            self.assertFalse(only_codex["text_benchmarks"])
            self.assertEqual(only_codex["missing_for_text"], ["git"])
            fixtures["claude"] = "fixture"
            both = web_report.environment(self.base)["readiness"]
            self.assertTrue(both["text_benchmarks"])
            self.assertTrue(both["media_benchmarks"])
            self.assertEqual(both["missing_for_text"], [])

    def test_doctor_diff_command(self):
        fake = dict(available=True, old_id="s1", new_id="s2", added=[], removed=[])
        with (patch.object(doctor, "verify"),
              patch.object(web_report, "diff", return_value=fake) as diff_fn,
              patch("sys.stdout", new_callable=io.StringIO) as output):
            doctor.main(["diff"])
        result = json.loads(output.getvalue().split("CHAT_RESULT=")[1])
        self.assertEqual(result, fake)
        diff_fn.assert_called_once_with(old_id=None, new_id=None)

    def test_doctor_verify_allows_sparse_checkout(self):
        import hashlib
        core = self.base / "doctor.py"
        core.write_text("# core\n", "utf8")
        digest = hashlib.sha256(core.read_bytes()).hexdigest()
        manifest = {
            "doctor.py": digest,
            "source/demo/environment/file.bin": "0" * 64,
            "research/INTEGRATION.md": "1" * 64,
        }
        (self.base / "manifest.json").write_text(json.dumps(manifest), "utf8")
        with patch.object(doctor, "BASE", self.base):
            doctor.verify(allow_sparse=True)
            with self.assertRaisesRegex(RuntimeError, "sparse"):
                doctor.verify(allow_sparse=False)
            core.write_text("# core\r\n", "utf8")
            with self.assertRaisesRegex(RuntimeError, "CRLF"):
                doctor.verify(allow_sparse=True)

    def test_sparse_checkout_still_validates_present_assets_and_required_paths(self):
        asset = self.base / "source" / "group" / "one.bin"
        asset.parent.mkdir(parents=True)
        asset.write_bytes(b"fixture")
        manifest = self.base / "manifest.json"

        def check(entries):
            manifest.write_text(json.dumps(entries), "utf8")
            doctor.verify(base=self.base, allow_sparse=True)

        name = "source/group/one.bin"
        valid = {name: doctor.sha_file(asset), "source/group/two.bin": "missing"}
        check(valid)
        with self.assertRaisesRegex(RuntimeError, "Changed release file"):
            check({**valid, name: "out-of-date"})
        for key in ("source/../file", "source//file", "/source/file", "source/group"):
            with self.subTest(key=key), self.assertRaisesRegex(
                RuntimeError, "Changed release file"
            ):
                check({key: "missing"})
        with self.assertRaisesRegex(RuntimeError, "Missing release file"):
            check({**valid, "source-tools/one.bin": "missing"})

    def test_nested_release_directories_are_checked_once_across_siblings(self):
        parent = self.base / "scripts"
        entries = {}
        for folder in ("first", "second"):
            path = parent / folder / "check.py"
            path.parent.mkdir(parents=True)
            path.write_bytes(b"# example")
            entries[path.relative_to(self.base).as_posix()] = doctor.sha_file(path)
        (self.base / "manifest.json").write_text(json.dumps(entries), "utf8")
        with patch.object(doctor.os, "lstat", wraps=os.lstat) as observed:
            doctor.verify(base=self.base)
        parents = [Path(c.args[0]) for c in observed.call_args_list]
        self.assertEqual(parents.count(parent), 1)

    def test_doctor_export_safe_command(self):
        import health
        scan = self.base / "health" / "20261222-101010-abcde"
        scan.mkdir(parents=True)
        (scan / "audit.json").write_text("{}", "utf8")
        fake_out = dict(report=scan / "index-safe.html", audit=scan / "audit-safe.json")
        with (
            patch.object(doctor, "BASE", self.base),
            patch.object(doctor, "verify"),
            patch.object(health, "export_sanitized", return_value=fake_out) as exp,
            patch("sys.stdout", new_callable=io.StringIO) as output,
        ):
            doctor.main(["export-safe", "--id", "20261222-101010-abcde"])
        res = json.loads(output.getvalue().split("CHAT_RESULT=")[1])
        self.assertTrue(res["redacted"])
        self.assertEqual(res["safe_report"], str(fake_out["report"]))
        self.assertIn("名称", res.get("share_notice", ""))
        exp.assert_called_once_with(scan)

    def test_export_safe_uses_completion_time_for_same_second_scans(self):
        older = self.base / "health" / "20261222-101010-fffff"
        newer = older.with_name("20261222-101010-00001")
        for i, folder in enumerate((older, newer)):
            folder.mkdir(parents=True)
            marker = folder / "audit.json"
            marker.write_text(json.dumps({"rows": [{"name": f"skill-{i}"}]}), "utf8")
            os.utime(marker, (1_800_000_000 + i, 1_800_000_000 + i))

        def export(*args):
            with (
                patch.object(doctor, "BASE", self.base),
                patch.object(doctor, "verify"),
                patch("sys.stdout", new_callable=io.StringIO) as output,
            ):
                doctor.main(["export-safe", *args])
            return json.loads(output.getvalue().split("CHAT_RESULT=")[1])

        result = export()
        self.assertEqual(result["id"], newer.name)
        shared = json.loads(Path(result["safe_audit"]).read_bytes())
        self.assertEqual(shared["rows"][0]["name"], "skill-1")
        self.assertFalse((older / "index-safe.html").exists())
        self.assertEqual(export("--id", older.name)["id"], older.name)

    def test_explicit_scan_never_falls_back_to_latest_or_a_fresh_scan(self):
        import health

        for scan_id in ("first", "second"):
            run30.a.save(self.base / "health" / scan_id / "audit.json", {"rows": []})
        with (
            patch.object(doctor, "BASE", self.base),
            patch.object(doctor, "verify"),
            patch.object(
                health.Audit, "run", side_effect=AssertionError("unexpected scan")
            ),
            patch("sys.stderr", new_callable=io.StringIO),
            patch("sys.stdout", new_callable=io.StringIO),
        ):
            for args in (
                ["export-safe", "--id", ""],
                ["optimize", "--scan", ""],
                ["disable", "--name", "demo", "--scan", "first", "--id", "second"],
            ):
                with self.subTest(args=args), self.assertRaises(SystemExit):
                    doctor.main(args)
            with patch("sys.stdout", new_callable=io.StringIO) as output:
                doctor.main(["export-safe", "--scan", "first"])
            result = json.loads(output.getvalue().split("CHAT_RESULT=")[1])
        self.assertEqual(result["id"], "first")
        self.assertFalse((self.base / "health/second/index-safe.html").exists())

    def test_linked_scan_is_never_an_export_target(self):
        import health

        base = self.base / "health"
        base.mkdir()
        outside = self.base / "other"
        run30.a.save(outside / "audit.json", {"rows": []})
        alias = base / "alias"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(outside), str(alias))
        else:
            alias.symlink_to(outside, target_is_directory=True)
        self.assertEqual(health.completed_scans(base), [])
        with (
            patch.object(doctor, "BASE", self.base),
            patch.object(doctor, "verify"),
            patch("sys.stderr", new_callable=io.StringIO),
            patch("sys.stdout", new_callable=io.StringIO),
        ):
            for args in ([], ["--id", "alias"]):
                with self.subTest(args=args), self.assertRaises(SystemExit):
                    doctor.main(["export-safe", *args])
        self.assertFalse((outside / "index-safe.html").exists())

    def test_progress_reports_in_progress_and_spent_tokens(self):
        root = self.base / "runs" / "rich-status"
        (root / "runs/on").mkdir(parents=True)
        (root / "trace/off").mkdir(parents=True)
        (root / "frozen.json").write_text(json.dumps(papers.read("screen")), "utf8")
        (root / "config.json").write_text(json.dumps({"workers": 2}), "utf8")
        (root / "runs/on/sales-pivot-analysis.json").write_text(
            json.dumps({"total": 1200, "seconds": 30.0, "start": 100.0}), "utf8"
        )
        (root / "trace/off/3d-scan-calc.jsonl").write_text("{}", "utf8")
        with patch.object(doctor, "BASE", self.base), patch.object(doctor, "verify"):
            with patch("sys.stdout", new_callable=io.StringIO) as output:
                doctor.main(["status", "--id", "rich-status"])
        res = json.loads(output.getvalue().split("CHAT_RESULT=")[1])
        self.assertEqual(res["completed_answers"], 1)
        self.assertEqual(res["spent_tokens"], 1200)
        self.assertEqual(res["in_progress"], ["off/3d-scan-calc"])
        self.assertIsNotNone(res["elapsed_seconds"])
        self.assertEqual(res["estimated_remaining_seconds"], 75.0)

    def test_per_form_media_dependency_check(self):
        for non_media in (
            "screen",
            "sheets",
            "office",
            "code",
            "finance",
            "science",
            "design",
            "energy",
            "operations",
        ):
            self.assertFalse(papers.needs_media(non_media), non_media)
        for media in (
            "quick",
            "pro",
            "video-screen",
            "video-quick",
            "video-pro",
            "video-all",
            "all",
        ):
            self.assertTrue(papers.needs_media(media), media)

    def test_export_report_emits_share_card_and_next_steps(self):
        root = self.base / "demo-run"
        report = root / "report"
        report.mkdir(parents=True)
        (root / "frozen.json").write_text(json.dumps({"chosen": []}), "utf8")
        (report / "index.html").write_text("<html></html>", "utf8")
        (report / "pairs.csv").write_text("task\n", "utf8")
        (report / "results.json").write_text(json.dumps({
            "summary": {
                "off": {"continuous": 60.0, "total": 1000},
                "on": {"continuous": 75.0, "total": 1200},
                "continuous": {"delta": 15.0},
                "with_grading": 42.0,
            }
        }), "utf8")
        cfg = dict(form="h", profile="screen", provider="codex", model="demo-model")

        def fake_share(cmd, check=True):
            (report / "share.png").write_bytes(b"PNG")

        with (
            patch("run30.sha", return_value="h"),
            patch("run30.report30.build"),
            patch("run30.report30.local_review"),
            patch("run30.sp.run", side_effect=fake_share),
            patch("sys.stdout", new_callable=io.StringIO) as output,
        ):
            run30.export_report(root, cfg, python=sys.executable)
        res = json.loads(output.getvalue().split("CHAT_RESULT=")[1])
        self.assertEqual(res["share_card"], str(report / "share.png"))
        self.assertEqual(res["required_outputs"], ["share_card"])
        self.assertTrue(any("一图流" in s for s in res["next_steps"]))

    def test_progress_completed_exposes_share_card(self):
        root = self.base / "runs" / "done-run"
        report = root / "report"
        report.mkdir(parents=True)
        (root / "frozen.json").write_text(json.dumps(papers.read("screen")), "utf8")
        (report / "index.html").write_text("<html></html>", "utf8")
        (report / "share.png").write_bytes(b"PNG")
        (report / "results.json").write_text(json.dumps({
            "summary": {
                "off": {"continuous": 60.0, "total": 1000},
                "on": {"continuous": 75.0, "total": 1200},
                "continuous": {"delta": 15.0},
            },
            "rows": [],
        }), "utf8")
        with (
            patch.object(doctor, "BASE", self.base),
            patch.object(doctor, "verify"),
            patch.object(web_report.run_history, "entry", return_value=(
                dict(count=3, status="已完成", on=75.0, off=60.0, tokens=2200), []
            )),
            patch("sys.stdout", new_callable=io.StringIO) as output,
        ):
            doctor.main(["status", "--id", "done-run"])
        res = json.loads(output.getvalue().split("CHAT_RESULT=")[1])
        self.assertTrue(res["complete"])
        self.assertEqual(res["share_card"], str(report / "share.png"))
        self.assertEqual(res["required_outputs"], ["share_card"])
