"""Synthetic offline evidence. No installed client or account needed."""

import json
from datetime import datetime
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from scripts.health_agy import _parse_agy_db_file, _parse_agy_transcript
from scripts.health_codex import (
    CodexSession,
    _deserialize_vis,
    _parse_codex_file,
    _serialize_vis,
)
from scripts.health_common import actions, norm, result_ok, stamp
from scripts.scan_cache import ScanCache


class PathEvidenceTests(TestCase):
    def test_windows_extended_paths_and_unc_are_idempotent(self):
        for source, expected in [
            (r"\\?\unc\SERVER\Folder\Foo\SKILL.md", "//server/folder/foo/skill.md"),
            (r"\\?\D:\Case\A\SKILL.md", "d:/case/a/skill.md"),
            ("//Server//Share/../Share/File", "//server/share/../share/file"),
        ]:
            with self.subTest(source=source):
                self.assertEqual(norm(source), expected)
                self.assertEqual(norm(norm(source)), expected)

    def test_output_body_cannot_create_or_override_exit_status(self):
        self.assertFalse(result_ok("Output:\nExamples: Exit code: 0"))
        self.assertTrue(
            result_ok(
                "Exit code: 0\nOutput:\n---\nname: troubleshoot\n"
                "description: Resolve permission denied and exit code: 1\n---"
            )
        )
        self.assertFalse(result_ok("Exit code: 0\nGet-Content: Access is denied"))
        self.assertFalse(
            result_ok("Script completed\nProcess exited with code 1\nExit code: 0")
        )

    def test_date_uses_local_calendar_for_equivalent_instants(self):
        instant = datetime.fromisoformat("2026-11-01T00:05:00+14:00")
        self.assertEqual(
            stamp("2026-10-31T10:05:00Z"), instant.astimezone().date().isoformat()
        )
        self.assertEqual(
            stamp("2026-11-01T00:05:00+14:00"), stamp("2026-10-31T10:05:00Z")
        )
        self.assertEqual(stamp("not-a-date"), "")

    def test_normalization_respects_source_path_semantics(self):
        self.assertNotEqual(norm("/home/Foo/SKILL.md"), norm("/home/foo/SKILL.md"))
        self.assertEqual(
            norm(r"\\HOST\Share\中文\SKILL.md"), "//host/share/中文/skill.md"
        )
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
            "cat --help /x/SKILL.md",
            "cat --version /x/SKILL.md",
            "cat '-n' /x/SKILL.md.bak",
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(list(actions(cmd, Path("/home"), "/cwd")), [])
        self.assertFalse(
            result_ok("Exit code: 0\ncat: /x/SKILL.md: No such file or directory")
        )

    def test_spaced_path_requires_argument_boundaries(self):
        expected = "/home/Two Words/demo/SKILL.md"
        home = Path("/home/Two Words")
        for reader in ("cat", "sed -n 1,20p", "Get-Content"):
            with self.subTest(reader=reader):
                quoted = list(actions(f'{reader} "{expected}"', home, "/cwd"))
                self.assertEqual(quoted, [expected])
                unquoted = list(actions(f"{reader} {expected}", home, "/cwd"))
                self.assertNotIn(expected, unquoted)
                via_home = list(actions(f"{reader} ~/demo/SKILL.md", home, "/cwd"))
                self.assertEqual(via_home, [expected])

    def test_shell_paths_and_arguments(self):
        for cmd, target in [
            ("cat -- 'The File/SKILL.md'", "/Repo/The File/SKILL.md"),
            ("cat SKILL.md", "/Repo/SKILL.md"),
            ("cat ../X/SKILL.md", "/X/SKILL.md"),
            (r"Get-Content '\\Host\Share X\SKILL.md'", "//host/share x/skill.md"),
        ]:
            self.assertEqual(list(actions(cmd, Path("/home"), "/Repo")), [target])


class CodexEvidenceTests(TestCase):
    def rollout(self, *events):
        buf = BytesIO(b"\n".join(json.dumps(e).encode() for e in events))
        with patch.object(Path, "open", return_value=buf):
            return _parse_codex_file(Path("fake.jsonl"), Path("/home"))

    def test_unknown_header_does_not_count_as_an_empty_session(self):
        self.assertTrue(self.rollout({"type": "future", "payload": {}})["unsupported"])

    def test_header_timestamp_fallback_and_zero_call_id(self):
        when = "2026-10-30T11:00:00Z"
        rec = self.rollout(
            dict(type="session_meta", timestamp=when, payload={"id": "s"}),
            dict(
                type="response_item",
                timestamp=when,
                payload=dict(
                    type="function_call",
                    call_id=0,
                    name="exec_command",
                    arguments={"cmd": "cat /x/SKILL.md"},
                ),
            ),
            dict(
                type="response_item",
                payload=dict(
                    type="function_call_output", call_id=0, output="Exit code: 0"
                ),
            ),
        )
        self.assertEqual(rec["day"], stamp(when))
        self.assertEqual(rec["event_ids"], [0])
        self.assertEqual(rec["events"][0][2], stamp(when))

    def test_replay_with_final_status_replaces_unknown_response(self):
        cmd = dict(
            type="response_item",
            payload=dict(
                type="function_call",
                call_id="c",
                name="exec_command",
                arguments={"cmd": "cat /x/SKILL.md"},
            ),
        )

        def answer(out):
            return dict(
                type="response_item",
                payload=dict(type="function_call_output", call_id="c", output=out),
            )

        rec = self.rollout(
            dict(type="session_meta", payload={"id": "s"}),
            cmd,
            answer("unknown"),
            cmd,
            answer("Exit code: 0"),
        )
        self.assertEqual(rec["event_ids"], ["c"])
        self.assertEqual([e[4] for e in rec["events"]], ["读取成功"])

    def test_late_world_state_does_not_redate_a_catalog(self):
        self.session.accept(
            dict(
                type="response_item",
                timestamp="2026-03-01T02:00:00Z",
                payload=dict(
                    type="message",
                    role="developer",
                    content="### Available skills\n- a: (file: /A/SKILL.md)",
                ),
            )
        )
        before = self.session.visibility["timestamp"]
        self.session.accept(
            dict(
                type="world_state",
                timestamp="2026-06-01T02:00:00Z",
                payload=dict(
                    full=True, state=dict(host_skills=dict(instructionsSent=True))
                ),
            )
        )
        self.assertEqual(self.session.visibility["timestamp"], before)

    def test_embedded_skill_examples_in_injected_content_are_not_extra_reads(self):
        text = (
            "<skill><name>a</name><path>/a/SKILL.md</path>\n"
            "Example: <skill><name>b</name><path>/b/SKILL.md</path></skill>\n</skill>"
        )
        self.session.accept(
            dict(
                type="response_item",
                payload=dict(type="message", role="user", content=[dict(text=text)]),
            )
        )
        self.assertEqual([event[3] for event in self.sink.events], ["/a/SKILL.md"])

    def test_unanswered_calls_are_leads_and_repeated_call_ids_are_deduplicated(self):
        def call(cid, path):
            return dict(
                type="response_item",
                payload=dict(
                    type="function_call",
                    call_id=cid,
                    name="exec_command",
                    arguments={"cmd": f"cat /{path}/SKILL.md"},
                ),
            )

        answer = dict(
            type="response_item",
            payload=dict(
                type="function_call_output", call_id="q", output="Exit code: 0"
            ),
        )
        explicit = dict(
            type="response_item",
            payload=dict(
                type="message",
                role="user",
                content="<skill><name>ex</name><path>/ex/SKILL.md</path>body</skill>",
            ),
        )
        out = self.rollout(
            dict(type="session_meta", payload={"id": "s"}),
            call("q", "foo"),
            answer,
            call("q", "foo"),
            answer,
            explicit,
            call("p", "bar"),
        )
        self.assertEqual(
            [e[4] for e in out["events"]], ["读取成功", "显式注入", "读取线索"]
        )
        self.assertEqual(out["event_ids"], ["q", None, "p"])

    def test_explicit_failure_overrides_output_and_structured_exit_is_valid(self):
        for cid, kwargs in [
            ("x", {"status": "failed", "output": "Exit code: 0"}),
            ("y", {"output": {"exit_code": 0, "output": "name: skill"}}),
            ("z", {"output": {"exit_code": 2, "output": "Exit code: 0"}}),
        ]:
            self.session.request(
                dict(type="function_call", arguments={"cmd": f"cat /{cid}/SKILL.md"}),
                cid,
                "",
            )
            self.session.response(kwargs, cid, "")
        self.assertEqual(
            self.sink.events, [("Codex", "session", "", "/y/SKILL.md", "读取成功")]
        )

    def test_a_quoted_description_is_not_an_executed_command(self):
        for cmd in [
            'echo \'python -c "open(\\"/x/SKILL.md\\")"\'',
            "printf '%s' 'cmd: \"cat /x/SKILL.md\"'",
            'echo "foo; cat /x/SKILL.md"',
            "cat '/x/SKILL.md'.bak",
            "cat '/x/SKILL.md'-old",
        ]:
            with self.subTest(cmd=cmd):
                self.assertEqual(list(actions(cmd, Path("/home"), "/Repo")), [])

    def test_simple_multi_file_cat_preserves_each_target(self):
        cmd = "cat /A/SKILL.md '/Folder B/SKILL.md'"
        self.session.request(
            dict(type="function_call", arguments={"cmd": cmd}), "a", ""
        )
        self.session.response({"output": "Exit code: 0"}, "a", "")
        self.assertCountEqual(
            [(ev[3], ev[4]) for ev in self.sink.events],
            [("/A/SKILL.md", "读取成功"), ("/Folder B/SKILL.md", "读取成功")],
        )

    def test_offset_aware_catalog_ordering_and_non_catalog_developer_text(self):
        def emit(time, text):
            self.session.accept(
                dict(
                    type="response_item",
                    timestamp=time,
                    payload=dict(type="message", role="developer", content=text),
                )
            )

        emit(
            "2026-03-11T01:00:00+11:00",
            "### Available skills\n- a: (file: /A/SKILL.md)",
        )
        first = self.session.visibility["timestamp"]
        emit("2026-03-10T15:00:00Z", "### Available skills\n- b: (file: /B/SKILL.md)")
        self.assertGreater(self.session.visibility["timestamp"], first)
        emit("2026-03-10T15:01:00Z", "Explain the Available skills section.")
        self.assertEqual(
            list(self.session.visibility["description_by_path"]), ["/B/SKILL.md"]
        )

    def test_mixed_catalog_scopes_do_not_share_aliases(self):
        self.session.catalog(
            "## Host skills\n### Skill roots\n- \x60r0\x60 = \x60/Host\x60\n"
            "### Available skills\n- a [r0]\n"
            "## Executor skills\n### Skill roots\n- \x60r0\x60 = \x60/Exec\x60\n"
            "### Available skills\n- b [r0]"
        )
        self.assertEqual(
            list(self.session.visibility["description_by_path"]), ["/Host/a/SKILL.md"]
        )

    def test_duplicate_catalog_spelling_is_one_path(self):
        self.session.catalog(
            "### Available skills\n- one: (file: /repo/one/SKILL.md)\n"
            "- one: (file: /repo/./one/SKILL.md)"
        )
        self.assertEqual(len(self.session.paths), 1)

    def setUp(self):
        self.sink = SimpleNamespace(home=Path("/fake"), events=[], calls=set())
        self.session = CodexSession(self.sink, {"cwd": "/cwd"}, "session")

    def test_catalog_mixed_formats_and_per_path_descriptions(self):
        self.assertTrue(
            self.session.catalog(
                "### Skill roots\n- `r0` = `/Repo`\n### Available skills\n"
                "- foo: (file: r0/A/SKILL.md)\n- foo: desc (file: r0/B/SKILL.md)\n"
                "- plug:bar [r0]: desc\n- absolute: (file: /user/a b/SKILL.md)\n"
                "- bad: desc (file: r0/../escape/SKILL.md)"
            )
        )
        vis = _deserialize_vis(
            json.loads(json.dumps(_serialize_vis(self.session.visibility)))
        )
        self.assertEqual(
            vis["description_by_path"],
            {
                "/Repo/A/SKILL.md": False,
                "/Repo/B/SKILL.md": True,
                "/Repo/bar/SKILL.md": True,
                "/user/a b/SKILL.md": False,
            },
        )
        self.assertEqual(len(self.session.paths), 4)
        self.assertTrue(self.session.catalog("## Host skills update\n- plug:baz [r0]"))
        self.assertEqual(len(self.session.paths), 5)

    def test_alias_updates_do_not_reassign_existing_files(self):
        self.session.catalog("### Available skills\n- `r0` = `/Repo`\n- one [r0]")
        self.session.catalog("## Host skills update\n- `r0` = `/Other`\n- two [r0]")
        self.assertEqual(
            set(self.session.visibility["description_by_path"]),
            {"/Repo/one/SKILL.md", "/Other/two/SKILL.md"},
        )

    def test_user_examples_and_cloud_catalog_do_not_replace_host_catalog(self):
        self.session.catalog("### Available skills\n- a: (file: /A/SKILL.md)")
        self.session.accept(
            dict(
                type="response_item",
                payload=dict(
                    type="message",
                    role="user",
                    content="### Available skills\n- b: (file: /B/SKILL.md)",
                ),
            )
        )
        self.session.catalog(
            "## Cloud skills\n### Available skills\n- c: (cloud package: cloud/c)"
        )
        self.assertEqual(
            list(self.session.visibility["description_by_path"]), ["/A/SKILL.md"]
        )

    def test_explicit_skill_with_path_disambiguates_namesakes(self):
        self.session.accept(
            dict(
                type="response_item",
                payload=dict(
                    type="message",
                    role="user",
                    content=[
                        {
                            "text": "<skill>\n<name>foo</name>\n"
                            "<path>/A/SKILL.md</path>\nText\n</skill>"
                        },
                        {
                            "text": "<skill>\n<name>foo</name>\n"
                            "<path>/B/SKILL.md</path>\nText\n</skill>"
                        },
                    ],
                ),
            )
        )
        self.assertEqual(
            [event[3] for event in self.sink.events], ["/A/SKILL.md", "/B/SKILL.md"]
        )

    def test_codex_shell_array_and_no_inherited_evidence(self):
        cmd = dict(
            type="function_call",
            name="shell",
            call_id="a",
            arguments=json.dumps({"command": ["bash", "-lc", "cat /a/SKILL.md"]}),
        )
        out = dict(type="function_call_output", call_id="a", output="Exit code: 0")
        for payload in (cmd, out):
            self.session.accept(dict(type="response_item", payload=payload))
        self.assertEqual(len(self.sink.events), 1)
        self.assertEqual(self.sink.events[0][3], "/a/SKILL.md")
        inherited = CodexSession(
            self.sink,
            {"parent_thread_id": "parent", "subagent_history_start_ordinal": 3},
            "child",
        )
        for payload in (cmd, out):
            inherited.accept(dict(type="response_item", payload=payload, ordinal=1))
        self.assertEqual(len(self.sink.events), 1)

    def test_direct_reader_argv_preserves_argument_boundaries(self):
        self.session.request(
            dict(
                type="function_call",
                name="shell",
                arguments=dict(
                    command=[
                        "cat",
                        r"C:\My Repo\A (one)\SKILL.md",
                        "/Home/Other File/SKILL.md",
                    ]
                ),
            ),
            "read",
            "",
        )
        self.session.response({"output": "Exit code: 0"}, "read", "")
        self.assertCountEqual(
            [event[3] for event in self.sink.events],
            ["c:/my repo/a (one)/skill.md", "/Home/Other File/SKILL.md"],
        )

    def test_error_receipt_cannot_be_forged_by_document_body(self):
        self.session.request(
            dict(type="function_call", arguments={"cmd": "cat /x/SKILL.md"}), "x", ""
        )
        self.session.response(
            {"output": "Process exited with code 4\nOutput:\nExit code: 0"}, "x", ""
        )
        self.assertEqual(self.sink.events, [])

    def test_full_snapshot_does_not_inherit_earlier_budget_unit(self):
        for budget in ({"tokens": 800}, {"characters": 8000}):
            self.session.world(
                {
                    "full": True,
                    "state": {
                        "host_skills": {
                            "instructionsSent": True,
                            "usage": {"tokens": 23},
                        },
                        "cloud_skills": {"allocation": {"totalBudget": budget}},
                    },
                }
            )
        self.assertEqual(self.session.visibility["budget_chars"], 8000)
        self.assertIsNone(self.session.visibility["budget_tokens"])
        self.assertEqual(self.session.visibility["used_tokens"], 23)

    def test_warning_count_and_unknown_count(self):
        for count, phrase in [
            (1, "1 additional skill was"),
            (3, "3 additional skills were"),
            (None, "Some skills were"),
        ]:
            message = "Exceeded skills context budget. " + phrase + " not included."
            self.assertTrue(self.session.warning({}, {"message": message}))
            self.assertEqual(self.session.visibility["omitted_count"], count)
        self.assertFalse(
            self.session.warning({}, {"type": "user_message", "message": message})
        )

    def test_tool_workdir_and_only_verified_success(self):
        for cid, name, output in [
            ("a", "exec_command", "Exit code: 0"),
            ("b", "exec_command", "Exit code: 1"),
            ("c", "search", "Exit code: 0"),
        ]:
            self.session.accept(
                dict(
                    type="response_item",
                    payload=dict(
                        type="function_call",
                        name=name,
                        call_id=cid,
                        arguments=json.dumps(
                            {"cmd": "cat foo/SKILL.md", "workdir": "/repo"}
                        ),
                    ),
                )
            )
            self.session.accept(
                dict(
                    type="response_item",
                    payload=dict(
                        type="function_call_output", call_id=cid, output=output
                    ),
                )
            )
        self.assertEqual(
            self.sink.events,
            [("Codex", "session", "", "/repo/foo/SKILL.md", "读取成功")],
        )

    def test_compound_exit_does_not_confirm_a_read(self):
        for i, cmd in enumerate(
            (
                "false && cat /x/SKILL.md || true",
                "cat /x/SKILL.md; true",
                "cat /x/SKILL.md | head -5",
                'tools.exec_command({cmd: "false && cat /x/SKILL.md || true"})',
                'tools.exec_command({cmd: "echo ok || cat /x/SKILL.md"})',
            )
        ):
            self.session.request(
                dict(type="function_call", arguments={"cmd": cmd}), str(i), ""
            )
            self.session.response({"output": "Exit code: 0"}, str(i), "")
        self.assertEqual([e[-1] for e in self.sink.events], ["读取线索"] * 5)

    def test_simple_sed_and_quoted_parentheses(self):
        for i, cmd in enumerate(
            (
                "sed -n 1,20p /x/SKILL.md",
                "sed -n '1,20p' '/x (one)/SKILL.md'",
                'Get-Content -LiteralPath "C:/x (one)/SKILL.md"',
            )
        ):
            self.session.request(
                dict(type="function_call", arguments={"cmd": cmd}), str(i), ""
            )
            self.assertIn(str(i), self.session.pending)
            self.session.response({"output": "Exit code: 0"}, str(i), "")
        self.assertEqual([e[-1] for e in self.sink.events], ["读取成功"] * 3)
        self.assertEqual(
            [e[3] for e in self.sink.events],
            ["/x/SKILL.md", "/x (one)/SKILL.md", "c:/x (one)/skill.md"],
        )
        self.assertEqual(
            list(actions("sed -i '1,20d' /x/SKILL.md", Path("/fake"), "/cwd")), []
        )


class AntigravityEvidenceTests(TestCase):
    def test_duplicate_call_replays_count_once(self):
        request = {
            "type": "PLANNER_RESPONSE",
            "tool_calls": [
                {"name": "read_file", "id": "a", "args": {"Path": "/Foo/SKILL.md"}}
            ],
        }
        answer = {"type": "TOOL_RESULT", "tool_call_id": "a", "status": "success"}
        out = self.transcript(request, answer, request, answer, request)
        self.assertEqual(out["read_events"], [["/Foo/SKILL.md", ""]])
        self.assertEqual(out["signals"], [])

    def test_unreadable_tool_arguments_downgrade_coverage(self):
        out = self.transcript(
            {
                "type": "PLANNER_RESPONSE",
                "tool_calls": [
                    {"name": "read_file", "args": "{not json}"},
                    {"name": "view_file", "args": {"unknown": "path"}},
                ],
            }
        )
        self.assertEqual(out["errors"], 2)
        self.assertEqual(out["read_events"], [])

    def test_numeric_zero_call_id_and_failed_structured_response(self):
        out = self.transcript(
            {
                "type": "PLANNER_RESPONSE",
                "tool_calls": [
                    {"name": "read_file", "id": i, "args": {"Path": f"/{i}/SKILL.md"}}
                    for i in (0, 1)
                ],
            },
            {"type": "TOOL_RESULT", "tool_call_id": 0, "status": "success"},
            {
                "type": "TOOL_RESULT",
                "tool_call_id": 1,
                "status": "success",
                "isError": True,
            },
        )
        self.assertEqual(out["read_events"], [["/0/SKILL.md", ""]])
        self.assertEqual(out["signals"], [])

    def test_windows_catalog_parentheses_and_alias_duplicates(self):
        out = self.transcript(
            {
                "type": "SYSTEM_MESSAGE",
                "content": "<skills>\n- A (C:/Users/X (Test)/a/SKILL.md): desc\n"
                "- A (c:\\Users\\X (Test)\\a\\SKILL.md): desc\n</skills>",
            }
        )
        self.assertEqual(
            [norm(s) for s in out["agy_paths"]], ["c:/users/x (test)/a/skill.md"]
        )

    def transcript(self, *events):
        buf = BytesIO(b"\n".join(json.dumps(e).encode() for e in events))
        path = Path("fake/conv/.system_generated/logs/transcript.jsonl")
        with (
            patch.object(Path, "open", return_value=buf),
            patch.object(
                Path, "stat", return_value=SimpleNamespace(st_mtime=1750000000)
            ),
        ):
            return _parse_agy_transcript(path)

    def test_untrusted_catalog_and_unconfirmed_call(self):
        out = self.transcript(
            {
                "type": "USER_INPUT",
                "content": "<skills>\n- foo (/Foo/SKILL.md): desc\n</skills>",
            },
            {
                "type": "PLANNER_RESPONSE",
                "tool_calls": [
                    {"name": "read_file", "args": {"Path": "/Foo/SKILL.md"}}
                ],
            },
        )
        self.assertEqual(out["agy_paths"], [])
        self.assertEqual(out["reads"], [])
        self.assertEqual(out["signals"], ["/Foo/SKILL.md"])

    def test_metadata_catalog_and_paired_results(self):
        timestamp = "2025-04-01T06:00:00Z"
        out = self.transcript(
            {
                "type": "SYSTEM_MESSAGE",
                "content": "<skills>\n- foo (/Foo/SKILL.md): desc\n</skills>",
            },
            {
                "type": "PLANNER_RESPONSE",
                "tool_calls": [
                    {
                        "name": "read_file",
                        "id": key,
                        "args": {"Path": f"/{key}/SKILL.md"},
                    }
                    for key in ["Foo", "Bar"]
                ],
            },
            {"type": "TOOL_RESPONSE", "tool_call_id": "Bar", "status": "failed"},
            {
                "type": "TOOL_RESPONSE",
                "tool_call_id": "Foo",
                "status": "success",
                "timestamp": timestamp,
            },
        )
        self.assertEqual(out["agy_paths"], ["/Foo/SKILL.md"])
        self.assertEqual(out["reads"], ["/Foo/SKILL.md"])
        self.assertEqual(out["signals"], [])
        self.assertEqual(out["read_dates"], {"/Foo/SKILL.md": stamp(timestamp)})
        self.assertEqual(out["read_events"], [["/Foo/SKILL.md", stamp(timestamp)]])

    def test_separate_reads_preserve_event_dates_without_file_date_fallback(self):
        out = self.transcript(
            {
                "type": "PLANNER_RESPONSE",
                "tool_calls": [
                    {
                        "name": "view_file",
                        "id": "a",
                        "args": {"AbsolutePath": "/Foo/SKILL.md"},
                    },
                    {
                        "name": "view_file",
                        "id": "b",
                        "args": {"AbsolutePath": "/Foo/SKILL.md"},
                    },
                ],
            },
            {"type": "TOOL_RESULT", "tool_call_id": "a", "success": True},
            {
                "type": "TOOL_RESULT",
                "tool_call_id": "b",
                "success": True,
                "timestamp": "2025-08-01T10:00:00Z",
            },
        )
        day = stamp("2025-08-01T10:00:00Z")
        self.assertEqual(
            out["read_events"], [["/Foo/SKILL.md", ""], ["/Foo/SKILL.md", day]]
        )
        self.assertEqual(out["first_date"], day)

    def test_active_sqlite_wal_bypasses_cache(self):
        cache = ScanCache(path=Path("fake-cache-ignore.json"))
        path = Path("fake.db")
        info = SimpleNamespace(st_size=9, st_mtime_ns=2)
        cache.put(path, info, {"ok": True})
        with patch.object(Path, "is_file", return_value=True):
            self.assertIsNone(cache.get(path, info))

    def test_nonempty_wal_is_not_read_as_an_immutable_snapshot(self):
        with (
            patch.object(
                Path, "stat", return_value=SimpleNamespace(st_mtime=1, st_size=900)
            ),
            patch("sqlite3.connect") as connect,
        ):
            outcome = _parse_agy_db_file(Path("fake.db"))
        self.assertTrue(outcome["unsupported"])
        connect.assert_not_called()

    def test_unknown_desktop_format_is_not_a_verified_empty_session(self):
        out = self.transcript({"type": "FUTURE_FORMAT", "skills": []})
        self.assertTrue(out["unsupported"])
