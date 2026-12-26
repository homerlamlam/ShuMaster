"""Synthetic desktop inventories. No account metadata or client startup."""

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import run30  # noqa: F401  Register local scripts.

# isort: split
import health
import health_desktop
import platform_utils


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(value, str):
        value = json.dumps(value)
    path.write_text(value, encoding="utf-8-sig")
    return path


def skill(folder, name):
    return write(
        folder / name / "SKILL.md",
        f"---\nname: {name}\ndescription: Desktop sample\n---\n",
    )


def claude(root, entries):
    account = root / "local-agent-mode-sessions/skills-plugin/private-one/private-two"
    write(account / "manifest.json", {"skills": entries})
    return account / "skills"


def extension(root, items, name="vendor.chat", version="1.2.0"):
    folder = root / f"{name}-{version}"
    write(
        folder / "package.json",
        {"contributes": {"chatSkills": items}},
    )
    return {
        "identifier": {"id": name},
        "version": version,
        "relativeLocation": folder.name,
    }, folder


def flags(folder, **entries):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "state.vscdb"
    db = sqlite3.connect(path)
    try:
        db.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value BLOB)")
        for key, ids in entries.items():
            values = [{"id": ext} for ext in ids]
            db.execute(
                "INSERT INTO ItemTable VALUES (?, ?)",
                ("extensionsIdentifiers/" + key, json.dumps(values)),
            )
        db.commit()
    finally:
        db.close()
    return path


class DesktopTests(unittest.TestCase):
    def test_long_profile_database_uri(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp).resolve() / "local settings #1"
            if platform_utils.is_windows() and not str(profile).startswith("\\\\"):
                profile = Path("\\\\?\\" + str(profile))
            flags(profile, disabled=["example.chat"])
            self.assertEqual(
                health_desktop._extension_flags(profile), {"example.chat": False}
            )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "离线 用户"
        self.ext = self.home / ".vscode/extensions"
        self.code = self.home / ".config/Code/User"

    def run_audit(self, platform="linux", workspace=None):
        with patch.object(sys, "platform", platform):
            return health.Audit(self.home, workspace=workspace).run()

    def test_claude_desktop_separate_from_code_and_config_not_usage(self):
        path = claude(
            self.home / ".config/Claude",
            [
                {"name": "a", "enabled": True},
                {"name": "b", "enabled": False},
                {"name": "c"},
            ],
        )
        for name in ("a", "b", "c", "stale"):
            skill(path, name)
        skill(self.home / ".claude/skills", "a")
        result = self.run_audit()
        by_name = {
            row["name"]: row
            for row in result["rows"]
            if row["clients"] == ["Claude Desktop"]
        }
        self.assertEqual(set(by_name), {"a", "b", "c"})
        self.assertIs(by_name["a"]["configured_enabled"], True)
        self.assertIs(by_name["b"]["configured_enabled"], False)
        self.assertIsNone(by_name["c"].get("configured_enabled"))
        self.assertEqual(by_name["a"]["configuration_source"], "Claude Desktop 清单")
        self.assertEqual(result["summary"]["entries"], 4)
        self.assertEqual(result["summary"]["visibility_unknown"], 4)
        self.assertEqual(result["summary"]["usage_unknown"], 4)
        self.assertEqual(result["cleanup_plan"]["unused_plugins"], [])
        self.assertNotIn("private-one", json.dumps(result["plugins"]))
        shared = json.dumps(health.sanitize_audit(result, self.home))
        self.assertNotIn("private-one", shared)
        self.assertNotIn("private-two", shared)

    def test_claude_appx_regular_windows_mac_and_linux(self):
        for platform, prefix in (
            ("win32", "AppData/Local/Packages/Claude_demo/LocalCache/Roaming"),
            ("win32", "AppData/Roaming"),
            ("darwin", "Library/Application Support"),
            ("linux", ".config"),
        ):
            with self.subTest(platform=platform, prefix=prefix):
                home = self.home / Path(prefix).name / str(len(prefix))
                folder = claude(home / prefix / "Claude", [{"name": "desktop"}])
                skill(folder, "desktop")
                with patch.object(sys, "platform", platform):
                    result = health.Audit(home).run()
                    agents = platform_utils.detect_ecosystem(home)
                self.assertEqual(agents, ["Claude Desktop"])
                self.assertEqual(result["summary"]["entries"], 1)

    def test_claude_bad_manifest_and_traversal_preserve_valid_neighbors(self):
        folder = claude(
            self.home / ".config/Claude",
            [None, {"name": "../escaped"}, {"name": "good", "enabled": True}],
        )
        skill(folder, "good")
        skill(folder.parent, "escaped")
        write(folder.parent.parent / "bad/manifest.json", "{")
        result = self.run_audit()
        self.assertEqual([r["name"] for r in result["rows"]], ["good"])
        self.assertGreater(result["history"]["discovery_errors"], 0)

    def test_extension_index_and_declared_skills_only(self):
        entry, folder = extension(
            self.ext,
            [
                {"path": "./skills/one/SKILL.md", "when": "private condition"},
                {"path": "./skills/one/SKILL.md", "when": "other"},
                {"path": "./skills/two/SKILL.md"},
            ],
        )
        for name in ("one", "two", "unregistered"):
            skill(folder / "skills", name)
        _, old = extension(self.ext, [{"path": "old/SKILL.md"}], version="0.1")
        skill(old, "old")
        write(self.ext / "extensions.json", [entry])
        result = self.run_audit()
        self.assertEqual(result["history"]["discovery_errors"], 0)
        rows = {r["name"]: r for r in result["rows"]}
        self.assertEqual(set(rows), {"one", "two"})
        self.assertTrue(rows["one"]["conditional"])
        self.assertFalse(rows["two"]["conditional"])
        self.assertEqual(rows["one"]["clients"], ["VS Code"])
        self.assertEqual(rows["one"]["plugin"], "vendor.chat")
        self.assertIsNone(rows["one"].get("configured_enabled"))
        self.assertNotIn("private condition", json.dumps(result))
        self.assertEqual(result["summary"]["visibility_unknown"], 2)
        self.assertEqual(result["summary"]["usage_unknown"], 2)
        self.assertIn("VS Code", platform_utils.detect_ecosystem(self.home))

    def test_extension_profile_disabled_and_workspace_override(self):
        entry, folder = extension(self.ext, [{"path": "foo/SKILL.md", "when": "x"}])
        write(self.ext / "extensions.json", [entry])
        skill(folder, "foo")
        database = flags(self.code / "globalStorage", disabled=["Vendor.Chat"])
        original = database.read_bytes()
        workspace = self.home / "demo 项目"
        workspace.mkdir()
        store = self.code / "workspaceStorage/opaque"
        write(store / "workspace.json", {"folder": workspace.as_uri()})
        flags(store, enabled=["vendor.chat"])
        (row,) = self.run_audit()["rows"]
        self.assertIs(row["configured_enabled"], False)
        self.assertEqual(row["configuration_source"], "VS Code 默认配置")
        (local,) = self.run_audit(workspace=workspace)["rows"]
        self.assertIs(local["configured_enabled"], True)
        self.assertEqual(local["configuration_source"], "VS Code 工作区配置")
        self.assertTrue(local["conditional"])
        self.assertEqual(local["visibility"], "未知")
        self.assertEqual(database.read_bytes(), original)
        self.assertFalse(Path(str(database) + "-shm").exists())

    def test_mac_insiders_and_windows_default_profile_storage(self):
        for system, edition, cfg in (
            (
                "darwin",
                ".vscode-insiders",
                "Library/Application Support/Code - Insiders",
            ),
            ("win32", ".vscode", "AppData/Roaming/Code"),
        ):
            with self.subTest(system=system):
                home = self.home / system
                root = home / edition / "extensions"
                entry, folder = extension(root, [{"path": "x/SKILL.md"}])
                write(root / "extensions.json", [entry])
                skill(folder, "x")
                flags(home / cfg / "User/globalStorage", disabled=["vendor.chat"])
                with patch.object(sys, "platform", system):
                    (row,) = health.Audit(home).run()["rows"]
                self.assertIs(row["configured_enabled"], False)

    def test_unreadable_or_wal_state_never_infers_enabled(self):
        entry, folder = extension(self.ext, [{"path": "foo/SKILL.md"}])
        skill(folder, "foo")
        write(self.ext / "extensions.json", [entry])
        state = flags(self.code / "globalStorage", disabled=["vendor.chat"])
        wal = write(Path(str(state) + "-wal"), "active")
        for scenario in ("active", "corrupt"):
            with self.subTest(scenario=scenario):
                if scenario == "corrupt":
                    wal.unlink()
                    write(state, "bad database")
                (row,) = self.run_audit()["rows"]
                self.assertIsNone(row.get("configured_enabled"))
                self.assertEqual(row["visibility"], "未知")

    def test_extension_rejects_remote_traversal_and_bad_declarations(self):
        entry, folder = extension(
            self.ext,
            [
                None,
                {"path": "../out/SKILL.md"},
                {"path": r"..\out\SKILL.md"},
                {"path": "https://example.org/SKILL.md"},
                {"path": "good/SKILL.md"},
            ],
        )
        skill(folder, "good")
        skill(self.ext, "out")
        outside, old = extension(self.home, [{"path": "out/SKILL.md"}])
        skill(old, "out")
        bad = dict(outside, relativeLocation="../" + old.name)
        write(self.ext / "extensions.json", [bad, None, entry])
        result = self.run_audit()
        self.assertEqual([r["name"] for r in result["rows"]], ["good"])
        self.assertGreater(result["history"]["discovery_errors"], 0)

    def test_remote_registry_entries_do_not_activate_a_local_copy(self):
        entry, folder = extension(self.ext, [{"path": "test/SKILL.md"}])
        entry["location"] = {"scheme": "vscode-remote", "path": "/other"}
        skill(folder, "test")
        write(self.ext / "extensions.json", [entry])
        self.assertEqual(self.run_audit()["rows"], [])

    def test_absolute_registry_location_cannot_activate_a_stale_local_copy(self):
        entry, folder = extension(self.ext, [{"path": "x/SKILL.md"}])
        skill(folder, "x")
        for location in (
            {"scheme": "file", "authority": "server", "path": "/share/dir"},
            {"scheme": "file", "path": "/other/extensions/" + folder.name},
            {"scheme": "file", "path": "//server/share/" + folder.name},
            {"scheme": "file", "path": folder.as_posix() + "/nested"},
            {"scheme": "file", "path": "../" + folder.name},
        ):
            with self.subTest(location=location):
                index = dict(entry, location=location)
                del index["relativeLocation"]
                write(self.ext / "extensions.json", [index])
                self.assertEqual(self.run_audit()["rows"], [])
        entry["location"] = {"scheme": "file", "authority": "server"}
        write(self.ext / "extensions.json", [entry])
        self.assertEqual(self.run_audit()["rows"], [])

    def test_local_registry_path_and_migrated_relative_location(self):
        entry, folder = extension(self.ext, [{"path": "x/SKILL.md"}])
        skill(folder, "x")
        moved = folder.with_name(folder.name + "-target-platform")
        folder.rename(moved)
        uri_path = urlsplit(moved.as_uri()).path
        del entry["relativeLocation"]
        for path in (uri_path, moved.as_posix()):
            with self.subTest(path=path):
                entry["location"] = {"scheme": "file", "path": path}
                write(self.ext / "extensions.json", [entry])
                self.assertEqual(self.run_audit()["summary"]["entries"], 1)
        entry["relativeLocation"] = moved.name
        entry["location"] = {"scheme": "file", "path": "/previous/host/" + moved.name}
        write(self.ext / "extensions.json", [entry])
        self.assertEqual(self.run_audit()["summary"]["entries"], 1)

    def test_registry_package_mismatch_cannot_borrow_another_extension_switch(self):
        items = [{"path": "x/SKILL.md"}]
        entry, folder = extension(self.ext, items)
        skill(folder, "x")
        package = {
            "publisher": "VENDOR",
            "name": "Chat",
            "version": entry["version"],
            "contributes": {"chatSkills": items},
        }
        flags(self.code / "globalStorage", disabled=["vendor.chat"])
        write(self.ext / "extensions.json", [entry])
        for key in ("publisher", "name", "version"):
            with self.subTest(key=key):
                write(folder / "package.json", {**package, key: "other"})
                self.assertEqual(self.run_audit()["rows"], [])
        write(folder / "package.json", package)
        (row,) = self.run_audit()["rows"]
        self.assertIs(row["configured_enabled"], False)

    def test_bad_extension_does_not_mask_a_valid_one(self):
        entry, folder = extension(self.ext, [{"path": "./tests/example/SKILL.md"}])
        skill(folder / "tests", "example")
        bad, bad_folder = extension(self.ext, [], name="vendor.broken")
        write(bad_folder / "package.json", "{")
        write(self.ext / "extensions.json", [bad, entry])
        (row,) = self.run_audit()["rows"]
        self.assertEqual(row["name"], "example")

    def test_uninstalled_or_stale_package_is_not_a_scan_failure(self):
        stale, folder = extension(self.ext, [{"path": "stale/SKILL.md"}])
        skill(folder, "stale")
        (folder / "package.json").unlink()
        removed = dict(stale, relativeLocation="removed-1.2.0")
        write(self.ext / "extensions.json", [stale, removed])
        result = self.run_audit()
        self.assertEqual(result["rows"], [])
        self.assertEqual(result["history"]["discovery_errors"], 0)
        self.assertNotIn("VS Code", platform_utils.detect_ecosystem(self.home))

    def test_case_variants_need_matching_file_identity(self):
        entry, folder = extension(self.ext, [{"path": "demo/skill.md"}])
        real = skill(folder, "demo")
        write(self.ext / "extensions.json", [entry])
        alternate = real.with_name("skill.md")
        if not alternate.is_file():
            write(alternate, "unrelated document")
        result = self.run_audit()
        if real.samefile(alternate):
            self.assertEqual([r["name"] for r in result["rows"]], ["demo"])
        else:
            self.assertEqual(result["rows"], [])

    def test_unknown_switch_and_duplicate_conditions_are_not_enablement(self):
        declarations = [
            {"path": "a/SKILL.md", "when": "false"},
            {"path": "b/SKILL.md", "when": "some.context"},
            {"path": "b/SKILL.md"},
        ]
        entry, folder = extension(self.ext, declarations)
        for name in ("a", "b"):
            skill(folder, name)
        write(self.ext / "extensions.json", [entry])
        path = claude(
            self.home / ".config/Claude",
            [{"name": "c", "enabled": "false"}],
        )
        skill(path, "c")
        result = self.run_audit()
        rows = {r["name"]: r for r in result["rows"]}
        self.assertTrue(rows["a"]["conditional"])
        self.assertFalse(rows["b"]["conditional"])
        for row in rows.values():
            self.assertIsNone(row.get("configured_enabled"))
            self.assertEqual(row["history_status"], "unknown")
            self.assertEqual(row["visibility"], "未知")

    def test_mismatched_extension_name_retains_file_issue(self):
        entry, folder = extension(self.ext, [{"path": "./docs/SKILL.md"}])
        write(self.ext / "extensions.json", [entry])
        write(folder / "docs/SKILL.md", "---\nname: other\ndescription: Example\n---")
        (row,) = self.run_audit()["rows"]
        self.assertIn("vscode_name_mismatch", row["issue_codes"])
        self.assertEqual(row["visibility"], "未知")

    def test_workspace_disable_does_not_override_another_project(self):
        entry, folder = extension(self.ext, [{"path": "demo/SKILL.md"}])
        skill(folder, "demo")
        write(self.ext / "extensions.json", [entry])
        workspace = self.home / "project"
        workspace.mkdir()
        unrelated = self.home / "other"
        unrelated.mkdir()
        store = self.code / "workspaceStorage/opaque"
        write(store / "workspace.json", {"folder": workspace.as_uri()})
        flags(store, disabled=["vendor.chat"])
        (current,) = self.run_audit(workspace=workspace)["rows"]
        (other,) = self.run_audit(workspace=unrelated)["rows"]
        self.assertIs(current["configured_enabled"], False)
        self.assertIsNone(other.get("configured_enabled"))

    def test_desktop_discovery_respects_explicit_home(self):
        paths = {"XDG_CONFIG_HOME": str(self.home / "elsewhere")}
        folder = claude(self.home / "elsewhere/Claude", [{"name": "isolated"}])
        skill(folder, "isolated")
        with (
            patch.object(sys, "platform", "linux"),
            patch.object(Path, "home", return_value=self.home),
            patch.dict(os.environ, paths, clear=True),
            patch.object(platform_utils, "client_path", return_value=None),
        ):
            self.assertNotIn(
                "Claude Desktop", platform_utils.detect_ecosystem(self.home)
            )
            self.assertIn("Claude Desktop", platform_utils.detect_ecosystem())
            self.assertEqual(len(health.Audit(self.home).run()["rows"]), 0)
            clean = health.Audit(use_cache=False)
            health_desktop.discover_desktop(clean)
            self.assertEqual(len(clean.files), 1)

    def test_cursor_trace_is_not_detection(self):
        (self.home / ".cursor").mkdir(parents=True)
        self.assertNotIn("Cursor", platform_utils.detect_ecosystem(self.home))
        self.assertIn("Cursor", platform_utils.environment_traces(self.home))
        skill(self.home / ".cursor/skills-cursor", "known")
        self.assertIn("Cursor", platform_utils.detect_ecosystem(self.home))
        self.assertNotIn("Cursor", platform_utils.environment_traces(self.home))

    def test_cursor_on_path_without_skill_directory(self):
        with (
            patch.object(Path, "home", return_value=self.home),
            patch.dict(os.environ, {}, clear=True),
            patch.object(
                platform_utils,
                "client_path",
                side_effect=lambda name: "app" if name == "cursor" else None,
            ),
        ):
            self.assertIn("Cursor", platform_utils.detect_ecosystem())
            self.assertNotIn("Cursor", platform_utils.environment_traces())
