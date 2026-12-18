"""Codex plugin discovery and runtime evidence, without an account or model."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from run30 import a

bench = a.bench


class CodexTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.skills = []
        for name in ("local", "plugin:remote", "plugin:explicit", "disabled"):
            path = self.root / name.split(":")[-1] / "SKILL.md"
            path.parent.mkdir()
            path.write_text(name, "utf8")
            self.skills.append(
                {"name": name, "path": str(path), "enabled": name != "disabled"}
            )
        policy = self.root / "explicit/agents/openai.yaml"
        policy.parent.mkdir()
        policy.write_text("policy:\n  allow_implicit_invocation: false\n", "utf8")

    def stage(self, remaining=None):
        if remaining is None:
            remaining = [dict(s, enabled=False) for s in self.skills]
        with (
            patch.object(bench, "list_skills", side_effect=[self.skills, remaining]),
            patch("subprocess.run"),
        ):
            return a.stage(self.root)

    def test_control_disables_even_explicit_only_skills(self):
        paths = self.stage()
        self.assertEqual(
            paths, {self.root / k / "SKILL.md" for k in ("local", "remote")}
        )
        flags = a.read(self.root / "flags.json")
        self.assertNotIn("skills.config", str(flags["on"]))
        for skill in self.skills:
            self.assertIn(skill["name"], str(flags["off"]))

    def test_control_leak_aborts_before_probe(self):
        with self.assertRaisesRegex(ValueError, "control"):
            self.stage(self.skills)

    def test_incomplete_control_rejected(self):
        with self.assertRaisesRegex(ValueError, "changed"):
            self.stage([])

    def test_plugin_loading_precedes_stable_inventory(self):
        replies = [
            {"id": 1, "result": {}},
            {"method": "notification"},
            {"id": 2, "result": {"marketplaceLoadErrors": []}},
        ]
        for ident, skills in enumerate([self.skills[:1], self.skills, self.skills], 3):
            replies.append(
                {
                    "id": ident,
                    "result": {
                        "data": [
                            {"cwd": str(self.root), "errors": [], "skills": skills}
                        ]
                    },
                }
            )
        with patch("subprocess.Popen") as popen, patch("time.sleep"):
            proc = popen.return_value.__enter__.return_value
            proc.stdout = [json.dumps(r).encode() for r in replies]
            proc.stdin = io.BytesIO()
            self.assertEqual(bench.list_skills(self.root, []), self.skills)
            sent = [json.loads(line) for line in proc.stdin.getvalue().splitlines()]
            self.assertEqual(
                [r["method"] for r in sent],
                ["initialize", "initialized", "plugin/list"] + ["skills/list"] * 3,
            )
            self.assertTrue(all(r["params"]["forceReload"] for r in sent[3:]))
            proc.kill.assert_called_once()

    def test_duplicate_path_rejected(self):
        self.skills.append(self.skills[0])
        with self.assertRaises(ValueError):
            self.stage()

    def test_session_is_checked_against_independent_snapshot(self):
        self.stage()
        thread = "a" * 36
        log = self.root / ".codex/sessions/1/2/3" / (thread + ".jsonl")
        log.parent.mkdir(parents=True)

        def inspect(arm, names):
            text = f"`r0` = `{self.root.as_posix()}`\n" + "".join(
                f"(file: r0/{name}/SKILL.md)\n" for name in names
            )
            log.write_text(
                "\n".join(
                    json.dumps(
                        {
                            "type": "response_item",
                            "payload": {
                                "type": "message",
                                "role": role,
                                "content": [{"text": text}],
                            },
                        }
                    )
                    for role in ("developer", "user")
                ),
                "utf8",
            )
            with patch.object(Path, "home", return_value=self.root):
                return a.inspect_session(
                    self.root, arm, [{"type": "thread.started", "thread_id": thread}]
                )

        self.assertEqual(inspect("on", ["local", "remote"])["count"], 2)
        self.assertEqual(inspect("off", [])["count"], 0)
        for arm, names in [
            ("off", ["remote"]),
            ("on", ["local"]),
            ("on", ["local", "disabled"]),
            ("on", ["local", "remote", "remote"]),
        ]:
            with self.assertRaises(ValueError):
                inspect(arm, names)
        (self.root / "remote/SKILL.md").write_text("changed", "utf8")
        with self.assertRaises(ValueError):
            inspect("on", ["local", "remote"])
