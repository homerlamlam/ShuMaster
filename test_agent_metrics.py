"""Regression contract for scoped, cross-client statistics."""

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path, PureWindowsPath
from unittest.mock import patch

import run30  # noqa: F401

# isort: split
import agy_storage
import dashboard
import health
import web_report


class AgentMetricsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.today = dt.date.today().isoformat()
        self.a = health.Audit(self.home)

    def skill(self, folder, name="demo"):
        p = self.home / folder / name / "SKILL.md"
        p.parent.mkdir(parents=True)
        p.write_text(f"---\nname: {name}\ndescription: Test.\n---\n", "utf8")
        return p

    def test_catalog_union_counts_actual_matches_once_and_separates_sources(self):
        shared = self.skill(".agents/skills")
        cli = self.skill(".gemini/antigravity-cli/builtin/skills", "mirror")
        desktop = self.skill(".gemini/antigravity/builtin/skills", "mirror")
        only = self.skill(".gemini/antigravity/builtin/skills", "unique")
        self.a.desktop = (self.today, [shared])
        self.a.discover()
        self.a.agy_snapshots = {
            "cli": (self.today, [cli, shared]),
            "desktop": (
                self.today,
                [desktop, shared, only, self.home / "gone/SKILL.md"],
            ),
        }
        self.a.agy_desktop = self.a.agy_snapshots["desktop"]
        self.a.agy_snapshot_metrics = {"desktop": {"catalog_chars": 1234}}
        audit = self.a.summarize()
        info = audit["visibility"]["antigravity"]
        self.assertEqual(info["catalog_rows"], 3)
        self.assertEqual(info["sources"]["desktop"]["catalog_rows"], 4)
        self.assertEqual(info["sources"]["desktop"]["matched_entries"], 3)
        self.assertEqual(info["sources"]["desktop"]["catalog_chars"], 1234)
        self.assertEqual(info["sources"]["cli"]["matched_entries"], 2)
        self.assertEqual(audit["summary"]["listed"], 3)
        self.assertEqual(audit["summary"]["resolved_files"], 4)
        self.assertEqual(audit["agent_metrics"]["Antigravity"]["listed"], 3)
        self.assertEqual(audit["agent_metrics"]["Codex"]["listed"], 1)
        self.assertIsNone(audit["agent_metrics"]["Gemini CLI"]["listed"])

    def test_activity_is_attributed_to_reader_not_to_every_installation_source(self):
        shared = self.skill(".agents/skills")
        external = self.skill(".codex/skills", "outside")
        self.a.discover()
        old = (dt.date.today() - dt.timedelta(days=30)).isoformat()
        self.a.events = [
            ("Codex", "c", self.today, health.norm(shared), "读取成功"),
            ("Codex", "c", self.today, health.norm(shared), "读取成功"),
            ("Antigravity", "desktop:1", self.today, health.norm(shared), "读取成功"),
            ("Antigravity", "desktop:1", self.today, health.norm(external), "读取成功"),
            ("Antigravity", "cli:1", old, health.norm(shared), "读取成功"),
        ]
        self.a.stats["Codex"]["scanned"] = self.a.stats["Antigravity"]["scanned"] = 1
        audit = self.a.summarize()
        self.assertEqual(audit["summary"]["recent"], 2)
        self.assertEqual(audit["summary"]["recent_reads"], 4)
        self.assertEqual(audit["summary"]["recent_sessions"], 2)
        agents = audit["agent_metrics"]
        self.assertEqual(agents["Codex"]["recent"], 1)
        self.assertEqual(agents["Codex"]["recent_reads"], 2)
        self.assertEqual(agents["Antigravity"]["recent"], 2)
        self.assertEqual(agents["Antigravity"]["entries"], 1)
        self.assertEqual(agents["Antigravity"]["recent_external"], 1)
        self.assertEqual(agents["Antigravity"]["recent_sessions"], 1)
        self.assertEqual(
            agents["Antigravity"]["surfaces"]["desktop"]["recent_reads"], 2
        )
        self.assertEqual(agents["Antigravity"]["surfaces"]["cli"]["recent_reads"], 0)
        self.assertIsNone(agents["Gemini CLI"]["recent"])
        row = next(x for x in audit["rows"] if x["name"] == "demo")
        self.assertEqual(row["recent"], 2)
        self.assertEqual(row["recent_reads"], 3)
        self.assertEqual(row["recent_reads_by_client"], {"Codex": 2, "Antigravity": 1})
        self.assertNotIn("_receipt_prefix", json.dumps(audit))
        self.assertNotIn("desktop:1", json.dumps(audit))

    def test_cli_history_cannot_supply_a_desktop_only_inventory_or_activity(self):
        shared = self.skill(".agents/skills")
        self.skill(".gemini/antigravity/builtin/skills", "editor")
        self.skill(".gemini/antigravity-cli/builtin/skills", "terminal")
        self.a.discover()
        self.a.stats["Antigravity"]["scanned"] = 1
        self.a.agy_surface_sessions = {"cli": 1}
        self.a.agy_snapshots = {"cli": (self.today, [shared])}
        self.a.agy_desktop = self.a.agy_snapshots["cli"]
        report = self.a.summarize()
        rows = {r["name"]: r for r in report["rows"]}
        self.assertEqual(rows["editor"]["visibility"], "未知")
        self.assertEqual(rows["editor"]["history_status"], "unknown")
        self.assertEqual(rows["terminal"]["history_status"], "no_trace")
        self.assertEqual(rows["terminal"]["visibility"], "未在最近清单")
        surfaces = report["agent_metrics"]["Antigravity"]["surfaces"]
        self.assertEqual(surfaces["cli"]["entries"], 2)
        self.assertEqual(surfaces["desktop"]["entries"], 2)
        self.assertIsNone(surfaces["desktop"]["recent"])
        self.assertIsNone(surfaces["desktop"]["listed"])

    def test_only_one_surface_has_history_or_a_snapshot(self):
        common = self.skill(".gemini/config/skills", "common")
        for root, label in (("antigravity", "desktop"), ("antigravity-cli", "cli")):
            for index, relative in enumerate(
                ("skills", "plugins/p/skills", "builtin/plugins/p/skills")
            ):
                self.skill(f".gemini/{root}/{relative}", f"{label}-{index}")
        for active, missing in (("cli", "desktop"), ("desktop", "cli")):
            with self.subTest(active=active):
                a = health.Audit(self.home)
                a.discover()
                a.stats["Antigravity"]["scanned"] = 1
                a.agy_surface_sessions = {active: 1}
                a.agy_snapshots = {active: (self.today, [common])}
                a.agy_desktop = a.agy_snapshots[active]
                report = a.summarize()
                metrics = report["agent_metrics"]["Antigravity"]
                self.assertEqual(metrics["entries"], 7)
                surfaces = metrics["surfaces"]
                self.assertEqual(surfaces[active]["entries"], 4)
                self.assertEqual(surfaces[missing]["entries"], 4)
                self.assertIsNone(surfaces[missing]["listed"])
                self.assertIsNone(surfaces[missing]["recent"])
                for row in report["rows"]:
                    if row["name"].startswith(missing):
                        self.assertEqual(row["visibility"], "未知")
                        self.assertEqual(row["history_status"], "unknown")
                    elif row["name"].startswith(active):
                        self.assertEqual(row["visibility"], "未在最近清单")
                        self.assertEqual(row["history_status"], "no_trace")

    def test_surface_uses_discovery_roots_not_resolved_link_targets(self):
        target = self.skill("shared-store")
        cli = self.home / ".gemini/antigravity-cli/skills/demo/SKILL.md"
        desktop = self.home / ".gemini/antigravity/skills/demo/SKILL.md"
        other = self.skill(".gemini/antigravity/skills", "editor")
        self.a.add(target, "个人", "Codex")
        self.a.add(cli, "个人", "Antigravity", canonical=target)
        self.a.add(other, "个人", "Antigravity")
        surface = self.a.summarize()["agent_metrics"]["Antigravity"]["surfaces"]
        self.assertEqual(surface["cli"]["entries"], 1)
        self.assertEqual(surface["desktop"]["entries"], 1)
        self.a.add(desktop, "个人", "Antigravity", canonical=target)
        self.a.agy_surface_sessions = {"cli": 1}
        surface = self.a.summarize()["agent_metrics"]["Antigravity"]["surfaces"]
        self.assertEqual(surface["cli"]["entries"], 1)
        self.assertEqual(surface["desktop"]["entries"], 2)

    def test_windows_extended_paths_still_match_builtin_mirror_roots(self):
        self.a.agy = PureWindowsPath("C:/home/.gemini/antigravity-cli")
        root = PureWindowsPath("//?/C:/home/.gemini")
        cli = root / "antigravity-cli/builtin/skills/long-name/SKILL.md"
        desktop = root / "antigravity/builtin/skills/long-name/SKILL.md"
        row = {"hash": "same", "links": []}
        with patch.object(
            PureWindowsPath, "iterdir", create=True, side_effect=[[cli], [desktop]]
        ):
            self.assertIsNone(self.a._builtin_mirror(cli, row, "first"))
            self.assertEqual(self.a._builtin_mirror(desktop, row, "other"), "first")

    def test_extension_configuration_is_not_a_snapshot_or_a_benchmark_target(self):
        p = self.skill("contributed")
        self.a.add(p, "插件", "VS Code", "example")
        next(iter(self.a.files.values())).update(
            configured_enabled=False,
            configuration_source="VS Code 默认配置",
            conditional=True,
        )
        audit = self.a.summarize()
        row = audit["rows"][0]
        self.assertEqual(
            (row["visibility"], row["history_status"]), ("未知", "unknown")
        )
        self.assertNotIn("VS Code", audit["budget"]["by_client_tokens"])
        metrics = audit["agent_metrics"]["VS Code"]
        self.assertEqual(
            (metrics["entries"], metrics["disabled"], metrics["conditional"]), (1, 1, 1)
        )
        self.assertIsNone(metrics["recent"])
        self.assertIsNone(metrics["listed"])
        view = next(dashboard.report_rows([row]))
        self.assertNotIn("benchmark_key", view)
        self.assertEqual(view["configuration_source"], "VS Code 默认配置")
        self.assertTrue(view["conditional"])
        self.assertFalse(audit["cleanup_plan"]["unused_plugins"])
        with (
            patch("platform_utils.detect_ecosystem", return_value=[]),
            patch(
                "platform_utils.environment_traces",
                return_value=["Cursor"],
                create=True,
            ),
            patch("web_report.detect", return_value=[]),
        ):
            summary = web_report.summary(self.home, audit)
        self.assertEqual(summary["environment_traces"], ["Cursor"])
        self.assertEqual(summary["agent_metrics"], audit["agent_metrics"])

    def test_changed_parser_scope_rejects_old_deltas(self):
        report = self.a.summarize()
        old = json.loads(json.dumps(report))
        del old["scope"]["parser_version"]
        self.assertFalse(health.diff_audits(old, report)["comparable"])

    def test_minimal_python_without_sqlite_keeps_catalog_scan_available(self):
        path = self.home / "empty.db"
        path.touch()
        with patch.dict(sys.modules, {"sqlite3": None}):
            self.assertTrue(
                agy_storage.read_snapshot(path, lambda _: {})["unsupported"]
            )
            self.skill(".agents/skills")
            self.assertEqual(self.a.run()["summary"]["entries"], 1)

    def test_outside_inventory_reads_are_separate_from_mapped_events(self):
        self.a.stats["Antigravity"]["scanned"] = 1
        outside = health.norm(self.home / "elsewhere/demo/SKILL.md")
        self.a.events = [
            ("Antigravity", "desktop:a", self.today, outside, "读取成功"),
            ("Antigravity", "desktop:a", self.today, outside, "读取线索"),
            ("Antigravity", "desktop:a", "", outside, "读取成功"),
        ]
        audit = self.a.summarize()
        self.assertEqual(audit["summary"]["recent_reads"], 0)
        self.assertEqual(
            audit["agent_metrics"]["Antigravity"]["recent_unmapped_reads"], 1
        )
        self.assertEqual(audit["history"]["unresolved_events"], 3)
