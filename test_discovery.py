"""Synthetic directory, activation and history compatibility checks."""

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run30  # noqa: F401  Register the local scripts directory.
import health
import platform_utils
import scan_cache


def save(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def lines(path, *objects):
    return save(path, "\n".join(map(json.dumps, objects)))


def skill(folder, name):
    return save(folder / name / "SKILL.md", f"---\nname: {name}\ndescription: Sample skill\n---")


def gem_call(mid, status="success", target="demo"):
    call = dict(id="call-" + mid, name="activate_skill", args={"name": target}, status=status)
    return dict(id=mid, type="gemini", timestamp="2025-08-01T12:00:00Z", toolCalls=[call])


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
            self.assertEqual({r["name"] for r in a.files.values()}, {"enabled", "global"})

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
            self.assertEqual({r["name"] for r in a.files.values()},
                             {"portable", "nested", "review", "parent", "cline", "roo"})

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
                ("Claude Code", "b", "", str(f).removeprefix("\\\\?\\"), "读取成功", plain),
            ]
            report = audit.run()
            self.assertEqual(report["summary"]["entries"], 1)
            self.assertEqual(report["rows"][0]["sessions"], 2)

    def test_disabled_locations_are_not_discovered_as_modes(self):
        root = self.home / "repo"
        for base in (self.home, root):
            for vendor in (".agents", ".roo"):
                for mode in ("skills-disabled", "skills-code-disabled", "skills-OLD-DISABLED"):
                    skill(base / vendor / mode, "parked")
        skill(root / ".agents/skills-code", "active")
        skill(root / ".opencode/skills/group-disabled", "inactive")
        lines(root / ".agents/skills.json", {"entries": [{"path": ".agents/skills-disabled"}]})
        a = health.Audit(self.home, workspace=root)
        a.discover()
        self.assertEqual([r["name"] for r in a.files.values()], ["active"])

    def test_gemini_custom_home_does_not_redirect_antigravity(self):
        alt = self.home / "other"
        skill(alt / ".gemini/skills", "gemini")
        skill(alt / ".agents/skills", "custom")
        skill(self.home / ".gemini/config/skills", "agy")
        with patch.dict(os.environ, {"GEMINI_CLI_HOME": str(alt)}, clear=True), \
                patch.object(Path, "home", return_value=self.home), \
                patch.object(platform_utils, "client_path", return_value=None):
            agents = platform_utils.detect_ecosystem()
            a = health.Audit(use_cache=False)
            a.scan_system_roots = False
            a.discover()
        self.assertEqual(set(agents), {"Gemini CLI", "Antigravity"})
        self.assertEqual({r["name"] for r in a.files.values()}, {"gemini", "custom", "agy"})

    def test_copied_claude_transcript_deduplicates_only_matching_call(self):
        folder = self.home / ".claude/projects/project"
        for path, sid in (("first", "a"), ("backup", "a"), ("new", "b")):
            lines(folder / (path + ".jsonl"),
                  dict(sessionId=sid, cwd=str(self.home), message=dict(content=[
                      dict(type="tool_use", name="Skill", id="id", input=dict(skill="demo")),
                      dict(type="tool_result", tool_use_id="id") ])))
        for _ in range(2):
            a = health.Audit(self.home)
            a._cache = scan_cache.ScanCache(path=self.home / "cache.json")
            a.other()
            self.assertEqual(sorted(e[1] for e in a.events), ["a", "b"])
            self.assertTrue(all(e[5] == str(self.home) for e in a.events))

    def test_gemini_main_child_legacy_and_snapshot_replacement(self):
        msg = gem_call("one")
        lines(self.chats / "session-x.jsonl", dict(sessionId="x"), msg, msg,
              gem_call("two"), gem_call("two", status="error"), gem_call("three"),
              {"$rewindTo": "three"})
        lines(self.chats / "x/sub.jsonl", dict(sessionId="child"), gem_call("sub"))
        lines(self.chats / "session-x.json", dict(sessionId="x", messages=[msg, gem_call("two")]))
        lines(self.chats / "session-old.json", dict(sessionId="old", messages=[msg]))
        other = self.home / ".cache/.gemini/tmp/sandbox/chats"
        lines(other / "session-y.jsonl", dict(sessionId="y"), msg,
              {"$set": {"messages": [gem_call("a"), gem_call("b")]}},
              {"$patch": {"removeIds": ["a"]}})
        for _ in range(2):
            a = health.Audit(self.home)
            a._cache = scan_cache.ScanCache(path=self.home / "cache.json")
            a.other()
            self.assertEqual(sorted(e[1] for e in a.events), ["child", "old", "x", "y"])

    def test_explicit_codex_filters_override_plugin_and_name_defaults(self):
        cache = self.home / ".codex/plugins/cache/reg"
        hidden = skill(cache / "plug/1/skills", "hidden")
        other = skill(self.home / ".agents/skills", "hidden")
        skill(self.home / ".codex/skills", "by-name")
        save(self.home / ".codex/config.toml",
             '[plugins."plug@reg"]\nenabled = false\n'
             '[[skills.config]]\nname = "hidden"\nenabled = false\n'
             f'[[skills.config]]\npath = "{other.as_posix()}"\nenabled = true\n'
             '[[skills.config]]\nname = "by-name"\nenabled = false\n')
        a = health.Audit(self.home)
        a.desktop = (1, [hidden])
        a.discover()
        states = {Path(r["path"]): r.get("configured_enabled") for r in a.files.values()}
        self.assertIs(states[hidden], False)
        self.assertIs(states[other], True)
        self.assertIs(states[self.home / ".codex/skills/by-name/SKILL.md"], False)

    def test_antigravity_project_manifest_and_success_times(self):
        root = self.home / "repo"
        f = skill(root / "tools/team", "demo")
        skill(root / "tools/team", "skip")
        skill(self.home / "private", "outside")
        lines(root / ".agents/skills.json",
              {"entries": [{"path": "tools", "include_only": ["team/demo"]},
                           {"path": "../private"}]})
        log = self.home / ".gemini/antigravity/brain/c/.system_generated/logs/transcript.jsonl"
        call = dict(name="read_file", args={"Path": str(f)})
        lines(log, dict(type="PLANNER_RESPONSE", tool_calls=[dict(call, id="a"), dict(call, id="b")]),
              dict(type="TOOL_RESULT", tool_call_id="a", status="success", timestamp="2024-05-04"),
              dict(type="TOOL_RESULT", tool_call_id="b", status="success", timestamp="2024-05-05"))
        a = health.Audit(self.home, workspace=root)
        a.discover()
        a.other()
        self.assertEqual([r["name"] for r in a.files.values()], ["demo"])
        self.assertEqual(sorted(e[2] for e in a.events), ["2024-05-04", "2024-05-05"])

    def test_gemini_patch_and_workspace_relative_read(self):
        msg = gem_call("z")
        msg["toolCalls"][0].update(name="read_file", args={"file_path": "SKILL.md"})
        lines(self.chats / "session-a.jsonl", dict(sessionId="x", cwd=str(self.home)),
              gem_call("x"), msg, {"$patch": {"updates": [
                  {"id": "x", "toolCalls": [{"id": "call-x", "status": "error"}]}]}})
        a = health.Audit(self.home)
        a.other()
        self.assertEqual([e[3] for e in a.events], [health.norm(self.home / "SKILL.md")])

    def test_gemini_project_hash_is_matched_after_cache_lookup(self):
        workspace = self.home / "project"
        target = skill(workspace / ".gemini/skills", "demo")
        relative = str(target.relative_to(workspace))
        msg = gem_call("a")
        msg["toolCalls"][0].update(name="read_file", args={"file_path": relative})
        digest = hashlib.sha256(str(workspace).encode()).hexdigest()
        lines(self.chats / "session-project.jsonl", dict(sessionId="p", projectHash=digest), msg)
        for root in (None, workspace, self.home):
            a = health.Audit(self.home, workspace=root)
            a._cache = scan_cache.ScanCache(path=self.home / "cache.json")
            a.other()
            event, = a.events
            self.assertEqual(event[5], str(workspace) if root == workspace else "")
            if root == workspace:
                self.assertEqual(event[3], health.norm(target))

    def test_user_content_is_not_an_assistant_tool_call(self):
        folder = self.home / ".claude/projects/p"
        lines(folder / "bad.jsonl", dict(sessionId="x", message=dict(role="user", content=[
            dict(type="tool_use", name="Skill", id="a", input=dict(skill="demo")),
            dict(type="tool_result", tool_use_id="a")])))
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
