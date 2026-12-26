"""Synthetic offline evidence. No installed client or account needed."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from io import BytesIO

from scripts.health_agy import _parse_agy_db_file, _parse_agy_transcript
from scripts.health_codex import CodexSession, _deserialize_vis, _serialize_vis
from scripts.health_common import actions, norm, result_ok, stamp
from scripts.scan_cache import ScanCache


class PathEvidenceTests(TestCase):
    def test_normalization_respects_source_path_semantics(self):
        self.assertNotEqual(norm("/home/Foo/SKILL.md"), norm("/home/foo/SKILL.md"))
        self.assertEqual(norm(r"\\HOST\Share\中文\SKILL.md"), "//host/share/中文/skill.md")
        self.assertEqual(norm(r"C:\My Repo\SKILL.md"), "c:/my repo/skill.md")

    def test_printing_or_commenting_is_not_execution(self):
        for cmd in [
            "echo 'example: cat /x/SKILL.md'",
            "printf '%s' 'cat /x/SKILL.md'",
            "# cat /x/SKILL.md",
            "git commit -m 'cat /x/SKILL.md'",
            "echo 'open(\"/x/SKILL.md\")'",
            "echo cat /x/SKILL.md",
            "cat > /x/SKILL.md",
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(list(actions(cmd, Path("/home"), "/cwd")), [])
        self.assertFalse(result_ok("Exit code: 0\ncat: /x/SKILL.md: No such file or directory"))

    def test_shell_paths_and_arguments(self):
        for cmd, target in [
            ("cat -- 'The File/SKILL.md'", "/Repo/The File/SKILL.md"),
            ("cat SKILL.md", "/Repo/SKILL.md"),
            ("cat ../X/SKILL.md", "/X/SKILL.md"),
            (r"Get-Content '\\Host\Share X\SKILL.md'", "//host/share x/skill.md"),
        ]:
            self.assertEqual(list(actions(cmd, Path("/home"), "/Repo")), [target])


class CodexEvidenceTests(TestCase):
    def setUp(self):
        self.sink = SimpleNamespace(home=Path("/fake"), events=[], calls=set())
        self.session = CodexSession(self.sink, {"cwd": "/cwd"}, "session")

    def test_catalog_mixed_formats_and_per_path_descriptions(self):
        self.assertTrue(self.session.catalog(
            "### Skill roots\n- `r0` = `/Repo`\n### Available skills\n"
            "- foo: (file: r0/A/SKILL.md)\n- foo: desc (file: r0/B/SKILL.md)\n"
            "- plug:bar [r0]: desc\n- absolute: (file: /user/a b/SKILL.md)\n"
            "- bad: desc (file: r0/../escape/SKILL.md)"
        ))
        vis = _deserialize_vis(json.loads(json.dumps(_serialize_vis(self.session.visibility))))
        self.assertEqual(vis["description_by_path"], {
            "/Repo/A/SKILL.md": False, "/Repo/B/SKILL.md": True,
            "/Repo/bar/SKILL.md": True, "/user/a b/SKILL.md": False,
        })
        self.assertEqual(len(self.session.paths), 4)
        self.assertTrue(self.session.catalog("## Host skills update\n- plug:baz [r0]"))
        self.assertEqual(len(self.session.paths), 5)

    def test_alias_updates_do_not_reassign_existing_files(self):
        self.session.catalog("### Available skills\n- `r0` = `/Repo`\n- one [r0]")
        self.session.catalog("## Host skills update\n- `r0` = `/Other`\n- two [r0]")
        self.assertEqual(set(self.session.visibility["description_by_path"]),
                         {"/Repo/one/SKILL.md", "/Other/two/SKILL.md"})

    def test_user_examples_and_cloud_catalog_do_not_replace_host_catalog(self):
        self.session.catalog("### Available skills\n- a: (file: /A/SKILL.md)")
        self.session.accept(dict(type="response_item", payload=dict(
            type="message", role="user", content="### Available skills\n- b: (file: /B/SKILL.md)")))
        self.session.catalog("## Cloud skills\n### Available skills\n- c: (cloud package: cloud/c)")
        self.assertEqual(list(self.session.visibility["description_by_path"]), ["/A/SKILL.md"])

    def test_explicit_skill_with_path_disambiguates_namesakes(self):
        self.session.accept(dict(type="response_item", payload=dict(
            type="message", role="user", content=[
                {"text": "<skill>\n<name>foo</name>\n<path>/A/SKILL.md</path>\nText\n</skill>"},
                {"text": "<skill>\n<name>foo</name>\n<path>/B/SKILL.md</path>\nText\n</skill>"},
            ])))
        self.assertEqual([event[3] for event in self.sink.events], ["/A/SKILL.md", "/B/SKILL.md"])

    def test_codex_shell_array_and_no_inherited_evidence(self):
        cmd = dict(type="function_call", name="shell", call_id="a",
                   arguments=json.dumps({"command": ["bash", "-lc", "cat /a/SKILL.md"]}))
        out = dict(type="function_call_output", call_id="a", output="Exit code: 0")
        for payload in (cmd, out):
            self.session.accept(dict(type="response_item", payload=payload))
        self.assertEqual(len(self.sink.events), 1)
        self.assertEqual(self.sink.events[0][3], "/a/SKILL.md")
        inherited = CodexSession(self.sink, {
            "parent_thread_id": "parent", "subagent_history_start_ordinal": 3
        }, "child")
        for payload in (cmd, out):
            inherited.accept(dict(type="response_item", payload=payload, ordinal=1))
        self.assertEqual(len(self.sink.events), 1)

    def test_full_snapshot_does_not_inherit_earlier_budget_unit(self):
        for budget in ({"tokens": 800}, {"characters": 8000}):
            self.session.world({"full": True, "state": {
                "host_skills": {"instructionsSent": True, "usage": {"tokens": 23}},
                "cloud_skills": {"allocation": {"totalBudget": budget}},
            }})
        self.assertEqual(self.session.visibility["budget_chars"], 8000)
        self.assertIsNone(self.session.visibility["budget_tokens"])
        self.assertEqual(self.session.visibility["used_tokens"], 23)

    def test_warning_count_and_unknown_count(self):
        for count, phrase in [(1, "1 additional skill was"), (3, "3 additional skills were"), (None, "Some skills were")]:
            message = "Exceeded skills context budget. " + phrase + " not included."
            self.assertTrue(self.session.warning({}, {"message": message}))
            self.assertEqual(self.session.visibility["omitted_count"], count)
        self.assertFalse(self.session.warning({}, {"type": "user_message", "message": message}))

    def test_tool_workdir_and_only_verified_success(self):
        for cid, name, output in [
            ("a", "exec_command", "Exit code: 0"),
            ("b", "exec_command", "Exit code: 1"),
            ("c", "search", "Exit code: 0"),
        ]:
            self.session.accept(dict(type="response_item", payload=dict(
                type="function_call", name=name, call_id=cid,
                arguments=json.dumps({"cmd": "cat foo/SKILL.md", "workdir": "/repo"}))))
            self.session.accept(dict(type="response_item", payload=dict(
                type="function_call_output", call_id=cid, output=output)))
        self.assertEqual(self.sink.events, [("Codex", "session", "", "/repo/foo/SKILL.md", "读取成功")])

    def test_compound_exit_does_not_confirm_a_read(self):
        for i, cmd in enumerate((
            "false && cat /x/SKILL.md || true",
            "cat /x/SKILL.md; true",
            "cat /x/SKILL.md | head -5",
            'tools.exec_command({cmd: "false && cat /x/SKILL.md || true"})',
            'tools.exec_command({cmd: "echo ok || cat /x/SKILL.md"})',
        )):
            self.session.request(dict(type="function_call", arguments={"cmd": cmd}), str(i), "")
            self.session.response({"output": "Exit code: 0"}, str(i), "")
        self.assertEqual([e[-1] for e in self.sink.events], ["读取线索"] * 5)

    def test_simple_sed_and_quoted_parentheses(self):
        for i, cmd in enumerate((
            "sed -n 1,20p /x/SKILL.md",
            "sed -n '1,20p' '/x (one)/SKILL.md'",
            'Get-Content -LiteralPath "C:/x (one)/SKILL.md"',
        )):
            self.session.request(dict(type="function_call", arguments={"cmd": cmd}), str(i), "")
            self.assertIn(str(i), self.session.pending)
            self.session.response({"output": "Exit code: 0"}, str(i), "")
        self.assertEqual([e[-1] for e in self.sink.events], ["读取成功"] * 3)
        self.assertEqual([e[3] for e in self.sink.events],
                         ["/x/SKILL.md", "/x (one)/SKILL.md", "c:/x (one)/skill.md"])
        self.assertEqual(list(actions("sed -i '1,20d' /x/SKILL.md", Path("/fake"), "/cwd")), [])


class AntigravityEvidenceTests(TestCase):
    def transcript(self, *events):
        buf = BytesIO(b"\n".join(json.dumps(e).encode() for e in events))
        path = Path("fake/conv/.system_generated/logs/transcript.jsonl")
        with patch.object(Path, "open", return_value=buf), patch.object(
            Path, "stat", return_value=SimpleNamespace(st_mtime=1750000000)
        ):
            return _parse_agy_transcript(path)

    def test_untrusted_catalog_and_unconfirmed_call(self):
        out = self.transcript(
            {"type": "USER_INPUT", "content": "<skills>\n- foo (/Foo/SKILL.md): desc\n</skills>"},
            {"type": "PLANNER_RESPONSE", "tool_calls": [
                {"name": "read_file", "args": {"Path": "/Foo/SKILL.md"}}]},
        )
        self.assertEqual(out["agy_paths"], [])
        self.assertEqual(out["reads"], [])
        self.assertEqual(out["signals"], ["/Foo/SKILL.md"])

    def test_metadata_catalog_and_paired_results(self):
        timestamp = "2025-04-01T06:00:00Z"
        out = self.transcript(
            {"type": "SYSTEM_MESSAGE", "content": "<skills>\n- foo (/Foo/SKILL.md): desc\n</skills>"},
            {"type": "PLANNER_RESPONSE", "tool_calls": [
                {"name": "read_file", "id": key, "args": {"Path": f"/{key}/SKILL.md"}}
                for key in ["Foo", "Bar"]]},
            {"type": "TOOL_RESPONSE", "tool_call_id": "Bar", "status": "failed"},
            {"type": "TOOL_RESPONSE", "tool_call_id": "Foo", "status": "success", "timestamp": timestamp},
        )
        self.assertEqual(out["agy_paths"], ["/Foo/SKILL.md"])
        self.assertEqual(out["reads"], ["/Foo/SKILL.md"])
        self.assertEqual(out["signals"], [])
        self.assertEqual(out["read_dates"], {"/Foo/SKILL.md": stamp(timestamp)})
        self.assertEqual(out["read_events"], [["/Foo/SKILL.md", stamp(timestamp)]])

    def test_separate_reads_preserve_event_dates_without_file_date_fallback(self):
        out = self.transcript(
            {"type": "PLANNER_RESPONSE", "tool_calls": [
                {"name": "view_file", "id": "a", "args": {"AbsolutePath": "/Foo/SKILL.md"}},
                {"name": "view_file", "id": "b", "args": {"AbsolutePath": "/Foo/SKILL.md"}}]},
            {"type": "TOOL_RESULT", "tool_call_id": "a", "success": True},
            {"type": "TOOL_RESULT", "tool_call_id": "b", "success": True, "timestamp": "2025-08-01T10:00:00Z"},
        )
        day = stamp("2025-08-01T10:00:00Z")
        self.assertEqual(out["read_events"], [["/Foo/SKILL.md", ""], ["/Foo/SKILL.md", day]])
        self.assertEqual(out["first_date"], day)

    def test_active_sqlite_wal_bypasses_cache(self):
        cache = ScanCache(path=Path("fake-cache-ignore.json"))
        path = Path("fake.db")
        info = SimpleNamespace(st_size=9, st_mtime_ns=2)
        cache.put(path, info, {"ok": True})
        with patch.object(Path, "is_file", return_value=True):
            self.assertIsNone(cache.get(path, info))

    def test_nonempty_wal_is_not_read_as_an_immutable_snapshot(self):
        with patch.object(Path, "stat", return_value=SimpleNamespace(st_mtime=1, st_size=900)), \
             patch("sqlite3.connect") as connect:
            outcome = _parse_agy_db_file(Path("fake.db"))
        self.assertTrue(outcome["unsupported"])
        connect.assert_not_called()

    def test_unknown_desktop_format_is_not_a_verified_empty_session(self):
        out = self.transcript({"type": "FUTURE_FORMAT", "skills": []})
        self.assertTrue(out["unsupported"])
