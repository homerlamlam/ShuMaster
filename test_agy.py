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


if __name__ == "__main__":
    unittest.main()
