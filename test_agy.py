"""Only synthetic data. No login, subprocess or private Skill files."""

import json
import uuid
import unittest
from pathlib import Path
from run30 import antigravity as ag, report30, execute
from unittest.mock import patch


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
        for state, path in (("RUNNING", "demo/SKILL.md"), ("ERROR", "demo/SKILL.md"), ("DONE", "demo/SKILL.md.bak")):
            data = self.events()
            data[1]["step_update"].update(state=state, tool_info=dict(parameters=dict(Path=path)))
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
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            skill_dir = root / ".agents/skills"
            skill_dir.mkdir(parents=True)
            builtin_dir = root / ".gemini/antigravity/builtin/skills"
            builtin_dir.mkdir(parents=True)
            plugin_skill_dir = root / ".gemini/config/plugins/my-plugin/skills"
            (plugin_skill_dir / "plug-skill").mkdir(parents=True)
            (plugin_skill_dir / "plug-skill/SKILL.md").write_text("---\nname: plug-skill\ndescription: x\n---\n", "utf8")
            real_target = root / "external_skill"
            real_target.mkdir()
            (real_target / "SKILL.md").write_text("---\nname: ext\ndescription: x\n---\n", "utf8")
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
                        runner.call("on", wd_on, "hi", 10, runner.root / "trace/on/t1.jsonl")
                    on_allow = captured["settings"]["permissions"]["allow"]
                    self.assertIn("command(python solve.py)", on_allow)
                    self.assertIn(f"read_file({skill_dir.as_posix()})", on_allow)
                    self.assertNotIn("deny", captured["settings"]["permissions"])

                    wd_off = runner.root / "off/t1"
                    wd_off.mkdir(parents=True)
                    with self.assertRaisesRegex(RuntimeError, "stop-before-exec"):
                        runner.call("off", wd_off, "hi", 10, runner.root / "trace/off/t1.jsonl")
                    off_perms = captured["settings"]["permissions"]
                    self.assertEqual(off_perms["allow"], ["command(python solve.py)"])
                    self.assertIn(f"read_file({skill_dir.as_posix()})", off_perms["deny"])


if __name__ == "__main__":
    unittest.main()
