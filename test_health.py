"""Synthetic fixtures only. No CLI launches or user session access."""

import json, unittest, uuid, shutil, sqlite3
from pathlib import Path
import run30
import health
from unittest.mock import patch


def save(p, body):
    p.parent.mkdir(exist_ok=True, parents=True)
    p.write_text(body, "utf8")


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.root=Path.cwd()/("health-test-"+uuid.uuid4().hex)
        self.root.mkdir()
        if self.root.resolve().parent==Path.cwd().resolve():
            self.addCleanup(shutil.rmtree,self.root)
        self.path = self.root / ".agents/skills/demo/SKILL.md"
        save(self.path, "---\nname: demo\ndescription: Personal demo\n---")

    def log(self, name, cwd="daily", success=True, session="day", command=None):
        call = dict(
            type="function_call",
            name="shell_command",
            arguments=json.dumps(
                dict(command=command or 'Get-Content "$HOME/.agents/skills/demo/SKILL.md"')
            ),
            call_id=name,
        )
        out = dict(
            type="function_call_output",
            call_id=name,
            output="Exit code: " + ("0" if success else "1"),
        )
        entries = [
            dict(
                type="session_meta", payload=dict(cwd=cwd, session_id=session, id=name)
            )
        ]
        for item in [call, out]:
            entries.append(
                dict(
                    type="response_item", timestamp="2026-01-01T09:10:11Z", payload=item
                )
            )
        save(
            self.root / ".codex/sessions" / (name + ".jsonl"),
            "\n".join(map(json.dumps, entries)),
        )

    def test_additional_skill_directories(self):
        for folder in (".config/opencode", ".qwen", ".kimi", ".cursor", ".cline", ".roo"):
            save(self.root / folder / "skills/example/SKILL.md", "demo")
        audit = health.Audit(self.root)
        audit.discover()
        self.assertEqual(len(audit.files), 7)

    def test_calls(self):
        self.log("one")
        self.log("two")
        self.log("bad", success=False)
        self.log("test", "C:/ShuMaster/runs/test/on/hvac-control", session="other")
        res = health.Audit(self.root).run()
        self.assertEqual(res["history"]["excluded"], 1)
        row = res["rows"][0]
        self.assertEqual((row["sessions"], row["reads"]), (1, 2))

    def test_mention(self):
        self.log("bad", success=False)
        self.assertEqual(health.Audit(self.root).run()["summary"]["used"], 0)
        self.assertFalse(
            list(
                health.actions(
                    "Get-ChildItem $HOME/.agents/skills/demo/SKILL.md",
                    self.root,
                    "daily",
                )
            )
        )

    def test_no_history_and_copy(self):
        save(self.root / ".codex/skills/demo/SKILL.md", self.path.read_text())
        m = health.Audit(self.root).run()["summary"]
        self.assertEqual(
            [m[k] for k in ("entries", "unique_names", "duplicate_groups", "no_trace")],
            [2, 1, 1, 2],
        )

    def test_writing_skill_files_is_not_usage(self):
        path = self.path.as_posix()
        commands = [
            f"open('{path}', 'w').write('text')",
            f"open('{path}', mode='ab')",
            f"open('{path}', 'x')",
            f"open('{path}', encoding='utf8', mode='w')",
            f"open('{path}', mode=unknown)",
            f"open('{path}', 'r+').write('update')",
            f"Path('{path}').write_text('text')",
        ]
        for i, command in enumerate(commands):
            self.log(f"write-{i}", command=command)
        row, = health.Audit(self.root).run()["rows"]
        self.assertEqual((row["sessions"], row["reads"], row["signals"]), (0, 0, 0))

    def test_skill_backups_and_printed_commands_are_not_reads(self):
        path = self.path.as_posix()
        commands = [
            f"Get-Content '{path}.bak'",
            f"cat '{path}-old'",
            f'Get-Content -LiteralPath "{path} (copy)"',
            f"type('{path}')",
            f'echo "Get-Content {path}"',
            f"Write-Output 'cat {path}'",
            f"print('Get-Content {path}')",
        ]
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual(list(health.actions(command, self.root, self.root)), [])

    def test_read_only_skill_commands_still_count(self):
        path = self.path.as_posix()
        commands = [
            f"open('{path}').read()",
            f"open(r'{self.path}', 'r').read()",
            f"open('{path}', 'rb').read()",
            f"open('{path}', encoding='utf8').read()",
            f"open('{path}', mode='rt', encoding='utf8')",
            f"Path('{path}').read_text('utf8')",
            f"Path(r'{self.path}').read_bytes()",
            f"Get-Content -LiteralPath '{path}' | Out-String",
            f"""tools.exec_command({{cmd: "Get-Content -LiteralPath '{path}'"}})""",
            f'Get-Content("{path}")',
            f"Get-Content {path}; Write-Host done",
            f"cat '{path}'",
            f"type '{path}'",
            f"readFileSync('{path}', 'utf8')",
        ]
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual(list(health.actions(command, self.root, self.root)), [health.norm(path)])

    def test_other_clients(self):
        one = dict(
            sessionId="x",
            message=dict(
                content=[
                    dict(
                        type="tool_use", name="Skill", id="a", input=dict(skill="demo")
                    )
                ]
            ),
        )
        two = dict(
            sessionId="x",
            message=dict(
                content=[dict(type="tool_result", tool_use_id="a", is_error=False)]
            ),
        )
        save(
            self.root / ".claude/projects/z/x.jsonl",
            json.dumps(one) + "\n" + json.dumps(two),
        )
        save(
            self.root / ".gemini/tmp/z/chats/session-x.json",
            json.dumps(
                dict(
                    messages=[
                        dict(
                            toolCalls=[
                                dict(
                                    name="read_file",
                                    status="success",
                                    args=dict(path=str(self.path)),
                                )
                            ]
                        )
                    ]
                )
            ),
        )
        db = self.root / ".gemini/antigravity-cli/conversations/test.db"
        db.parent.mkdir(parents=True)
        c = sqlite3.connect(db)
        c.execute("create table steps(step_type,status,step_payload)")
        c.execute(
            "insert into steps values(132,3,?)",
            (("read_file " + str(self.path)).encode(),),
        )
        c.commit()
        c.close()
        r = health.Audit(self.root).run()["rows"][0]
        self.assertEqual((r["sessions"], r["signals"]), (2, 1))

    def test_catalog_only(self):
        path = self.root / ".codex/plugins/cache/demo/pack/1/skills/special/SKILL.md"
        save(path, "---\nname: special\n---")
        text = (
            "### Available skills\n- `r0` = `"
            + path.parent.parent.as_posix()
            + "`\n- pack:special: (file: r0/special/SKILL.md)"
        )
        msg = dict(
            type="response_item",
            timestamp="2026-01-01",
            payload=dict(type="message", role="developer", content=[dict(text=text)]),
        )
        save(
            self.root / ".codex/sessions/z.jsonl",
            json.dumps(dict(payload=dict(id="xx"))) + "\n" + json.dumps(msg),
        )
        out = health.Audit(self.root).run()["summary"]
        self.assertEqual((out["desktop"], out["used"]), (1, 0))

    def test_no_model(self):
        with (
            patch("sys.argv", ["run30.py", "audit"]),
            patch("health.scan") as scan,
            patch("native.select", side_effect=AssertionError),
            patch("run30.sp.run", side_effect=AssertionError),
        ):
            run30.main()
            scan.assert_called_once()


if __name__ == "__main__":
    unittest.main()
