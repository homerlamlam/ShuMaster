"""Offline regression checks, no account or agent required."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run30
from run30 import native as n

# isort: split
import skill_evidence


class CodexReadTests(unittest.TestCase):
    @staticmethod
    def event(command, **kwargs):
        item = {
            "type": "command_execution",
            "command": command,
            "exit_code": 0,
            **kwargs,
        }
        return {"type": "item.completed", "item": item}

    def test_mentions_backups_and_unsuccessful_reads(self):
        for event in [
            self.event("cat /tmp/demo/SKILL.md.bak"),
            self.event("cat '/tmp/demo/SKILL.md'.bak"),
            self.event("echo cat /tmp/demo/SKILL.md"),
            self.event("echo /bin/bash -lc 'cat /tmp/demo/SKILL.md'"),
            self.event("printf '%s' 'cat /tmp/demo/SKILL.md'"),
            self.event("false && cat /tmp/demo/SKILL.md || true"),
            self.event("cat /tmp/demo/SKILL.md", exit_code=1),
            self.event("cat /tmp/demo/SKILL.md", status="failed"),
            self.event(
                "cat /tmp/demo/SKILL.md",
                aggregated_output="cat: /tmp/demo/SKILL.md: Permission denied",
            ),
            self.event('pwsh -Command "Write-Output Get-Content C:/tmp/demo/SKILL.md"'),
        ]:
            with self.subTest(event=event):
                self.assertEqual(skill_evidence.read_paths([event]), [])

    def test_direct_wrapped_and_placeholder_reads(self):
        for command, expected in [
            ("cat /tmp/demo/SKILL.md", "/tmp/demo/SKILL.md"),
            ("/bin/bash -lc 'cat /tmp/demo/SKILL.md'", "/tmp/demo/SKILL.md"),
            ('cat "/tmp/$skill/SKILL.md"', "/tmp/$skill/SKILL.md"),
            (
                r'''"C:\Program Files\PowerShell\7\pwsh.exe" -NoProfile '''
                r'''-Command "Get-Content -Raw 'C:\My Repo\Demo\SKILL.md'"''',
                "C:/My Repo/Demo/SKILL.md",
            ),
            (
                r"""C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe """
                r"""-Command 'Get-Content -LiteralPath "C:\skills\Demo\SKILL.md"'""",
                "C:/skills/Demo/SKILL.md",
            ),
        ]:
            with self.subTest(command=command):
                event = self.event(command)
                self.assertEqual(skill_evidence.read_paths([event, event]), [expected])

    def test_off_arm_rejects_reads_but_not_printed_examples(self):
        def check(command):
            with (
                patch.object(
                    skill_evidence, "session_path", return_value=Path("synthetic")
                ),
                patch.object(
                    skill_evidence, "_context", return_value=("No skills", [])
                ),
            ):
                return skill_evidence.inspect_session(
                    Path("synthetic"),
                    "off",
                    [
                        {"type": "thread.started", "thread_id": "test"},
                        self.event(command),
                    ],
                )

        self.assertEqual(check("echo cat /tmp/demo/SKILL.md")["read_paths"], [])
        for command in (
            "cat /tmp/demo/SKILL.md",
            "cat /tmp/demo/SKILL.md; true",
            "echo hi; cat /tmp/demo/SKILL.md",
        ):
            with self.assertRaisesRegex(ValueError, "control"):
                check(command)

    def test_trial_trace_keeps_failure_flags_not_output(self):
        lines = [
            {"type": "thread.started", "thread_id": "test"},
            self.event("cat /a/SKILL.md", error={"message": "private failure"}),
            self.event("cat /b/SKILL.md", status="failed"),
            self.event(
                "cat /c/SKILL.md",
                aggregated_output="cat: /c/SKILL.md: Permission denied",
            ),
            self.event(
                "cat /d/SKILL.md", status="completed", aggregated_output="private data"
            ),
        ]
        with patch.object(
            Path, "open", return_value=io.StringIO("\n".join(map(json.dumps, lines)))
        ):
            events = run30.a.trial_events(Path("synthetic.jsonl"))
        self.assertNotIn("private", str(events))
        self.assertNotIn("aggregated_output", str(events))
        self.assertEqual(skill_evidence.read_paths(events), ["/d/SKILL.md"])

    def test_compact_and_absolute_inventory_is_verified_even_in_control(self):
        root = Path.cwd().resolve()
        expected = {root / "demo" / "SKILL.md"}
        prefix = (
            "- \x60r0\x60 = \x60" + root.as_posix() + "\x60\n### Available skills\n"
        )

        def inspect(arm, text):
            with (
                patch.object(
                    skill_evidence, "session_path", return_value=Path("synthetic")
                ),
                patch.object(
                    skill_evidence, "frozen_catalog", return_value=(expected, None)
                ),
                patch.object(
                    skill_evidence, "_context", return_value=(prefix + text, [])
                ),
            ):
                return skill_evidence.inspect_session(
                    root, arm, [{"type": "thread.started", "thread_id": "test"}]
                )

        for entry in ["- demo [r0]", "- pack:demo [r0]: details",
                      "- demo: (file: " + root.as_posix() + "/demo/SKILL.md)",
                      "(file: r0/demo/SKILL.md)"]:
            with self.subTest(entry=entry):
                with self.assertRaises(ValueError):
                    inspect("off", entry)
                self.assertEqual(inspect("on", entry)["count"], 1)
        for entry in ["- demo [r1]", "- .. [r0]", "- demo [r0]\n- demo [r0]",
                      "- demo: (file: r0/../demo/SKILL.md)", "- demo [r0] unexpected"]:
            for arm in ("on", "off"):
                with self.subTest(entry=entry, arm=arm), self.assertRaises(ValueError):
                    inspect(arm, entry)

    def test_nested_name_in_example_is_not_another_injection(self):
        text = (
            "<skill>\n<name>real</name>\n<path>/real/SKILL.md</path>"
            "\nExample <name>nested</name></skill>"
        )
        lines = [
            dict(
                type="response_item",
                payload=dict(type="message", role=role, content=[{"text": body}]),
            )
            for role, body in [("developer", "catalog"), ("user", text)]
        ]
        with patch.object(
            Path, "open", return_value=io.StringIO("\n".join(map(json.dumps, lines)))
        ):
            self.assertEqual(skill_evidence._context(Path("synthetic"))[1], ["real"])


class TargetedNativeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(n, "which", side_effect=lambda agent: [agent]))
        self.enterContext(patch.object(n, "config_env", return_value={}))
        self.enterContext(
            patch.object(
                n.platform_utils, "resolve_venv", return_value=self.root / "env"
            )
        )

    def exercise(self, agent, cli):
        runner = n.Native(self.root, agent, "demo", "default", skill="Sheets")
        with patch.object(n.sp, "run", side_effect=cli):
            probes = runner.probes()
            for arm, expected in (("off", []), ("on", ["suite:sheets"])):
                self.assertEqual(probes[arm]["names"], expected)
                (self.root / arm / "task").mkdir()
                run30.a.save(self.root / "preflight" / arm / "task.json",
                             dict(prompt="相同题面", limit=30, prompt_hash="hash"))
                runner.solve(arm, "task")
                ev = run30.a.read(self.root / "evidence" / arm / "task.json")
                self.assertEqual(ev["names"], expected)

    def test_claude_allowlist_is_sent_before_every_prompt(self):
        def cli(cmd, *, cwd, input, **kwargs):
            self.assertEqual(cmd[cmd.index("--input-format") + 1], "stream-json")
            init, *messages = map(json.loads, input.splitlines())
            self.assertEqual(init["request"]["subtype"], "initialize")
            reply = dict(type="control_response", response=dict(
                subtype="success", request_id=init["request_id"],
                response=dict(commands=[dict(name="suite:sheets"), dict(name="other")],
                              account="private")))
            if not messages:
                return n.sp.CompletedProcess(cmd, 0, stdout=json.dumps(reply).encode())
            on = cwd.parent.name == "on"
            allowed = ["suite:sheets"] if on else []
            self.assertEqual(init["request"]["skills"], allowed)
            self.assertEqual("--disable-slash-commands" in cmd, not on)
            tools = cmd[cmd.index("--allowedTools") + 1].split(",")
            self.assertNotIn("Skill", tools)
            self.assertEqual("Skill(suite:sheets)" in tools, on)
            if cwd.name == "task":
                self.assertEqual(messages[0]["message"]["content"], "相同题面")
            else:
                (cwd / "ready.txt").write_text("OK")
            events = [
                reply,
                dict(
                    type="system",
                    subtype="init",
                    session_id=cwd.name,
                    skills=allowed,
                    tools=["Skill"] if on else [],
                ),
                dict(type="assistant", message=dict(model="demo")),
                dict(
                    type="result",
                    subtype="success",
                    usage=dict(input_tokens=5, output_tokens=2),
                ),
            ]
            return n.sp.CompletedProcess(
                cmd, 0, stdout=b"\n".join(json.dumps(e).encode() for e in events)
            )

        self.exercise("claude", cli)
        for log in (self.root / "trace").rglob("*.jsonl"):
            self.assertNotIn("private", log.read_text("utf8"))

    def test_claude_ignoring_filter_is_rejected(self):
        runner = n.Native(self.root, "claude", "demo", "default", skill="demo")
        events = [
            dict(
                type="control_response",
                response=dict(subtype="success", request_id="scope", response={}),
            ),
            dict(
                type="system",
                subtype="init",
                session_id="id",
                skills=["demo", "extra"],
                tools=["Skill"],
            ),
            dict(type="assistant", message=dict(model="demo")),
            dict(
                type="result",
                subtype="success",
                usage=dict(input_tokens=5, output_tokens=2),
            ),
        ]
        result = n.sp.CompletedProcess(
            [], 0, stdout=b"\n".join(json.dumps(e).encode() for e in events)
        )
        with (
            patch.object(n.sp, "run", return_value=result),
            self.assertRaisesRegex(RuntimeError, "isolate"),
        ):
            runner.call("on", self.root, "test", 5, self.root / "log.jsonl")

    def test_gemini_disables_builtins_and_preserves_user_disables(self):
        def cli(cmd, *, cwd, **kwargs):
            settings = run30.a.read(cwd / ".gemini/settings.json")
            on = cwd.parent.name == "on"
            self.assertEqual(settings["skills"]["enabled"], on)
            if cmd[1:] == ["skills", "list", "--all"]:
                listing = "No skills discovered."
                if on:
                    state = (
                        "Disabled" if "disabled" in settings["skills"] else "Enabled"
                    )
                    listing = ("Discovered Agent Skills:\n\nsuite:sheets [Enabled]\n"
                               f"helper [{state}] [Built-in]\nprevious [Disabled]\n")
                return n.sp.CompletedProcess(cmd, 0, stdout=listing.encode())
            if on:
                self.assertEqual(settings["skills"]["disabled"], ["helper", "previous"])
            else:
                self.assertEqual(settings["tools"]["exclude"], ["activate_skill"])
            if cwd.name == "task":
                self.assertEqual(kwargs["input"].decode(), "相同题面")
            else:
                (cwd / "ready.txt").write_text("OK")
            events = [dict(type="init", model="demo", session_id=cwd.name),
                      dict(type="result", status="success",
                           stats=dict(input_tokens=5, output_tokens=2, total_tokens=7))]
            kwargs["stdout"].write(b"\n".join(json.dumps(e).encode() for e in events))
            return n.sp.CompletedProcess(cmd, 0)

        self.exercise("gemini", cli)

    def test_gemini_compares_catalog_and_workspace_again_after_the_turn(self):
        for change in ("catalog", "settings"):
            with self.subTest(change=change):
                runner = n.Native(self.root, "gemini", "demo", "default")
                wd = self.root / "on" / change
                wd.mkdir(parents=True)
                log = self.root / (change + ".jsonl")

                def run(cmd, *, cwd, **kwargs):
                    if cwd.name == "settings":
                        (cwd / ".gemini/settings.json").write_bytes(b"{}")
                    return n.sp.CompletedProcess(cmd, 0)

                listing = [(["demo"], []), (["changed"], [])]
                reason = (
                    "workspace changed" if change == "settings" else "catalog changed"
                )
                with (
                    patch.object(n, "gemini_catalog", side_effect=listing),
                    patch.object(n.sp, "run", side_effect=run) as invoke,
                    self.assertRaisesRegex(RuntimeError, reason),
                ):
                    runner.call("on", wd, "test", 20, log)
                invoke.assert_called_once()

    def test_native_call_preserves_path_timeout_and_gemini_unclassified_tokens(self):
        runner = n.Native(self.root, "gemini", "demo", "default")
        runner.env = {"PATH": "original"}
        wd = self.root / "on" / "task"
        wd.mkdir(parents=True)
        log = self.root / "trial.jsonl"
        events = [
            dict(type="init", model="demo", session_id="s"),
            dict(type="result", status="success", stats=dict(
                input_tokens=5, output_tokens=2, total_tokens=11,
            )),
        ]

        def run(cmd, *, env, stdout, **options):
            paths = env["PATH"].split(n.os.pathsep)
            self.assertEqual(
                Path(paths[0]), n.platform_utils.venv_bin_dir(self.root / "env")
            )
            self.assertEqual(paths[-1], "original")
            self.assertEqual(options["input"], "同一任务".encode())
            self.assertEqual(options["timeout"], 20)
            stdout.write(b"\n".join(json.dumps(e).encode() for e in events))
            return n.sp.CompletedProcess(cmd, 0)

        with (
            patch.object(n, "gemini_catalog", return_value=(["one"], [])),
            patch.object(n.sp, "run", side_effect=run),
        ):
            ev, info = runner.call("on", wd, "同一任务", 20, log)
        self.assertEqual(runner.env, {"PATH": "original"})
        self.assertEqual(ev["names"], ["one"])
        self.assertEqual(info["total"], 11)
        self.assertEqual(info["usage"][0]["unclassified_tokens"], 4)
        self.assertEqual(info["skill_count"], 1)
        self.assertEqual(info["seconds"], round(info["end"] - info["start"], 2))

    def test_stop_or_existing_log_blocks_launch_and_preserves_evidence(self):
        runner = n.Native(self.root, "claude", "demo", "default")
        log = self.root / "trace.jsonl"
        log.write_bytes(b"kept")
        with patch.object(n.sp, "run") as launch:
            with self.assertRaises(FileExistsError):
                runner.call("on", self.root, "task", 1, log)
            with patch.object(
                n, "check_stop", side_effect=RuntimeError("SHU_USER_STOP")
            ):
                with self.assertRaisesRegex(RuntimeError, "SHU_USER_STOP"):
                    runner.call("on", self.root, "task", 1, self.root / "new.jsonl")
        launch.assert_not_called()
        self.assertFalse((self.root / "new.jsonl").exists())
        self.assertEqual(log.read_bytes(), b"kept")

    def test_gemini_leak_aborts_before_model_turn(self):
        result = n.sp.CompletedProcess(
            [], 0, stdout=b"Discovered Agent Skills:\ndemo [Enabled]\nother [Enabled]"
        )
        runner = n.Native(self.root, "gemini", "demo", "default", skill="demo")
        with (
            patch.object(n.sp, "run", return_value=result) as cli,
            self.assertRaisesRegex(RuntimeError, "isolate"),
        ):
            runner.probes()
        self.assertEqual(
            [call.args[0][1:] for call in cli.call_args_list],
            [["skills", "list", "--all"]] * 2,
        )


class NativeTests(unittest.TestCase):
    def test_no_cross_agent_lookup(self):
        for agent in ("claude", "gemini"):

            def which(name, expected=agent):
                self.assertEqual(name, expected)
                return expected

            with (
                patch("shutil.which", which),
                patch.dict(
                    n.os.environ,
                    {"GEMINI_API_KEY": "test", "ANTHROPIC_API_KEY": "test"},
                ),
            ):
                c = n.Native(Path("."), agent, "default", "default")
                self.assertFalse(
                    {"GEMINI_API_KEY", "ANTHROPIC_API_KEY"}.intersection(c.env)
                )
                self.assertNotIn(
                    "--bare", n.arguments(agent, "default", "default", "off")
                )

    def test_agent_selection(self):
        with (
            patch.dict(n.os.environ, {}, clear=True),
            patch("shutil.which", lambda key: key if key == "gemini" else None),
        ):
            self.assertEqual(n.select("auto"), "gemini")
        with (
            patch.dict(n.os.environ, {}, clear=True),
            patch("shutil.which", lambda key: key),
        ):
            with self.assertRaises(RuntimeError):
                n.select("auto")

    def test_claude(self):
        e = [
            dict(
                type="system",
                subtype="init",
                skills=["demo"],
                tools=["Skill"],
                model="sonnet",
                session_id="a",
            ),
            dict(
                type="assistant",
                message=dict(
                    model="claude-sonnet",
                    content=[
                        dict(
                            type="tool_use",
                            name="Skill",
                            id="1",
                            input={"skill": "demo"},
                        )
                    ],
                ),
            ),
            dict(
                type="user",
                message=dict(content=[dict(type="tool_result", tool_use_id="1")]),
            ),
            dict(
                type="result",
                subtype="success",
                usage=dict(
                    input_tokens=4,
                    cache_read_input_tokens=8,
                    cache_creation_input_tokens=5,
                    output_tokens=7,
                ),
            ),
        ]
        ev, u, _ = n.parse("claude", "on", e)
        self.assertEqual(ev["injected"], ["demo"])
        self.assertEqual(u["input_tokens"], 17)
        self.assertEqual(u["cached_input_tokens"], 8)
        for invalid in (dict(cache_creation_input_tokens=-1), dict(input_tokens=True)):
            with self.subTest(invalid=invalid), self.assertRaises(RuntimeError):
                bad = dict(e[-1], usage={**e[-1]["usage"], **invalid})
                n.parse("claude", "on", [*e[:-1], bad])
        failed = dict(
            type="user",
            message=dict(
                content=[dict(type="tool_result", tool_use_id="1", is_error=True)]
            ),
        )
        self.assertEqual(
            n.parse("claude", "on", [*e[:2], failed, e[-1]])[0]["injected"], []
        )
        with self.assertRaises(RuntimeError):
            n.parse("claude", "off", e)
        e[0].update(skills=[], tools=[])
        with self.assertRaises(RuntimeError):
            n.parse("claude", "off", e)
        e[0].pop("skills")
        with self.assertRaises(RuntimeError):
            n.parse("claude", "on", e)

    def test_gemini(self):
        e = [
            dict(type="init", session_id="g", model="auto"),
            dict(
                type="result",
                status="success",
                stats=dict(
                    total_tokens=120,
                    input_tokens=100,
                    output_tokens=8,
                    cached=60,
                    models={"gemini-pro": {"total_tokens": 120}},
                ),
            ),
        ]
        ev, u, _ = n.parse("gemini", "off", e, [])
        self.assertEqual(ev["model"], "gemini-pro")
        self.assertEqual(u["output_tokens"], 8)
        self.assertEqual(u["unclassified_tokens"], 12)
        self.assertEqual(u["total_tokens"], 120)
        metrics = run30.report30.token_metrics(dict(total=120, usage=[u]), False)
        self.assertEqual(metrics["uncached_plus_output"], 48)
        self.assertEqual(metrics["unclassified_tokens"], 12)
        old = dict(
            total=120,
            usage=[dict(input_tokens=100, output_tokens=20, cached_input_tokens=60)],
        )
        legacy = run30.report30.token_metrics(old, False, gemini=True)
        self.assertIsNone(legacy["output_tokens"])
        self.assertIsNone(legacy["uncached_plus_output"])
        self.assertEqual(u["cached_input_tokens"], 60)
        with self.assertRaises(RuntimeError):
            n.parse("gemini", "off", e, ["demo"])
        e[1]["stats"]["models"]["other"] = {"total_tokens": 15}
        with self.assertRaises(RuntimeError):
            n.parse("gemini", "on", e, ["demo"])
        with self.assertRaises(RuntimeError):
            n.arguments("gemini", "default", "high", "off")

    def test_activation_and_file_evidence_are_separate(self):
        events = [
            dict(
                type="tool_use",
                tool_id="a",
                tool_name="activate_skill",
                parameters=dict(name="demo"),
            ),
            dict(type="tool_result", tool_id="a", status="success"),
        ]
        self.assertEqual(n.tools("gemini", events, "on"), (1, ["demo"], []))
        events.extend(
            [
                dict(
                    type="tool_use",
                    tool_id="b",
                    tool_name="read_file",
                    parameters=dict(file_path="skills/demo/SKILL.md"),
                ),
                dict(type="tool_result", tool_id="b", status="success"),
            ]
        )
        self.assertEqual(n.tools("gemini", events, "on"), (2, ["demo"], ["demo"]))
        both = dict(reads="demo", injected="['demo']")
        counts = run30.report30.evidence_counts(
            [both, dict(reads="", injected="['demo']")]
        )
        self.assertEqual(counts, dict(reads=1, activations=2, recorded=2))
        legacy = run30.report30.evidence_counts(
            [dict(reads="demo", injected="", mixed_evidence=True)]
        )
        self.assertEqual(legacy, dict(reads=None, activations=None, recorded=1))

    def test_claude_message_blocks_use_the_same_receipt_order_as_gemini(self):
        use = dict(
            type="tool_use", id="a", name="Read",
            input={"file_path": "skills/demo/SKILL.md"},
        )
        ok = dict(type="tool_result", tool_use_id="a")
        activate = dict(
            type="tool_use", id="b", name="Skill", input={"skill": "demo"}
        )
        activated = dict(type="tool_result", tool_use_id="b")

        def parse(*blocks, arm="on"):
            events = [dict(message={"content": [None, item]}) for item in blocks]
            return n.tools("claude", iter(events), arm)

        self.assertEqual(parse(ok, use), (1, [], []))
        self.assertEqual(parse(use, ok, dict(ok, is_error=True)), (1, [], []))
        self.assertEqual(
            parse(use, use, activate, activated, ok), (2, ["demo"], ["demo"])
        )
        with self.assertRaisesRegex(RuntimeError, "Conflicting tool call"):
            parse(use, dict(activate, id="a"))
        for request in (use, activate):
            with self.subTest(request=request), self.assertRaisesRegex(
                RuntimeError, "control"
            ):
                parse(request, arm="off")

    def test_failed_or_incomplete_events_do_not_prove_skill_access(self):
        call = dict(
            type="tool_use",
            tool_id="t",
            tool_name="activate_skill",
            parameters={"name": "demo"},
        )
        ok = dict(type="tool_result", tool_id="t", status="success")
        for events in (
            [call], [call, dict(ok, status="error")], [call, dict(ok, error="failed")],
            [dict(call, parameters={}), ok], [ok, call],
            [call, ok, dict(ok, status="error")],
        ):
            with self.subTest(events=events):
                self.assertEqual(n.tools("gemini", events, "on"), (1, [], []))
        with self.assertRaises(RuntimeError):
            n.tools("gemini", [call, dict(call, tool_name="noop")], "off")

    def test_shell_mentions_and_backups_do_not_count_as_reads(self):
        ok = dict(type="tool_result", tool_id="t", status="success")
        for command, expected in (
            ("echo skills/demo/SKILL.md", []),
            ("false && cat skills/demo/SKILL.md || true", []),
            ("cat skills/demo/SKILL.md.bak", []),
            ("cat skills/demo/SKILL.md", ["demo"]),
        ):
            call = dict(
                type="tool_use",
                tool_id="t",
                tool_name="run_shell_command",
                parameters={"command": command},
            )
            with self.subTest(command=command):
                self.assertEqual(n.tools("gemini", [call, ok], "on")[2], expected)
        read = dict(
            type="tool_use",
            tool_id="t",
            tool_name="read_file",
            parameters={"file_path": "demo/SKILL.md.bak"},
        )
        self.assertEqual(n.tools("gemini", [read, ok], "on")[2], [])
        read["parameters"] = {"absolute_path": "C:/skills/demo/SKILL.md"}
        self.assertEqual(n.tools("gemini", [read, ok], "on")[2], ["demo"])
        with self.assertRaises(RuntimeError):
            n.tools("gemini", [read], "off")

    def test_old_rollout_windows_paths_are_portable(self):
        ev = dict(read_paths=[r"C:\skills\demo\SKILL.md", "skills/other/SKILL.md.bak"])
        self.assertEqual(run30.report30.read_names(ev, None), "demo")

    def test_absent_cache_and_inconsistent_totals(self):
        events = [
            dict(type="init", session_id="g", model="gemini-pro"),
            dict(
                type="result",
                status="success",
                stats=dict(input_tokens=100, output_tokens=40, total_tokens=170),
            ),
        ]
        _, usage, _ = n.parse("gemini", "on", events, ["demo"])
        self.assertIsNone(usage["cached_input_tokens"])
        missing = run30.report30.token_metrics(
            dict(total=170, usage=[usage]), False, gemini=True
        )
        self.assertIsNone(missing["uncached_plus_output"])
        with self.assertRaises(ValueError):
            run30.report30.token_metrics(
                dict(total=140, usage=[usage]), False, gemini=True
            )

    def test_target_resolution_uses_unambiguous_catalog_identity(self):
        for inventory, target, seen, expected in (
            (["pack:demo"], "Demo", "pack:demo", True),
            (["pack:demo"], "pack:demo", "demo", True),
            (["pack:demo", "other:demo"], "pack:demo", "demo", False),
            (["pack:demo"], "pack:demo", "other:demo", False),
        ):
            row = dict(
                on=dict(reads=seen, injected=""), off=dict(reads="", injected="")
            )
            with self.subTest(target=target, seen=seen):
                run30.report30.assignment(row, target, inventory)
                self.assertEqual(
                    target in run30.report30.skill_records(row["on"]), expected
                )

    def test_codex_directory_key_credits_the_verified_cli_activation(self):
        row = dict(
            on=dict(reads="", injected="['pack:declared']"),
            off=dict(reads="", injected=""),
        )
        run30.report30.assignment(row, "folder", ["folder"], resolved="pack:declared")
        self.assertEqual(run30.report30.skill_records(row["on"]), ["folder"])
        self.assertEqual(row["on"]["injected"], "['pack:declared']")

    def test_report_rejects_missing_exit_bad_count_and_cross_client_evidence(self):
        r = run30.report30
        ev = dict(count=0, names=[], read_paths=[], injected=[], confirmed=[],
                  native_inventory_verified=True, method="init.skills")
        run = dict(
            exit_code=0,
            skill_count=0,
            usage=[dict(input_tokens=1, output_tokens=1, cached_input_tokens=0)],
            model="demo",
            effort="low",
            prompt_hash="h",
            seconds=1,
            start=1,
            end=2,
            total=2,
            commands=1,
        )
        for method, key in [
            ("init.skills", "native_inventory_verified"),
            ("skills list --all before and after", "native_inventory_verified"),
            ("session paths + SHA256", "path_hashes_verified"),
        ]:
            evidence = dict(
                count=0,
                names=[],
                read_paths=[],
                injected=[],
                method=method,
                **{key: True},
            )
            probe = dict(count=0, names=[])
            grade = dict(passed=1, score=1, verifier="v", end=2)
            with (
                self.subTest(method=method),
                patch.object(r, "read", side_effect=[run, evidence, grade] * 2),
                patch.object(r, "verified_cases", return_value=(None, {"id": "pass"})),
            ):
                self.assertEqual(
                    r.collect(Path("synthetic"), "off", "demo", probe)["score"], 100
                )
                with self.assertRaises(ValueError):
                    r.collect(
                        Path("synthetic"), "off", "demo", dict(probe, **{key: False})
                    )
        for attempt, evidence, probe in (
            (dict(run, exit_code=None), ev, ev),
            (run, dict(ev, names=["bad"]), dict(ev, names=["bad"])),
            (run, ev, dict(ev, method="skills list --all before and after")),
            (run, dict(ev, confirmed=""), ev),
            (run, dict(ev, native_inventory_verified="false"), ev),
            (run, ev, dict(ev, injected=["demo"])),
        ):
            with (
                self.subTest(attempt=attempt, evidence=evidence, probe=probe),
                (
                    patch.object(
                        r,
                        "read",
                        side_effect=[
                            attempt,
                            evidence,
                            dict(passed=1, score=1, verifier="v", end=2),
                        ],
                    )
                ),
                patch.object(r, "verified_cases", return_value=(None, {"id": "pass"})),
            ):
                with self.assertRaises(ValueError):
                    r.collect(Path("synthetic"), "off", "demo", probe)

    def test_off_file_read(self):
        with self.assertRaises(RuntimeError):
            n.tools(
                "gemini",
                [
                    dict(
                        type="tool_use",
                        tool_id="id",
                        tool_name="read_file",
                        parameters={"file_path": "skills/demo/SKILL.md"},
                    )
                ],
                "off",
            )

    def test_quota(self):
        with self.assertRaises(RuntimeError):
            n.parse(
                "gemini",
                "off",
                [
                    dict(type="init", model="x", session_id="i"),
                    dict(type="result", status="error"),
                ],
                [],
            )

    def test_manifest(self):
        run30.verify_files()


if __name__ == "__main__":
    unittest.main()
