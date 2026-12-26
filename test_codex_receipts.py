"""Synthetic Codex shell wrappers, structured receipts and scope boundaries."""

import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

import run30  # noqa: F401  Register local scripts on sys.path.

# isort: split
import health
from codex_receipts import wrapped_targets
from health_codex import _parse_codex_file
from health_common import stamp


def doc(name):
    return (
        f"---\nname: {name}\ndescription: Account for {name} "
        + "in a synthetic metadata example. " * 6
        + "\n---\nPrivate fixture contents\n"
    )


def completed(body):
    return "Script completed\nWall time: 0.3 seconds\nOutput:\n" + body


def wrapped(cmd):
    return (
        "const r = await tools.exec_command("
        + json.dumps({"cmd": cmd}, ensure_ascii=False)
        + ");\ntext(r);"
    )


class CodexReceiptTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "模拟 Home"
        self.sessions = self.home / ".codex/sessions"
        self.sessions.mkdir(parents=True)
        self.a = self.make_skill("alpha")
        self.b = self.make_skill("beta")
        self.old = (dt.date.today() - dt.timedelta(days=4)).isoformat() + "T12:30:00Z"
        self.now = (dt.date.today() - dt.timedelta(days=1)).isoformat() + "T12:30:00Z"

    def make_skill(self, name):
        p = self.home / ".agents/skills" / name / "SKILL.md"
        p.parent.mkdir(parents=True)
        p.write_text(doc(name), encoding="utf-8")
        return p.as_posix()

    def log(self, command, output, thread="one", *, header=True, **opts):
        records = [
            dict(
                type="session_meta",
                timestamp=self.old,
                payload=dict(id=thread, session_id="one", cwd=str(self.home)),
            ),
            dict(
                type="response_item",
                timestamp=self.old,
                payload=dict(
                    type="custom_tool_call", name="exec", input=command, call_id=0
                ),
            ),
            dict(
                type="response_item",
                timestamp=self.now,
                payload=dict(
                    type="custom_tool_call_output", output=output, call_id=0, **opts
                ),
            ),
        ]
        p = self.sessions / (thread + ".jsonl")
        p.write_text("\n".join(map(json.dumps, records[0 if header else 1 :])), "utf8")
        return p

    def check(self, expected):
        a = health.Audit(self.home).run()
        self.assertEqual(a["history"]["errors"], 0)
        actual = {r["name"]: r["reads"] for r in a["rows"] if r["reads"]}
        self.assertEqual(actual, expected)
        self.assertFalse(any("_receipt_prefix" in r for r in a["rows"]))
        return a

    def test_js_shell_success_needs_a_corresponding_returned_document(self):
        cmd = wrapped(f'Get-Content -Encoding UTF8 -LiteralPath "{self.a}"')
        result = json.dumps(
            {"exit_code": 0, "output": "x" * 3000 + "\n" + doc("alpha")}
        )
        path = self.log(cmd, completed(result))
        rec = _parse_codex_file(path, self.home)
        self.assertNotIn("Private fixture contents", json.dumps(rec))
        self.assertNotIn("synthetic metadata", json.dumps(rec))
        report = self.check({"alpha": 1})
        row = next(r for r in report["rows"] if r["reads"])
        self.assertEqual(row["last"], stamp(self.now))
        self.assertEqual(row["recent"], 1)
        self.assertEqual(row["evidence"], {"Codex · 读取成功": 1})

    def test_multiple_files_only_match_returned_documents(self):
        cmd = wrapped(f"Get-Content -Raw '{self.a}', '{self.b}'")
        self.log(cmd, completed(doc("beta")))
        self.check({"beta": 1})
        self.log(cmd, completed(doc("beta") + doc("alpha")))
        self.check({"alpha": 1, "beta": 1})

    def test_wrapped_cat_reads_each_returned_file(self):
        cmd = wrapped(f"""cat -- '{self.a}' "{self.b}" """)
        self.log(cmd, completed(doc("alpha") + doc("beta")))
        self.check({"alpha": 1, "beta": 1})
        self.log(cmd, completed(doc("beta")))
        self.check({"beta": 1})

    def test_wrapped_cat_keeps_posix_arguments_and_ignores_comments(self):
        expected = {"/tmp/A/SKILL.md", "/tmp/a/SKILL.md"}
        for quote in ('"', "'", "\x60"):
            raw = "cat /tmp/A/SKILL.md /tmp/a/SKILL.md # /tmp/b/SKILL.md"
            cmd = "await tools.exec_command({cmd: " + quote + raw + quote + "})"
            self.assertEqual(wrapped_targets(cmd, self.home, "."), expected)

    def test_wrapped_cat_must_not_credit_failed_or_unread_operands(self):
        cmd = wrapped(f"cat '{self.a}' '{self.b}'")
        result = dict(exit_code=1, output=doc("alpha") + doc("beta"))
        self.log(cmd, completed(json.dumps(result)))
        self.check({})
        for raw in (
            f"cat '{self.a}' '{self.b}'.bak",
            f"cat '{self.a}' # '{self.b}'",
            f"cat '{self.a}' && echo '{self.b}'",
        ):
            self.log(wrapped(raw), completed(doc("beta")))
            self.check({})

    def test_wrapped_cat_ambiguous_prefix_never_credits_first_operand(self):
        Path(self.b).write_text(doc("alpha"), encoding="utf-8")
        self.log(wrapped(f"cat '{self.a}' '{self.b}'"), completed(doc("alpha")))
        self.assertEqual(self.check({})["summary"]["leads"], 2)

    def test_wrapped_cat_respects_workdir_on_either_side_of_command(self):
        cat = "cat alpha/SKILL.md beta/SKILL.md"
        cwd = self.home / ".agents/skills"
        for opts in (dict(cmd=cat, workdir=str(cwd)), dict(workdir=str(cwd), cmd=cat)):
            cmd = "await tools.exec_command(" + json.dumps(opts) + ")"
            self.log(cmd, completed(doc("alpha") + doc("beta")))
            self.check({"alpha": 1, "beta": 1})

    def test_wrapped_cat_help_cannot_claim_first_operand(self):
        self.log(wrapped(f"cat '{self.a}' '{self.b}' --help"), completed(doc("alpha")))
        self.check({})

    def test_escaped_home_and_path_lists_inside_js_template(self):
        targets = ["$HOME/.agents/skills/alpha/SKILL.md", self.b]
        cmd = (
            f"const paths = {json.dumps(targets, ensure_ascii=False)};\n"
            "for (const file of paths) {"
            'text(await tools.exec_command({cmd: \x60Get-Content -Raw "$\x7bfile}"'
            "\x60}));}"
        )
        self.log(cmd, completed(doc("alpha") + doc("beta")))
        self.check({"alpha": 1, "beta": 1})

    def test_copied_calls_keep_usable_proof_only_once(self):
        cmd = wrapped(f"Get-Content '{self.a}'")
        self.log(cmd, completed("unknown"), "a")
        self.log(cmd, completed(doc("alpha")), "b")
        self.log(cmd, completed(doc("alpha")), "c")
        self.check({"alpha": 1})

    def test_no_header_is_not_a_session(self):
        self.log(
            wrapped(f"Get-Content '{self.a}'"), completed(doc("alpha")), header=False
        )
        self.assertEqual(self.check({})["clients"]["Codex"]["unsupported"], 1)

    def test_identity_must_match_discovered_document_not_just_label(self):
        cmd = wrapped(f"Get-Content '{self.a}'")
        self.log(cmd, completed(doc("alpha").replace("synthetic", "unrelated")))
        self.check({})
        other_path = self.home / "untracked" / "SKILL.md"
        self.log(wrapped(f"Get-Content '{other_path}'"), completed(doc("alpha")))
        self.check({})

    def test_failed_or_missing_receipt_never_becomes_a_success(self):
        cmd = wrapped(f"Get-Content '{self.a}'")
        for output in (
            completed(json.dumps({"exit_code": 1, "output": doc("alpha")})),
            completed(json.dumps({"is_error": True, "output": doc("alpha")})),
            "Script failed\nOutput:\n" + doc("alpha"),
            "Output:\nScript completed\n" + doc("alpha"),
            completed("Access is denied\n" + doc("alpha")),
            completed("name: alpha\ndescription: claim only"),
            doc("alpha"),
        ):
            with self.subTest(status=output[:20]):
                self.log(cmd, output)
                self.check({})
        self.log(cmd, completed(doc("alpha")), success=False)
        self.check({})

    def test_print_comment_short_circuit_and_suffix_cannot_claim_a_read(self):
        for raw in (
            f"Write-Output \"Get-Content '{self.a}'\"",
            f"echo \"cat '{self.a}'\"",
            f"# Get-Content '{self.a}'",
            f"false && Get-Content '{self.a}' || true",
            f"Get-Content '{self.a}.bak'",
        ):
            self.log(wrapped(raw), completed(doc("alpha")))
            self.check({})
        self.log(f"text(\"Get-Content '{self.a}'\")", completed(doc("alpha")))
        self.check({})

    def test_unrelated_same_named_example_in_request_is_not_a_receipt(self):
        cmd = wrapped(f"Get-Content '{self.a}'; Write-Output '{doc('alpha')}'")
        self.log(cmd, completed(doc("alpha")))
        self.check({})

    def test_mixed_nested_results_must_keep_per_process_exit_codes(self):
        cmd = wrapped(f"Get-Content '{self.a}'; Get-Content '{self.b}'")
        first = dict(value={"output": doc("alpha"), "exit_code": 1})
        second = dict(value={"output": doc("beta"), "exit_code": 0})
        self.log(cmd, completed(json.dumps(first) + "\n" + json.dumps(second)))
        self.check({"beta": 1})
        self.log(cmd, completed(json.dumps([first, second])))
        self.check({"beta": 1})

    def test_stdout_array_with_limited_but_distinctive_content(self):
        cmd = wrapped(f"Get-Content '{self.a}' -TotalCount 4")
        self.log(cmd, completed(json.dumps([doc("alpha")[:140]])))
        self.check({"alpha": 1})
        self.log(cmd, completed(json.dumps([doc("alpha")[:36]])))
        self.check({})

    def test_cached_evidence_tracks_changes_to_the_discovered_file(self):
        self.log(wrapped(f"Get-Content '{self.a}'"), completed(doc("alpha")))
        a = health.Audit(self.home)
        a.codex()
        b = health.Audit(self.home)
        b.events = json.loads(json.dumps(a.events))
        Path(self.a).write_text(doc("other"), encoding="utf-8")
        b.discover()
        self.assertEqual(b.summarize()["summary"]["used"], 0)

    def test_windows_and_posix_targets_keep_spaces_and_distinct_case(self):
        paths = (
            r"D:\Work Area\One\SKILL.md",
            "/Users/Name With Spaces/Two/SKILL.md",
            "/Users/name with spaces/Two/SKILL.md",
        )
        cmd = wrapped("Get-Content -LiteralPath " + ",".join(f"'{p}'" for p in paths))
        self.assertEqual(
            wrapped_targets(cmd, self.home, "."),
            {"d:/work area/one/skill.md", paths[1], paths[2]},
        )

    def test_unrelated_js_type_and_string_literals_are_not_readers(self):
        for cmd in (
            f'text({{ type: "note", path: "{self.a}" }})',
            f'const example = "Get-Content {self.a}"; text(example)',
            f'const type = "a"; const p = "{self.a}"; text(await lookup(p))',
        ):
            self.log(cmd, completed(doc("alpha")))
            self.check({})

    def test_second_path_checked_only_for_existence_is_not_a_second_read(self):
        Path(self.b).write_text(doc("alpha"), encoding="utf-8")
        cmd = wrapped(f"Get-Content '{self.a}'; Test-Path '{self.b}'")
        self.log(cmd, completed(doc("alpha")))
        self.check({"alpha": 1})

    def test_escaped_line_break_is_a_command_boundary(self):
        cmd = wrapped(f"Get-Location\nGet-Content -Encoding UTF8 '{self.a}'")
        self.log(cmd, completed(doc("alpha")))
        self.check({"alpha": 1})

    def test_same_prefix_in_one_call_cannot_identify_the_successful_copy(self):
        Path(self.b).write_text(doc("alpha"), encoding="utf-8")
        commands = [
            "tools.exec_command("
            + json.dumps({"cmd": f"Get-Content '{p}'"}, ensure_ascii=False)
            + ")"
            for p in (self.a, self.b)
        ]
        cmd = "text(await Promise.all([" + ",".join(commands) + "]))"
        results = [
            {"exit_code": 0, "output": doc("alpha")},
            {"exit_code": 1, "output": ""},
        ]
        self.log(cmd, completed(json.dumps(results)))
        self.assertEqual(self.check({})["summary"]["leads"], 2)

    def test_identical_files_read_in_separate_calls_remain_distinct(self):
        Path(self.b).write_text(doc("alpha"), encoding="utf-8")
        self.log(wrapped(f"Get-Content '{self.a}'"), completed(doc("alpha")), "a")
        second = self.log(
            wrapped(f"Get-Content '{self.b}'"), completed(doc("alpha")), "b"
        )
        data = second.read_text("utf-8").replace('"call_id": 0', '"call_id": 1')
        second.write_text(data, encoding="utf-8")
        self.check({"alpha": 1, "beta": 1})
