"""Offline audit contract. All files are synthetic and scoped to a temporary home."""

import datetime as dt
import tempfile
import unittest
from pathlib import Path

import run30  # noqa: F401  Register the local scripts directory.

# isort: split
import optimize
from local_profile import profile

import health


class MetricsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.audit = health.Audit(self.home)
        self.today = dt.date.today().isoformat()

    def skill(self, folder, name="demo", desc="Test description", body="", declared=""):
        p = self.home / folder / name / "SKILL.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            f"---\nname: {declared or name}\ndescription: {desc}\n---\n{body}", "utf8"
        )
        return p

    def test_mixed_case_alias_needs_file_identity(self):
        from unittest.mock import patch

        self.audit.alias = {"/work/skills/demo/SKILL.md": "demo"}
        with patch.object(Path, "samefile", return_value=True) as same:
            self.assertEqual(self.audit.path_key("/work/skills/DEMO/Skill.md"), "demo")
            same.assert_called_once()
            same.reset_mock()
            self.assertIsNone(self.audit.path_key("/unrelated/Skill.md"))
            same.assert_not_called()
        with patch.object(Path, "samefile", return_value=False):
            self.assertIsNone(self.audit.path_key("/work/skills/Demo/SKILL.md"))
        with patch.object(Path, "samefile", side_effect=PermissionError):
            self.assertIsNone(self.audit.path_key("/work/skills/Demo/SKILL.md"))

    def test_system_entries_with_matching_documents_stay_distinct(self):
        for root in ("vendor-a", "vendor-b"):
            self.audit.add(self.skill(root), "系统", "Codex")
        self.assertEqual(len(self.audit.files), 2)
        for root in ("antigravity-cli", "antigravity"):
            path = self.skill(f".gemini/{root}/builtin/skills")
            path.with_name("tool.py").write_text(root, encoding="utf8")
        report = health.Audit(self.home).run()
        self.assertEqual(report["summary"]["entries"], 2)

    def test_omission_is_not_overflow(self):
        f = self.skill(".agents/skills")
        self.audit.desktop = (self.today, [f])
        self.audit.codex_vis.update(
            omit_descriptions=True, used_tokens=20, budget_tokens=5440
        )
        a = self.audit.run()
        self.assertFalse(a["budget"]["overflow_confirmed"])
        self.assertEqual(a["summary"]["no_desc"], 1)
        self.assertEqual(a["summary"]["listed"], 1)
        self.assertIsNone(a["budget"]["recovery_plan"])
        self.assertNotIn("超限", a["optimization"]["value_summary"])
        self.assertNotEqual(a["rows"][0]["suggestion"], "需先修可见性")

    def test_shared_visibility_keeps_both_clients(self):
        f = self.skill(".agents/skills")
        self.audit.desktop = (self.today, [self.skill(".codex/skills", "other")])
        self.audit.agy_desktop = (self.today, [f])
        r = next(r for r in self.audit.run()["rows"] if r["name"] == "demo")
        self.assertEqual(r["visibility_by_client"]["Antigravity"], "可见")
        self.assertEqual(r["visibility_by_client"]["Codex"], "未在最近清单")
        self.assertEqual(r["visibility"], "可见")

    def test_lookup_respects_client_and_name(self):
        self.skill(".codex/skills", declared="actual")
        self.audit.events = [
            ("Claude Code", "s", self.today, "demo", "显式调用"),
            ("Codex", "s", self.today, "actual", "显式注入"),
        ]
        a = self.audit.run()
        self.assertEqual(a["rows"][0]["evidence"], {"Codex · 显式注入": 1})
        self.assertEqual(a["history"]["unresolved_events"], 1)
        self.skill(".claude/skills")
        other = health.Audit(self.home)
        other.events = self.audit.events
        self.assertEqual(other.run()["summary"]["recent"], 2)

    def test_project_and_other_workspace_do_not_mix(self):
        ws = self.home / "project"
        self.skill("project/.claude/skills")
        x = health.Audit(self.home, workspace=ws)
        x.events = [
            (
                "Claude Code",
                "other",
                self.today,
                "demo",
                "显式调用",
                str(self.home / "elsewhere"),
            ),
            ("Claude Code", "local", self.today, "demo", "显式调用", str(ws)),
        ]
        self.assertEqual(x.run()["rows"][0]["sessions"], 1)

    def test_foreign_plugin_does_not_repair_codex(self):
        x = self.audit
        x.add(self.skill(".codex/skills", "cod", "a" * 1000), "个人", "Codex")
        x.add(
            self.skill("foreign", "cla", "汉" * 130),
            "插件",
            "Claude Code",
            "only-claude",
        )
        x.codex_vis.update(budget_tokens=60)
        a = x.summarize()
        self.assertEqual(a["budget"]["top_plugins"], [])
        self.assertIsNone(a["budget"]["recovery_plan"])
        self.assertFalse(a["cleanup_plan"]["unused_plugins"])
        r = next(r for r in a["rows"] if r["name"] == "cod")
        self.assertLessEqual(r["savable_tokens"], r["est_tokens"])
        self.assertEqual(a["optimization"]["token_savings"]["total"], 0)

    def test_plugin_id_not_merged(self):
        x = self.audit
        for c in ("Claude Code", "Codex"):
            x.add(self.skill(c), "插件", c, "same")
        a = x.summarize()
        self.assertEqual(len(a["plugins"]), 2)
        self.assertFalse(any(self.home.name in name for name in a["plugins"]))
        self.assertEqual(a["budget"]["top_plugins"][0]["count"], 1)

    def test_unsupported_is_unknown(self):
        self.skill(".cursor/skills")
        a = self.audit.run()
        self.assertEqual(a["summary"]["usage_unknown"], 1)
        self.assertEqual(a["summary"]["no_trace"], 0)

    def test_activity_cutoff(self):
        self.skill(".codex/skills")

        def day(n):
            return (dt.date.today() - dt.timedelta(days=n)).isoformat()

        self.audit.events = [
            ("Codex", sid, day(n), "demo", "读取成功")
            for sid, n in (("a", 0), ("a", 0), ("b", 29), ("c", 30), ("d", -1))
        ]
        r = self.audit.run()["rows"][0]
        self.assertEqual(
            (r["recent"], r["sessions"], r["reads"], r["last"]), (2, 3, 4, self.today)
        )

    def test_quality_is_client_specific(self):
        f = self.skill(".claude/skills")
        f.write_text("---\nuser-invocable: true\n---\nFriendly replies", "utf8")
        self.skill(
            ".agents/skills",
            "pet",
            body="Copy accepted output to `references/canonical-base.png`.",
        )
        self.assertEqual(self.audit.run()["summary"]["file_issues"], 0)

    def test_single_file_is_not_a_movable_directory(self):
        f = self.home / "skills/review.md"
        f.parent.mkdir()
        f.write_text("---\nname: review\ndescription: Review\n---", "utf8")
        self.audit.add(f, "个人", "OpenCode", details=profile(f, single_file=True))
        a = self.audit.summarize()
        self.assertEqual(a["rows"][0]["name"], "review")
        self.assertFalse(optimize.plan_disable(a, names=["review"])["moves"])

    def test_different_scripts_exclude_duplicate(self):
        for prefix in (".agents", ".codex"):
            f = self.skill(prefix + "/skills")
            (f.parent / "app.py").write_text(prefix, "utf8")
        a = self.audit.run()
        self.assertFalse(optimize.plan_disable(a, duplicates=True)["moves"])
        self.assertFalse(optimize.plan_disable(a, names=["demo"])["moves"])

    def test_scope_change(self):
        self.skill("repo/.agents/skills")
        a = health.Audit(self.home, workspace=self.home / "repo").run()
        b = self.audit.run()
        change = health.diff_audits(a, b)
        self.assertFalse(change["comparable"])
        self.assertFalse(change["removed"])

    def test_count_before_display_limit(self):
        for i in range(16):
            for s in "ab":
                self.skill(
                    ".codex/skills", f"group{i}{s}", f"foo{i} bar{i} baz{i} buz{i}"
                )
        a = self.audit.run()
        self.assertEqual(a["summary"]["overlap_groups"], 16)
        self.assertEqual(len(a["overlap_groups"]), 15)

    def test_dashboard_exposes_coverage_and_policy(self):
        import dashboard

        self.skill(".cursor/skills")
        a = self.audit.run()
        a["rows"][0]["configured_enabled"] = False
        payload = dashboard.report_data(a)
        row = next(iter(payload["rows"]))
        self.assertEqual(payload["schema"], 2)
        self.assertEqual(row["history_status"], "unknown")
        self.assertFalse(row["configured_enabled"])
        self.assertEqual(row["visibility_by_client"]["Cursor"], "未知")

    def test_disabled_rows_excluded_from_candidates(self):
        self.skill(".codex/skills")
        self.audit.discover()
        next(iter(self.audit.files.values()))["configured_enabled"] = False
        a = self.audit.summarize()
        self.assertEqual(a["budget"]["estimated_full_tokens"], 0)
        self.assertEqual(a["summary"]["entries"], 1)

    def test_plugin_share_only_counts_enabled_codex_candidates(self):
        x = self.audit
        for name in ("one", "two"):
            x.add(
                self.skill("plugin", name, declared="same", body=name),
                "插件",
                "Codex",
                "suite",
            )
        next(iter(x.files.values()))["configured_enabled"] = False
        a = x.summarize()
        self.assertEqual(a["budget"]["top_plugins"][0]["share_pct"], 100)
        self.assertEqual(
            a["visibility"]["codex"]["estimated_full_tokens"],
            a["budget"]["estimated_full_tokens"],
        )
        self.assertEqual([r["namesakes"] for r in a["rows"]], [2, 2])
        self.assertEqual(a["summary"]["unique_names"], 2)

    def test_catalog_uses_historical_path_without_adding_stale_plugin_version(self):
        base = ".codex/plugins/cache/reg/pack/"
        old = self.skill(base + "1/skills")
        self.skill(base + "2/skills")
        (self.home / ".codex/config.toml").write_text(
            '[plugins."pack@reg"]\nenabled=true\n', "utf8"
        )
        self.audit.desktop = (self.today, [old])
        a = self.audit.run()
        self.assertEqual(a["summary"]["entries"], 1)
        self.assertEqual(a["visibility"]["codex"]["catalog_rows"], 1)

    def test_live_codex_rollout_beats_archived_copy(self):
        import json

        target = self.skill(".codex/skills").as_posix()
        meta = json.dumps(
            dict(type="session_meta", payload=dict(id="abc", cwd=str(self.home)))
        )
        for sub in ("sessions", "archived_sessions"):
            file = self.home / ".codex" / sub / "s.jsonl"
            file.parent.mkdir()
            data = [meta]
            if sub == "sessions":
                data.append(
                    json.dumps(
                        dict(
                            type="response_item",
                            timestamp=self.today,
                            payload=dict(
                                type="message",
                                role="developer",
                                content=[
                                    dict(
                                        text="Available skills\n"
                                        f"- demo: (file: {target})"
                                    )
                                ],
                            ),
                        )
                    )
                )
            file.write_text("\n".join(data), "utf8")
        self.assertEqual(self.audit.run()["summary"]["desktop"], 1)
