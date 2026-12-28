"""Synthetic directory, activation and history compatibility checks."""

import hashlib
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import run30  # noqa: F401  Register the local scripts directory.

# isort: split
import audit_score
import health
import health_clients
import health_sessions
import local_profile
import platform_utils
import scan_cache


def save(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def lines(path, *objects):
    return save(path, "\n".join(map(json.dumps, objects)))


def skill(folder, name):
    return save(
        folder / name / "SKILL.md", f"---\nname: {name}\ndescription: Sample skill\n---"
    )


def gem_call(mid, status="success", target="demo"):
    call = dict(
        id="call-" + mid, name="activate_skill", args={"name": target}, status=status
    )
    return dict(
        id=mid, type="gemini", timestamp="2025-08-01T12:00:00Z", toolCalls=[call]
    )


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "模拟 目录"
        self.chats = self.home / ".gemini/tmp/p/chats"

    def test_discovery_is_not_limited_by_a_codex_snapshot(self):
        f = skill(self.home / ".agents/skills", "global")
        cache = self.home / ".codex/plugins/cache/reg"
        skill(cache / "plug/1/skills", "enabled")
        skill(cache / "unconfigured/1/skills", "orphan")
        save(self.home / ".codex/config.toml", '[plugins."plug@reg"]\nenabled = true')
        for catalog in ([], [f]):
            a = health.Audit(self.home)
            a.desktop = (1, catalog)
            a.discover()
            self.assertEqual(
                {r["name"] for r in a.files.values()}, {"enabled", "global"}
            )

    def test_automatic_catalog_scope_requires_positive_marketplace_evidence(self):
        cod = self.home / ".codex"
        cache = cod / "plugins/cache"
        save(cod / "config.toml", (
            '[plugins."many@openai-curated"]\nenabled=true\n'
            '[plugins."few@openai-curated"]\nenabled=true\n'
            '[plugins."local@other"]\nenabled=true\n'
        ))
        local = cache / "openai-curated/many/1/skills"
        members = [skill(local, f"task-{i}") for i in range(60)]
        for i in range(2):
            skill(cache / "openai-curated/few/1/skills", f"other-{i}")
        remote = skill(cache / "openai-curated-remote/widget/1/skills", "widget")
        needed = skill(cache / "other/local/1/skills", "needed")
        manual = skill(cod / "skills", "manual")
        save(manual.parent / "agents/openai.yaml",
             "policy:\n  allow_implicit_invocation: false # manual\n")
        today = date.today().isoformat()

        def scan(paths, when=today):
            audit = health.Audit(self.home)
            audit.desktop = (when, paths)
            audit.events.append(
                ("Codex", "run", today, health.norm(needed), "读取成功")
            )
            audit.codex_vis.update(warning="budget exceeded", omitted_count=1)
            return audit_score.score_audit(audit.run())

        score = scan([remote, needed])
        listed = score["sections"][1]
        self.assertEqual((listed["listed"], listed["pairs"]), (2, 2))
        self.assertEqual(listed["excluded"], {"local_curated": 62, "explicit_only": 1})
        self.assertEqual(len(listed["evidence"]), 3)
        self.assertIn("many", str(listed["evidence"]))
        self.assertIn("60", str(listed["evidence"]))
        self.assertEqual(score["total"], 100)
        self.assertEqual(score["count"], 65)
        # An active, unrelated package missing during an overflow still loses points.
        score = scan([remote])
        self.assertEqual(score["sections"][1]["points"], 15)
        self.assertEqual(score["sections"][2]["points"], 0)
        self.assertEqual(score["total"], 65)
        # A remote cache on disk alone, or a mixed snapshot, cannot exempt 62.
        for visible in ([needed], [needed, remote, members[0]]):
            listed = scan(visible)["sections"][1]
            self.assertEqual(listed["excluded"], {"explicit_only": 1})
            expected = len(visible) + 62 - (members[0] in visible)
            self.assertEqual(listed["pairs"], expected)
        self.assertEqual(scan([remote], "2001-01-01")["maximum"], 50)

    def test_explicit_policy_is_scoped_to_the_direct_yaml_key_and_current_scan(self):
        cod = self.home / ".codex"
        base = skill(cod / "skills", "shown")
        doc = skill(cod / "skills", "hidden")
        rules = doc.parent / "agents/openai.yaml"
        for body, exempt in [
            ("policy:\n  allow_implicit_invocation: false\n", True),
            ("policy: {allow_implicit_invocation: false}", True),
            ("policy:\n  allow_implicit_invocation: true", False),
            ("# policy:\n  allow_implicit_invocation: false", False),
            ("policy:\n  inner:\n    allow_implicit_invocation: false", False),
            ("policy:\n  other: true\ninterface:\n  allow_implicit_invocation: false",
             False),
            ("interface: |\n  policy:\n    allow_implicit_invocation: false", False),
            ("policy:\n  allow_implicit_invocation: 'false'", False),
            ("policy:\n  allow_implicit_invocation: false\n"
             "  allow_implicit_invocation: true", False),
        ]:
            with self.subTest(body=body):
                save(rules, body)
                audit = health.Audit(self.home)
                audit.desktop = (date.today().isoformat(), [base])
                result = audit.run()
                # Scoring a saved report never reads today's policy.
                save(rules, "")
                listed = audit_score.score_audit(result)["sections"][1]
                self.assertEqual(listed["points"], 30 if exempt else 15)

    def test_cache_only_plugin_cannot_prove_automatic_availability(self):
        cod = self.home / ".codex"
        base = skill(cod / "skills", "shown")
        path = skill(cod / "plugins/cache/reg/pack/1/skills", "orphan")
        audit = health.Audit(self.home)
        audit.desktop = (date.today().isoformat(), [base])
        audit.add(path, "插件", "Codex", "pack")
        result = audit.run()
        listed = audit_score.score_audit(result)["sections"][1]
        self.assertEqual(listed["excluded"], {"unverified_cache": 1})
        self.assertEqual((listed["listed"], listed["pairs"]), (1, 1))

    def test_description_estimate_and_long_description_have_distinct_thresholds(self):
        for length in (220, 221, 300, 301, 435):
            with self.subTest(length=length):
                desc = "x" * length
                path = save(
                    self.home / "demo/SKILL.md",
                    f"---\nname: demo\ndescription: {desc}\n---\n\nBody line",
                )
                row = local_profile.profile(path)
                self.assertEqual(row["description"], desc[:420])
                self.assertEqual(row["fallback_description"], "Body line")
                self.assertEqual(row["desc_chars"], length)
                self.assertEqual(row["savable_tokens"] > 0, length > 220)
                self.assertEqual("long_description" in row["issue_codes"], length > 300)

    def test_missing_header_still_reports_references_once_and_limits_examples(self):
        body = "\n".join(f"assets/missing-{i}.jpg" for i in range(6))
        path = save(
            self.home / "demo/SKILL.md",
            "description: |\n  one\n  two\nBody\n" + body + "\nassets/missing-0.jpg",
        )
        row = local_profile.profile(path)
        self.assertEqual(row["description"], "one two")
        self.assertEqual(
            row["issue_codes"], ["missing_frontmatter", "broken_reference"]
        )
        self.assertEqual(len(row["issues"]), 7)
        self.assertTrue(row["issues"][-2].endswith("assets/missing-4.jpg"))
        self.assertEqual(row["issues"][-1], "其余缺失引用已省略")

    def test_gemini_rewind_retracts_removed_calls_and_retains_corrected_ones(self):
        fixed = gem_call("keep", status="pending")
        path = lines(
            self.chats / "parent/session-a.jsonl",
            {"$set": {"sessionId": "child", "messages": [fixed, gem_call("cut")]}},
            gem_call("later"),
            {"$rewindTo": "cut"},
            {"$patch": {"updates": [gem_call("keep")]}},
            {"$set": {"messages": "malformed"}},
            gem_call("tail", target="after"),
        )
        with path.open(encoding="utf8") as stream:
            result = health_sessions.gemini_session(stream, path)
        self.assertEqual(result["sid"], "parent/child")
        self.assertEqual(result["errors"], 1)
        self.assertEqual(
            [(e[1], e[3]) for e in result["events"]],
            [("call-keep", "demo"), ("call-tail", "after")],
        )

    def test_repository_ancestors_and_other_clients(self):
        root = self.home / "repo"
        ws = root / "packages/sub"
        ws.mkdir(parents=True)
        (root / ".git").mkdir()
        skill(self.home / ".config/agents/skills", "portable")
        op = self.home / ".config/opencode/skills"
        skill(op / "team", "nested")
        save(op / "review.md", "---\nname: review\ndescription: test\n---")
        skill(root / ".agents/skills", "parent")
        skill(root / ".clinerules/skills", "cline")
        skill(root / ".roo/skills-code", "roo")
        skill(root.parent / ".clinerules/skills", "outside")
        for folder in (root, ws):
            a = health.Audit(self.home, workspace=folder)
            a.discover()
            self.assertEqual(
                {r["name"] for r in a.files.values()},
                {"portable", "nested", "review", "parent", "cline", "roo"},
            )

    def test_long_workspace_preserves_plain_log_paths(self):
        temp = str(Path(tempfile.gettempdir()).resolve())
        if os.name == "nt" and not temp.startswith("\\\\"):
            temp = "\\\\?\\" + temp
        with tempfile.TemporaryDirectory(dir=temp) as root:
            ws = Path(root) / ("workspace-" * 15) / ("folder-" * 18)
            f = skill(ws / ".claude/skills", "project-long")
            plain = str(ws).removeprefix("\\\\?\\")
            audit = health.Audit(self.home, workspace=plain)
            audit.events = [
                ("Claude Code", "a", "", "project-long", "显式调用", plain),
                (
                    "Claude Code",
                    "b",
                    "",
                    str(f).removeprefix("\\\\?\\"),
                    "读取成功",
                    plain,
                ),
            ]
            report = audit.run()
            self.assertEqual(report["summary"]["entries"], 1)
            self.assertEqual(report["rows"][0]["sessions"], 2)

    def test_disabled_locations_are_not_discovered_as_modes(self):
        root = self.home / "repo"
        for base in (self.home, root):
            for vendor in (".agents", ".roo"):
                for mode in (
                    "skills-disabled",
                    "skills-code-disabled",
                    "skills-OLD-DISABLED",
                ):
                    skill(base / vendor / mode, "parked")
        skill(root / ".agents/skills-code", "active")
        skill(root / ".opencode/skills/group-disabled", "inactive")
        lines(
            root / ".agents/skills.json",
            {"entries": [{"path": ".agents/skills-disabled"}]},
        )
        a = health.Audit(self.home, workspace=root)
        a.discover()
        self.assertEqual([r["name"] for r in a.files.values()], ["active"])

    def test_shared_personal_roots_are_read_once_and_retain_both_origins(self):
        agents = skill(self.home / ".config/agents/skills", "portable")
        gemini = skill(self.home / ".gemini/skills", "visible")
        audit = health.Audit(self.home)
        with patch.object(
            local_profile, "profile", wraps=local_profile.profile
        ) as read:
            audit.discover()
        self.assertCountEqual(
            [c.args[0] for c in read.call_args_list], [agents, gemini]
        )
        for path, sources in (
            (agents, {"Amp", "Kimi CLI"}),
            (gemini, {"Gemini CLI", "Antigravity"}),
        ):
            with self.subTest(path=path):
                key = health.norm(path)
                self.assertEqual(audit.sources[key], sources)
                self.assertTrue(audit.files[key]["managed"])
                origins = audit.name_origins[key, path.parent.name]
                self.assertEqual(origins, {(s, "个人", path) for s in sources})

    def test_gemini_custom_home_does_not_redirect_antigravity(self):
        alt = self.home / "other"
        skill(alt / ".gemini/skills", "gemini")
        skill(alt / ".agents/skills", "custom")
        skill(self.home / ".gemini/config/skills", "agy")
        with (
            patch.dict(os.environ, {"GEMINI_CLI_HOME": str(alt)}, clear=True),
            patch.object(Path, "home", return_value=self.home),
            patch.object(platform_utils, "client_path", return_value=None),
        ):
            agents = platform_utils.detect_ecosystem()
            a = health.Audit(use_cache=False)
            a.scan_system_roots = False
            a.discover()
        self.assertEqual(set(agents), {"Gemini CLI", "Antigravity"})
        self.assertEqual(
            {r["name"] for r in a.files.values()}, {"gemini", "custom", "agy"}
        )

    def test_copied_claude_transcript_deduplicates_only_matching_call(self):
        folder = self.home / ".claude/projects/project"
        for path, sid in (("first", "a"), ("backup", "a"), ("new", "b")):
            lines(
                folder / (path + ".jsonl"),
                dict(
                    sessionId=sid,
                    cwd=str(self.home),
                    message=dict(
                        content=[
                            dict(
                                type="tool_use",
                                name="Skill",
                                id="id",
                                input=dict(skill="demo"),
                            ),
                            dict(type="tool_result", tool_use_id="id"),
                        ]
                    ),
                ),
            )
        for _ in range(2):
            a = health.Audit(self.home)
            a._cache = scan_cache.ScanCache(path=self.home / "cache.json")
            a.other()
            self.assertEqual(sorted(e[1] for e in a.events), ["a", "b"])
            self.assertTrue(all(e[5] == str(self.home) for e in a.events))

    def test_gemini_main_child_legacy_and_snapshot_replacement(self):
        msg = gem_call("one")
        lines(
            self.chats / "session-x.jsonl",
            dict(sessionId="x"),
            msg,
            msg,
            gem_call("two"),
            gem_call("two", status="error"),
            gem_call("three"),
            {"$rewindTo": "three"},
        )
        lines(self.chats / "x/sub.jsonl", dict(sessionId="child"), gem_call("sub"))
        lines(
            self.chats / "session-x.json",
            dict(sessionId="x", messages=[msg, gem_call("two")]),
        )
        lines(self.chats / "session-old.json", dict(sessionId="old", messages=[msg]))
        other = self.home / ".cache/.gemini/tmp/sandbox/chats"
        lines(
            other / "session-y.jsonl",
            dict(sessionId="y"),
            msg,
            {"$set": {"messages": [gem_call("a"), gem_call("b")]}},
            {"$patch": {"removeIds": ["a"]}},
        )
        for _ in range(2):
            a = health.Audit(self.home)
            a._cache = scan_cache.ScanCache(path=self.home / "cache.json")
            a.other()
            self.assertEqual(
                sorted(e[1] for e in a.events), ["old", "x", "x/child", "y"]
            )

    def test_explicit_codex_filters_override_plugin_and_name_defaults(self):
        cache = self.home / ".codex/plugins/cache/reg"
        hidden = skill(cache / "plug/1/skills", "hidden")
        other = skill(self.home / ".agents/skills", "hidden")
        skill(self.home / ".codex/skills", "by-name")
        save(
            self.home / ".codex/config.toml",
            '[plugins."plug@reg"]\nenabled = false\n'
            '[[skills.config]]\nname = "hidden"\nenabled = false\n'
            f'[[skills.config]]\npath = "{other.as_posix()}"\nenabled = true\n'
            '[[skills.config]]\nname = "by-name"\nenabled = false\n',
        )
        a = health.Audit(self.home)
        a.desktop = (1, [hidden])
        a.discover()
        states = {
            Path(r["path"]): r.get("configured_enabled") for r in a.files.values()
        }
        self.assertIs(states[hidden], False)
        self.assertIs(states[other], True)
        self.assertIs(states[self.home / ".codex/skills/by-name/SKILL.md"], False)

    def test_invalid_manifest_filters_do_not_expand_discovery_to_every_skill(self):
        root = self.home / "repo"
        for name in ("demo", "excluded"):
            skill(root / "tools", name)
        skill(root / "known", "good")
        for invalid in (
            {"include_only": "demo"},
            {"include_only": [None, "demo"]},
            {"exclude": "excluded"},
        ):
            with self.subTest(invalid=invalid):
                lines(
                    root / ".agents/skills.json",
                    {"entries": [dict(invalid, path="tools"), {"path": "known"}]},
                )
                audit = health.Audit(self.home, workspace=root)
                audit.discover()
                self.assertEqual({v["name"] for v in audit.files.values()}, {"good"})
                self.assertGreater(audit.errors, 0)

    def test_manifest_respects_global_and_local_exclusions_in_the_same_folder(self):
        root = self.home / "repo"
        for name in ("global", "local", "active"):
            skill(root / "tools", name)
        lines(
            root / ".agents/skills.json",
            {
                "exclude": ["global"],
                "entries": [{"path": "tools", "exclude": ["local"]}],
            },
        )
        audit = health.Audit(self.home, workspace=root)
        audit.discover()
        self.assertEqual([v["name"] for v in audit.files.values()], ["active"])

    def test_antigravity_project_manifest_and_success_times(self):
        root = self.home / "repo"
        f = skill(root / "tools/team", "demo")
        skill(root / "tools/team", "skip")
        skill(self.home / "private", "outside")
        lines(
            root / ".agents/skills.json",
            {
                "entries": [
                    {"path": "tools", "include_only": ["team/demo"]},
                    {"path": "../private"},
                ]
            },
        )
        log = (
            self.home
            / ".gemini/antigravity/brain/c/.system_generated/logs/transcript.jsonl"
        )
        call = dict(name="read_file", args={"Path": str(f)})
        lines(
            log,
            dict(
                type="PLANNER_RESPONSE",
                tool_calls=[dict(call, id="a"), dict(call, id="b")],
            ),
            dict(
                type="TOOL_RESULT",
                tool_call_id="a",
                status="success",
                timestamp="2024-05-04",
            ),
            dict(
                type="TOOL_RESULT",
                tool_call_id="b",
                status="success",
                timestamp="2024-05-05",
            ),
        )
        a = health.Audit(self.home, workspace=root)
        a.discover()
        a.other()
        self.assertEqual([r["name"] for r in a.files.values()], ["demo"])
        self.assertEqual(sorted(e[2] for e in a.events), ["2024-05-04", "2024-05-05"])

    def test_gemini_patch_and_workspace_relative_read(self):
        msg = gem_call("z")
        msg["toolCalls"][0].update(name="read_file", args={"file_path": "SKILL.md"})
        lines(
            self.chats / "session-a.jsonl",
            dict(sessionId="x", cwd=str(self.home)),
            gem_call("x"),
            msg,
            {
                "$patch": {
                    "updates": [
                        {"id": "x", "toolCalls": [{"id": "call-x", "status": "error"}]}
                    ]
                }
            },
        )
        a = health.Audit(self.home)
        a.other()
        self.assertEqual(
            [e[3] for e in a.events], [health.norm(self.home / "SKILL.md")]
        )

    def test_gemini_project_hash_is_matched_after_cache_lookup(self):
        workspace = self.home / "project"
        target = skill(workspace / ".gemini/skills", "demo")
        relative = str(target.relative_to(workspace))
        msg = gem_call("a")
        msg["toolCalls"][0].update(name="read_file", args={"file_path": relative})
        digest = hashlib.sha256(str(workspace).encode()).hexdigest()
        lines(
            self.chats / "session-project.jsonl",
            dict(sessionId="p", projectHash=digest),
            msg,
        )
        for root in (None, workspace, self.home):
            a = health.Audit(self.home, workspace=root)
            a._cache = scan_cache.ScanCache(path=self.home / "cache.json")
            a.other()
            (event,) = a.events
            self.assertEqual(event[5], str(workspace) if root == workspace else "")
            if root == workspace:
                self.assertEqual(event[3], health.norm(target))

    def test_user_content_is_not_an_assistant_tool_call(self):
        folder = self.home / ".claude/projects/p"
        lines(
            folder / "bad.jsonl",
            dict(
                sessionId="x",
                message=dict(
                    role="user",
                    content=[
                        dict(
                            type="tool_use",
                            name="Skill",
                            id="a",
                            input=dict(skill="demo"),
                        ),
                        dict(type="tool_result", tool_use_id="a"),
                    ],
                ),
            ),
        )
        a = health.Audit(self.home)
        a.other()
        self.assertEqual(a.events, [])

    def test_unreadable_formats_report_coverage(self):
        save(self.chats / "session-old.jsonl.gz", "synthetic")
        save(self.home / ".codex/sessions/test.jsonl.zst", "synthetic")
        lines(self.chats / "session-other.jsonl", {"unrecognized": 1})
        a = health.Audit(self.home)
        a.codex()
        a.other()
        self.assertEqual(a.stats["Gemini CLI"]["unsupported"], 2)
        self.assertEqual(a.stats["Codex"]["unsupported"], 1)

    def test_copied_codex_call_prefers_confirmed_evidence(self):
        target = str(skill(self.home / ".codex/skills", "demo"))

        def parse(path, home):
            thread = path.stem
            sid = "other" if thread == "d" else "main"
            kind = "读取线索" if thread == "a" else "读取成功"
            call = ("Codex", sid, "2025-01-01", target, kind)
            ids = ["same", 0, 1, "0", None, "", False]
            return dict(
                ok=True,
                thread=thread,
                sid=sid,
                events=[call] * len(ids),
                event_ids=ids,
                day="2025-01-01",
            )

        for thread in "abcd":
            save(self.home / ".codex/sessions" / (thread + ".jsonl"), "{}")
        with patch.object(health_clients, "_parse_codex_file", side_effect=parse):
            for _ in range(2):
                a = health.Audit(self.home)
                a._cache = scan_cache.ScanCache(path=self.home / "cache.json")
                a.codex()
                # Four valid IDs across two sessions, three invalid IDs per file.
                self.assertEqual(len(a.events), 4 * 2 + 3 * 4)
                self.assertEqual(sum(e[4] == "读取线索" for e in a.events), 3)

    def test_codex_catalog_without_scope_cannot_describe_a_requested_workspace(self):
        ws = self.home / "repo"
        file = skill(ws / ".agents/skills", "demo")
        lines(
            self.home / ".codex/sessions/unscoped.jsonl",
            dict(type="session_meta", payload=dict(id="unscoped")),
            dict(
                type="response_item",
                timestamp="2024-05-01",
                payload=dict(
                    type="message",
                    role="developer",
                    content=[
                        dict(
                            text="### Available skills\n"
                            f"- demo: (file: {file.as_posix()})"
                        )
                    ],
                ),
            ),
        )
        for workspace, expected in ((None, [file]), (ws, [])):
            a = health.Audit(self.home, workspace=workspace)
            a.codex()
            self.assertEqual(a.desktop[1], expected)

    def test_permission_denied_cannot_be_counted_as_empty_history(self):
        root = self.home / ".claude/projects"
        lines(root / "unreadable/a.jsonl", {})
        lines(
            root / "readable/b.jsonl", {"sessionId": "ok", "message": {"content": []}}
        )
        original = os.scandir

        def restricted(path):
            if Path(path) == root / "unreadable":
                raise PermissionError("synthetic")
            return original(path)

        a = health.Audit(self.home)
        with patch.object(os, "scandir", side_effect=restricted):
            a.other()
        self.assertEqual(a.stats["Claude Code"]["scanned"], 1)
        self.assertEqual(a.stats["Claude Code"]["errors"], 1)

    def test_permission_denied_on_optional_agent_directory_is_isolated(self):
        denied = self.home / ".gemini/config/plugins"
        skill(self.home / ".agents/skills", "personal")
        original = Path.stat

        def restricted(path, *args, **kwargs):
            if path == denied:
                raise PermissionError("synthetic")
            return original(path, *args, **kwargs)

        a = health.Audit(self.home)
        with patch.object(Path, "stat", restricted):
            a.discover()
        self.assertGreaterEqual(a.errors, 1)
        self.assertEqual([r["name"] for r in a.files.values()], ["personal"])

    def test_repository_search_stops_at_inaccessible_boundary(self):
        repo = self.home / "outer"
        ws = repo / "inner/sub"
        (repo / ".git").mkdir(parents=True)
        skill(repo / ".agents/skills", "out-of-scope")
        skill(ws / ".agents/skills", "in-scope")
        original = Path.stat

        def restricted(path, *args, **kwargs):
            if path == ws.parent / ".git":
                raise PermissionError("synthetic")
            return original(path, *args, **kwargs)

        a = health.Audit(self.home, workspace=ws)
        with patch.object(Path, "stat", restricted):
            a.run()
        self.assertGreaterEqual(a.errors, 1)
        self.assertEqual([r["name"] for r in a.files.values()], ["in-scope"])

    def test_bad_manifest_entry_does_not_hide_valid_sibling(self):
        root = self.home / "repo"
        skill(root / "tools", "good")
        lines(root / ".agents/skills.json", {"entries": [None, {"path": "tools"}]})
        a = health.Audit(self.home, workspace=root)
        a.discover()
        self.assertEqual(a.errors, 1)
        self.assertEqual([r["name"] for r in a.files.values()], ["good"])

    def test_claude_read_date_is_when_result_arrived_and_rejection_is_not_success(self):
        def event(day, *parts):
            return dict(sessionId="s", timestamp=day, message=dict(content=list(parts)))

        use = dict(type="tool_use", name="Skill", input=dict(skill="demo"))
        result = dict(type="tool_result")
        lines(
            self.home / ".claude/projects/p/a.jsonl",
            event("2024-09-01", dict(use, id="first"), dict(use, id="bad")),
            event("2024-09-02", dict(result, tool_use_id="first")),
            dict(
                event("2024-09-03", dict(result, tool_use_id="bad")),
                toolUseResult={"isError": True, "error": "denied"},
            ),
        )
        a = health.Audit(self.home)
        a.other()
        self.assertEqual([e[2] for e in a.events], ["2024-09-02"])
        self.assertEqual(
            set(a.client_dates["Claude Code"]),
            {"2024-09-01", "2024-09-02", "2024-09-03"},
        )

    def test_gemini_result_error_and_unknown_schema_are_not_successful(self):
        msg = gem_call("bad")
        msg["toolCalls"][0]["status"] = "completed"
        msg["toolCalls"][0]["result"] = [
            {"functionResponse": {"response": {"error": "failed"}}}
        ]
        lines(
            self.chats / "session-good.jsonl",
            dict(sessionId="s"),
            msg,
            gem_call("good", target="confirmed"),
        )
        lines(
            self.chats / "session-unknown.jsonl",
            dict(sessionId="new"),
            dict(id="m", type="unknown_format", payload="unrecognized"),
        )
        a = health.Audit(self.home)
        a.other()
        self.assertEqual([e[3] for e in a.events], ["confirmed"])
        self.assertEqual(a.stats["Gemini CLI"]["unsupported"], 1)

    def test_gemini_reused_child_id_does_not_hide_a_different_parent(self):
        for parent in ("parent-a", "parent-b"):
            lines(
                self.chats / parent / "worker.jsonl",
                {"sessionId": "worker"},
                gem_call("1"),
            )
        lines(
            self.chats / "session-old.json",
            {"sessionId": "worker", "messages": [gem_call("1")]},
        )
        a = health.Audit(self.home)
        a.other()
        self.assertEqual(len({e[1] for e in a.events}), 3)

    def test_observed_projects_are_not_limited_to_sessions_with_calls(self):
        ws = self.home / "repo"
        ws.mkdir(parents=True)
        lines(
            self.home / ".codex/sessions/one.jsonl",
            dict(type="session_meta", payload={"id": "thread", "cwd": str(ws)}),
        )
        lines(
            self.home / ".claude/projects/p/one.jsonl",
            dict(
                sessionId="a", cwd=str(ws), message={"role": "user", "content": "test"}
            ),
        )
        lines(
            self.chats / "session-x.jsonl",
            dict(
                sessionId="x", projectHash=hashlib.sha256(str(ws).encode()).hexdigest()
            ),
            dict(type="user", id="m", content="test"),
        )
        for _ in range(2):
            a = health.Audit(self.home, workspace=ws)
            a._cache = scan_cache.ScanCache(path=self.home / "cache.json")
            a.run()
            self.assertFalse(a.events)
            for client in ("Codex", "Claude Code", "Gemini CLI"):
                self.assertEqual(a.client_cwds[client], {str(ws)})

    def test_old_plugin_snapshot_does_not_reinstall_removed_skill(self):
        root = self.home / ".codex/plugins/cache/reg/plug"
        old = skill(root / "1/skills", "removed")
        skill(root / "2/skills", "current")
        os.utime(root / "1/skills", (1_700_000_000,) * 2)
        save(self.home / ".codex/config.toml", '[plugins."plug@reg"]\nenabled=true\n')
        a = health.Audit(self.home)
        a.desktop = (1, [old])
        a.discover()
        self.assertEqual(
            [(r["name"], r["desktop"]) for r in a.files.values()], [("current", False)]
        )

    def test_bad_claude_plugin_entry_does_not_hide_valid_sibling(self):
        root = self.home / ".claude/plugins"
        folder = root / "cache/reg/plug/1"
        skill(folder / "skills", "found")
        lines(
            root / "installed_plugins.json",
            {"plugins": {"plug@reg": [{}, {"installPath": str(folder)}]}},
        )
        a = health.Audit(self.home)
        a.discover()
        self.assertEqual(a.errors, 1)
        self.assertEqual([r["name"] for r in a.files.values()], ["found"])

    def test_opencode_single_file_checks_stem_not_parent(self):
        save(
            self.home / ".config/opencode/skills/review.md",
            "---\nname: review\n"
            "description: Use when checking project correctness\n---",
        )
        a = health.Audit(self.home)
        a.discover()
        (row,) = a.files.values()
        self.assertEqual(row["quality_tips"], [])

    def test_ecosystem_detection_ignores_files_and_survives_access_errors(self):
        save(self.home / ".cursor", "inactive")
        skill(self.home / ".cline/skills", "present")
        original = Path.stat

        def restricted(path, *args, **kwargs):
            if path == self.home / ".claude":
                raise PermissionError("synthetic")
            return original(path, *args, **kwargs)

        with patch.object(Path, "stat", restricted):
            self.assertEqual(platform_utils.detect_ecosystem(self.home), ["Cline"])
