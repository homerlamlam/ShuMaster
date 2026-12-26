"""Offline regression checks, no account or agent required."""

from pathlib import Path
import unittest
from unittest.mock import patch
import run30
from run30 import native as n


class NativeTests(unittest.TestCase):
    def test_no_cross_agent_lookup(self):
        for agent in ("claude", "gemini"):

            def which(name):
                self.assertEqual(name, agent)
                return agent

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
        old = dict(total=120, usage=[dict(input_tokens=100, output_tokens=20, cached_input_tokens=60)])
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
            dict(type="tool_use", tool_id="a", tool_name="activate_skill", parameters=dict(name="demo")),
            dict(type="tool_result", tool_id="a", status="success"),
        ]
        self.assertEqual(n.tools("gemini", events, "on"), (1, ["demo"], []))
        events.extend([
            dict(type="tool_use", tool_id="b", tool_name="read_file", parameters=dict(file_path="skills/demo/SKILL.md")),
            dict(type="tool_result", tool_id="b", status="success"),
        ])
        self.assertEqual(n.tools("gemini", events, "on"), (2, ["demo"], ["demo"]))
        both = dict(reads="demo", injected="['demo']")
        counts = run30.report30.evidence_counts([both, dict(reads="", injected="['demo']")])
        self.assertEqual(counts, dict(reads=1, activations=2, recorded=2))
        legacy = run30.report30.evidence_counts([dict(reads="demo", injected="", mixed_evidence=True)])
        self.assertEqual(legacy, dict(reads=None, activations=None, recorded=1))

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
