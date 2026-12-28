"""Only synthetic data. No login, subprocess or private Skill files."""

import json
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from run30 import antigravity as ag
from run30 import execute, report30


class TestAgy(unittest.TestCase):
    def events(self):
        return [
            dict(event="init", conversation_id="a", init=dict(model="m")),
            dict(
                event="step_update",
                step_update=dict(
                    conversation_id="a",
                    step_type="tool",
                    state="DONE",
                    tool_name="read_file",
                    tool_info=dict(parameters=dict(Path="C:/x/demo/SKILL.md")),
                ),
            ),
            dict(
                event="result",
                result=dict(
                    num_turns=1,
                    status="SUCCESS",
                    conversation_id="a",
                    usage=dict(
                        input_tokens=100,
                        output_tokens=15,
                        thinking_tokens=13,
                        cache_read_tokens=50,
                        total_tokens=115,
                    ),
                    response='["demo"]',
                ),
            ),
        ]

    def parse(self, arm="on", model="m"):
        return ag.parse(
            b"\n".join(json.dumps(e).encode() for e in self.events()), model, arm
        )

    def test_usage(self):
        ev, u, calls, text = self.parse()
        self.assertEqual(ev["confirmed"], ["demo"])
        self.assertEqual(u["input_tokens"] + u["output_tokens"], 115)
        self.assertEqual(u["cached_input_tokens"], 50)
        self.assertEqual(ag.inventory(text), ["demo"])

    def test_invalid_turn_counts_are_not_a_single_success(self):
        for count in (True, 1.0, "1", None, 0, 2):
            events = self.events()
            events[-1]["result"]["num_turns"] = count
            raw = b"\n".join(json.dumps(e).encode() for e in events)
            with self.subTest(count=count), self.assertRaises(RuntimeError):
                ag.parse(raw, "m", "on")

    def test_first_usage_and_distinct_file_aliases_survive_repeated_steps(self):
        events = self.events()
        step = events[1]["step_update"]
        step["usage"] = {"input_tokens": 8}
        step["tool_info"]["parameters"] = {"AbsolutePath": "demo/SKILL.md"}
        events.insert(2, dict(step_update=dict(
            step, usage={"input_tokens": 13}, tool_name="view_file",
            tool_info={"parameters": {"file_path": "other/SKILL.md"}},
        )))
        events.insert(3, dict(step_update=dict(step, state="RUNNING")))
        raw = b"\n".join(json.dumps(e).encode() for e in events)
        ev, _, calls, _ = ag.parse(raw, "m", "on")
        self.assertEqual(ev["confirmed"], ["demo", "other"])
        self.assertEqual(ev["first_input"], 8)
        self.assertEqual(len(calls), 2)

    def test_mixed_conversation_or_unconfirmed_initialization_is_rejected(self):
        for case in ("missing", "duplicate", "different"):
            events = self.events()
            if case == "missing":
                events.pop(0)
            elif case == "duplicate":
                events.insert(0, events[0])
            else:
                events[1]["step_update"]["conversation_id"] = "other"
            raw = b"\n".join(json.dumps(e).encode() for e in events)
            with self.subTest(case=case), self.assertRaises(RuntimeError):
                ag.parse(raw, "m", "on")

    def test_activation_alone_is_not_a_file_read(self):
        events = self.events()
        events[1]["step_update"].update(
            tool_name="activate_skill", tool_info=dict(parameters={"name": "demo"})
        )
        raw = b"\n".join(json.dumps(e).encode() for e in events)
        ev = ag.parse(raw, "m", "on")[0]
        self.assertEqual(ev["confirmed"], [])
        self.assertEqual(ev["injected"], ["demo"])
        with self.assertRaises(RuntimeError):
            ag.parse(raw, "m", "off")

    def test_failed_pending_and_backup_access(self):
        for state, path in (
            ("RUNNING", "demo/SKILL.md"),
            ("ERROR", "demo/SKILL.md"),
            ("DONE", "demo/SKILL.md.bak"),
        ):
            data = self.events()
            data[1]["step_update"].update(
                state=state, tool_info=dict(parameters=dict(Path=path))
            )
            raw = b"\n".join(json.dumps(e).encode() for e in data)
            with self.subTest(state=state):
                self.assertEqual(ag.parse(raw, "m", "on")[0]["confirmed"], [])
                if state != "DONE":
                    with self.assertRaises(RuntimeError):
                        ag.parse(raw, "m", "off")

    def test_cache_and_totals(self):
        u = dict(
            input_tokens=16993,
            output_tokens=578,
            thinking_tokens=385,
            cache_read_tokens=24393,
            total_tokens=17571,
        )
        run = dict(usage=[ag.usage(u)], total=17571)
        metrics = report30.token_metrics(run, True)
        self.assertIsNone(metrics["uncached_plus_output"])
        self.assertEqual(metrics["cached_input_tokens"], 24393)
        for bad in [
            dict(cache_read_tokens=-1),
            dict(input_tokens=True),
            dict(total_tokens=17572),
            dict(output_tokens=578.0),
            dict(thinking_tokens=-1),
        ]:
            with self.assertRaisesRegex(RuntimeError, "Invalid agy usage"):
                ag.usage({**u, **bad})
        del u["cache_read_tokens"]
        self.assertIsNone(ag.usage(u)["cached_input_tokens"])
        self.assertEqual(
            report30.token_metrics(dict(total=115, usage=[self.parse()[1]]), False)[
                "uncached_plus_output"
            ],
            65,
        )

    def test_denied_success_not_scoreable(self):
        for source in ("result", "step"):
            events = self.events()
            if source == "result":
                events[-1]["result"]["denied_actions"] = [{"action": "command"}]
            else:
                step = events[1]["step_update"]
                step["state"] = "ERROR"
                step["tool_info"]["error"] = {
                    "message": "permission check failed for unsandboxed command"
                }
            with self.assertRaisesRegex(RuntimeError, "permission denied"):
                ag.parse(b"\n".join(json.dumps(e).encode() for e in events), "m", "on")

    def test_no_next_trial_or_grade_after_denial(self):
        with (
            patch("run30.sha", return_value="test-form"),
            patch("run30.a.read", return_value={"chosen": ["a", "b"]}),
            patch("run30.trial", side_effect=RuntimeError("permission denied")) as t,
            patch("run30.grade30.grade") as g,
        ):
            with self.assertRaisesRegex(RuntimeError, "permission denied"):
                execute(Path.cwd(), None, {"workers": 1, "form":"test-form"})
            self.assertEqual(t.call_count, 1)
            g.assert_not_called()

    def test_mismatch(self):
        with self.assertRaises(RuntimeError):
            self.parse(model="other")
        with self.assertRaises(RuntimeError):
            self.parse("off")

    def test_model_effort_suffix_accepted(self):
        events = self.events()
        events[0]["init"]["model"] = "gemini-4-neon-medium"
        raw = b"\n".join(json.dumps(e).encode() for e in events)
        ev, _, _, _ = ag.parse(raw, "gemini-4-neon", "on", "medium")
        self.assertEqual(ev["model"], "gemini-4-neon-medium")
        with self.assertRaises(RuntimeError):
            ag.parse(raw, "gemini-4-neon", "on", "high")

    def test_inventory(self):
        for bad in ("nul", "con.txt", "COM1", "Lpt9", "aux.md", "PRN", "COM¹"):
            with self.subTest(name=bad):
                self.assertFalse(ag.safe(bad))
        self.assertTrue(ag.safe("console"))
        for value in ['["../file"]', '["demo","demo"]', "not an array", '["NUL"]']:
            with self.assertRaises(RuntimeError):
                ag.inventory(value)

    def test_masks(self):
        d = Path.cwd() / ("agy-test-" + uuid.uuid4().hex)
        d.mkdir()
        try:
            ag.masks(d, ["demo"], True)
            p = d / ".agents/skills/demo/SKILL.md"
            self.assertIn("disable-model-invocation: true", p.read_text())
            p.write_text("changed")
            with self.assertRaises(RuntimeError):
                ag.masks(d, ["demo"])
        finally:
            (d / ".agents/skills/demo/SKILL.md").unlink(missing_ok=True)
            for folder in (
                d / ".agents/skills/demo",
                d / ".agents/skills",
                d / ".agents",
                d,
            ):
                if folder.exists():
                    folder.rmdir()

    def test_on_arm_allows_skill_reads_and_off_arm_denies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            skill_dir = root / ".agents/skills"
            skill_dir.mkdir(parents=True)
            builtin_dir = root / ".gemini/antigravity/builtin/skills"
            builtin_dir.mkdir(parents=True)
            plugin_skill_dir = root / ".gemini/config/plugins/my-plugin/skills"
            (plugin_skill_dir / "plug-skill").mkdir(parents=True)
            (plugin_skill_dir / "plug-skill/SKILL.md").write_text(
                "---\nname: plug-skill\ndescription: x\n---\n", "utf8"
            )
            real_target = root / "external_skill"
            real_target.mkdir()
            (real_target / "SKILL.md").write_text(
                "---\nname: ext\ndescription: x\n---\n", "utf8"
            )
            with patch("pathlib.Path.home", return_value=root):
                rules = ag.allow_skill_reads()
                self.assertIn(f"read_file({skill_dir.as_posix()})", rules)
                self.assertIn(f"read_file({skill_dir.as_posix()}/*)", rules)
                self.assertIn(f"read_file({builtin_dir.as_posix()})", rules)
                self.assertIn(f"read_file({plugin_skill_dir.as_posix()})", rules)
                self.assertIn("plug-skill", ag.local_names())
                self.assertFalse(any("external_skill" in r for r in rules))

                # Capture settings passed to subprocess.run for both ON and OFF arms
                captured = {}

                def fake_run(cmd, **kwargs):
                    idx = cmd.index("--settings")
                    captured["settings"] = json.loads(cmd[idx + 1])
                    raise RuntimeError("stop-before-exec")

                runner = ag.Antigravity.__new__(ag.Antigravity)
                runner.root = root / "run"
                runner.agent = "agy"
                runner.model = "gemini-4-neon-medium"
                runner.effort = "default"
                runner.exe = ["agy"]
                runner.env = {}
                runner.blocked = ["demo"]
                runner.local = {"demo"}
                runner.catalog = {"on": ["demo"], "off": []}

                with patch("antigravity.sp.run", side_effect=fake_run):
                    wd_on = runner.root / "on/t1"
                    wd_on.mkdir(parents=True)
                    with self.assertRaisesRegex(RuntimeError, "stop-before-exec"):
                        runner.call(
                            "on", wd_on, "hi", 10, runner.root / "trace/on/t1.jsonl"
                        )
                    on_allow = captured["settings"]["permissions"]["allow"]
                    self.assertIn("command(python solve.py)", on_allow)
                    self.assertIn(f"read_file({skill_dir.as_posix()})", on_allow)
                    self.assertNotIn("deny", captured["settings"]["permissions"])

                    wd_off = runner.root / "off/t1"
                    wd_off.mkdir(parents=True)
                    with self.assertRaisesRegex(RuntimeError, "stop-before-exec"):
                        runner.call(
                            "off", wd_off, "hi", 10, runner.root / "trace/off/t1.jsonl"
                        )
                    off_perms = captured["settings"]["permissions"]
                    self.assertEqual(off_perms["allow"], ["command(python solve.py)"])
                    self.assertIn(
                        f"read_file({skill_dir.as_posix()})", off_perms["deny"]
                    )

    def targeted_runner(self, skill="Demo"):
        home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch("pathlib.Path.home", return_value=home))
        self.enterContext(patch.object(ag, "which", return_value=["agy"]))
        self.enterContext(patch.object(ag, "config_env", return_value={}))
        self.enterContext(
            patch.object(ag.platform_utils, "resolve_venv", return_value=home / "env")
        )
        for folder in (home / ".agents/skills/demo", home / ".agents/skills/other",
                       home / ".gemini/config/plugins/suite/skills/plugin-skill"):
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text("synthetic", "utf8")
        return ag.Antigravity(home / "run", "agy", "m", "default", skill=skill)

    def test_targeted_probes_and_tasks_mask_and_restrict_other_skills(self):
        runner = self.targeted_runner()
        skills = runner.root.parent / ".agents/skills"

        def fake_run(cmd, *, cwd, stdout, **kwargs):
            on = cwd.parent.name == "on"
            self.assertEqual(kwargs["stdin"], ag.sp.DEVNULL)
            self.assertEqual(kwargs["timeout"], 25 if cwd.name == "task" else 165)
            masked = {
                p.parent.name for p in (cwd / ".agents/skills").glob("*/SKILL.md")
            }
            expected = ag.BUILTINS | {"other", "plugin-skill"}
            self.assertEqual(masked, expected if on else expected | {"demo"})
            permissions = json.loads(cmd[cmd.index("--settings") + 1])["permissions"]
            allowed = [f"command({ag.COMMAND})"]
            if on:
                allowed += ag._read_rules([skills / "demo"])
                self.assertIn(
                    f"read_file({skills.as_posix()}/other/*)", permissions["deny"]
                )
            else:
                self.assertIn(f"read_file({skills.as_posix()}/*)", permissions["deny"])
            self.assertEqual(permissions["allow"], allowed)
            self.assertEqual("--disable-slash-commands" in cmd, not on)
            events = self.events()
            events[1]["step_update"].update(
                tool_name="run_command",
                tool_info=dict(parameters={"CommandLine": ag.COMMAND}),
                usage=dict(input_tokens=80 if on else 60),
            )
            if (cwd / "input.txt").exists():
                (cwd / "solve.py").touch()
                (cwd / "ready.txt").write_text(
                    (cwd / "input.txt").read_text()[::-1], "utf8"
                )
                events[-1]["result"]["response"] = '["demo"]' if on else '[]'
            stdout.write(b"\n".join(json.dumps(e).encode() for e in events))
            return SimpleNamespace(returncode=0)

        with patch.object(ag.sp, "run", side_effect=fake_run) as run:
            probes = runner.probes()
            for arm, names in (("on", ["demo"]), ("off", [])):
                self.assertEqual(probes[arm]["names"], names)
                wd = runner.root / arm / "task"
                wd.mkdir()
                ev, info = runner.call(
                    arm, wd, "question", 10, runner.root / "trace" / arm / "task.jsonl"
                )
                self.assertEqual(ev["names"], names)
                self.assertEqual(info["total"], 115)
                self.assertEqual(info["commands"], 1)
                self.assertEqual(info["skill_count"], len(names))
                self.assertEqual(info["seconds"], round(info["end"] - info["start"], 2))
            (skills / "other/SKILL.md").unlink()
            with self.assertRaisesRegex(RuntimeError, "folders changed"):
                runner.call(
                    "on",
                    runner.root / "on/fresh",
                    "question",
                    10,
                    runner.root / "fresh.jsonl",
                )
            self.assertEqual(run.call_count, 4)

    def test_targeted_probe_rejects_extra_or_wrong_skill(self):
        runner = self.targeted_runner()
        for names in (["demo", "other"], ["other"]):
            with self.subTest(names=names), patch.object(
                runner, "call", return_value=(dict(names=names, count=len(names)), {})
            ) as call:
                with self.assertRaisesRegex(RuntimeError, "isolate"):
                    runner.probes()
                call.assert_called_once()

    def test_unknown_target_stops_before_probes(self):
        runner = self.targeted_runner("missing")
        with (
            patch.object(runner, "call") as call,
            self.assertRaisesRegex(ValueError, "unavailable"),
        ):
            runner.probes()
        call.assert_not_called()


if __name__ == "__main__":
    unittest.main()
