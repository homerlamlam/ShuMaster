"""Audit invariants and cross-client regressions, using isolated local homes."""

import datetime as dt
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run30  # noqa: F401  Register the local scripts directory.

# isort: split
import dashboard
import optimize
import scan_cache
import skill_choice
import web_report

import health


class AuditContractTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve() / "模拟 用户 (demo)"
        self.today = dt.date.today()
        self.audit = health.Audit(self.home)

    def day(self, age=0):
        return (self.today - dt.timedelta(days=age)).isoformat()

    def skill(self, folder, name="demo", desc="Sample text"):
        f = self.home / folder / name / "SKILL.md"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f"---\nname: {name}\ndescription: {desc}\n---\n", "utf8")
        return f

    def dense_codex(self, f):
        audit = self.audit
        audit.stats["Codex"]["scanned"] = 100
        audit.client_dates["Codex"].extend(self.day(i) for i in range(100))
        audit.desktop = (self.day(), [f])
        audit.codex_vis["descriptions_present"] = True
        return audit

    def test_plugin_installed_today_is_not_a_stale_candidate(self):
        f = self.skill(".codex/plugins/cache/market/new/1/skills")
        report = self.dense_codex(f).run()
        self.assertFalse(report["cleanup_plan"]["unused_plugins"])
        self.assertFalse(report["plugins"]["new"]["reviewable"])

    def test_plugin_with_an_omission_has_no_cleanup_recommendation(self):
        f = self.skill(".codex/plugins/cache/market/partial/1/skills")
        old = dt.datetime.now().timestamp() - 120 * 86400
        os.utime(f, (old, old))
        audit = self.dense_codex(f)
        audit.codex_vis["omitted_count"] = 1
        result = audit.run()
        self.assertTrue(result["budget"]["overflow_confirmed"])
        self.assertFalse(result["cleanup_plan"]["unused_plugins"])

    def test_old_personal_entry_requires_continuous_same_client_coverage(self):
        f = self.skill(".codex/skills")
        old = dt.datetime.now().timestamp() - 120 * 86400
        os.utime(f, (old, old))
        self.assertEqual(self.dense_codex(f).run()["summary"]["disable_candidates"], 1)
        for mode in ("gap", "unresolved", "unsupported", "unrelated", "lead"):
            with self.subTest(mode=mode):
                self.audit = health.Audit(self.home)
                audit = self.dense_codex(f)
                if mode == "gap":
                    audit.client_dates["Codex"] = [self.day(120), self.day()]
                elif mode == "unresolved":
                    audit.events.append(
                        ("Codex", "1", self.day(), "missing", "显式注入")
                    )
                elif mode == "unsupported":
                    audit.stats["Codex"]["unsupported"] = 1
                elif mode == "unrelated":
                    audit.client_dates["Claude Code"] = audit.client_dates.pop("Codex")
                else:
                    audit.events.append(("Codex", "1", self.day(), str(f), "读取线索"))
                self.assertFalse(audit.run()["cleanup_plan"]["personal_moves"])

    def test_scope_does_not_borrow_other_project_history(self):
        project = self.home / "repo"
        self.skill("repo/.codex/skills")
        log = self.home / ".codex/sessions/a.jsonl"
        log.parent.mkdir(parents=True)
        for cwd, expected in (
            (self.home / "elsewhere", "unknown"),
            (project / "src", "no_trace"),
        ):
            with self.subTest(cwd=cwd):
                meta = dict(id="a", cwd=str(cwd), timestamp=self.day())
                log.write_text(
                    json.dumps(dict(type="session_meta", payload=meta)), "utf8"
                )
                report = health.Audit(self.home, workspace=project).run()
                self.assertEqual(report["rows"][0]["history_status"], expected)

    def test_parent_segments_do_not_escape_project_scope(self):
        ws = self.home / "repo"
        self.skill("repo/.claude/skills")
        audit = health.Audit(self.home, workspace=ws)
        audit.events = [
            (
                "Claude Code",
                "1",
                self.day(),
                "demo",
                "显式调用",
                str(ws / ".." / "elsewhere"),
            )
        ]
        self.assertEqual(audit.run()["history"]["unresolved_events"], 1)

    def test_client_estimate_and_disabled_entries(self):
        self.skill(".agents/skills", "shared")
        self.skill(".codex/skills", "disabled", "a" * 300)
        (self.home / ".codex/config.toml").write_text(
            '[[skills.config]]\nname="disabled"\nenabled=false\n', "utf8"
        )
        report = self.audit.run()
        estimate = report["budget"]["estimated_full_tokens"]
        self.assertEqual(estimate, health.estimate_catalog_tokens(report["rows"]))
        self.assertEqual(estimate, report["budget"]["by_client_tokens"]["Codex"])
        self.assertNotIn("共享", report["budget"]["by_client_tokens"])
        self.assertEqual(report["summary"]["entries"], 2)

    def test_overlap_members_preserve_leads_and_unknown(self):
        for name in ("alpha", "beta"):
            self.skill(".codex/skills", name, "render movie script audio")
        self.audit.events = [("Codex", "s", self.day(), "alpha", "读取线索")]
        report = self.audit.run()
        (group,) = dashboard.report_data(report)["overlap_groups"]
        self.assertEqual(group["unused_count"], 0)
        self.assertEqual(
            {m["history_status"] for m in group["members"]}, {"lead", "unknown"}
        )

    def test_scan_errors_do_not_claim_removal(self):
        self.skill(".codex/skills")
        before = self.audit.run()
        after = health.Audit(self.home)
        after.errors = 1
        change = health.diff_audits(before, after.summarize())
        self.assertFalse(change["removed"])
        self.assertFalse(change["comparable"])

    def test_nested_repository_boundary_change_is_not_removal(self):
        root = self.home / "repo"
        f = self.skill("repo/.claude/skills")
        ws = root / "sub"
        ws.mkdir()
        (root / ".git").mkdir()
        before = health.Audit(self.home, workspace=ws).run()
        (ws / ".git").mkdir()
        after = health.Audit(self.home, workspace=ws).run()
        self.assertTrue(f.is_file())
        self.assertEqual(
            (before["summary"]["entries"], after["summary"]["entries"]), (1, 0)
        )
        diff = health.diff_audits(before, after)
        self.assertFalse(diff["removed"])
        self.assertFalse(diff["comparable"])

    def test_backfill_is_not_a_new_use(self):
        self.skill(".codex/skills")
        before = self.audit.run()
        before["date"] = self.day(2)
        after = health.Audit(self.home)
        after.events = [("Codex", "s", self.day(20), "demo", "显式注入")]
        change = health.diff_audits(before, after.run())
        self.assertFalse(change["newly_used"])
        self.assertEqual(change["newly_observed"][0]["name"], "demo")

    def test_legacy_saved_scan_cannot_restore_savings_claims(self):
        self.skill(".codex/skills")
        old = self.audit.run()
        old.pop("schema")
        old["optimization"] = dict(
            value_summary="预计可收回 900", token_savings=dict(total=900)
        )
        old["cleanup_plan"] = {"unused_plugins": [{"plugin": "old"}]}
        with (
            patch("web_report.detect", return_value=[]),
            patch("platform_utils.detect_ecosystem", return_value=[]),
        ):
            data = web_report.summary(self.home, old)
        self.assertNotIn("900", data["optimization_summary"]["value_summary"])
        self.assertEqual(data["cleanup_plan_counts"]["unused_plugins"], 0)
        self.assertFalse(optimize.build_optimization_plan(old)["actions"])

    def test_changed_or_disabled_copies_are_not_equivalent(self):
        f = self.skill("one/skills")
        g = self.skill("two/skills")
        for path in (f, g):
            self.audit.add(path, "个人", "Codex")
        report = self.audit.summarize()
        self.assertEqual(
            len(optimize.plan_disable(report, duplicates=True)["moves"]), 1
        )
        report["rows"][0]["configured_enabled"] = False
        self.assertFalse(optimize.plan_disable(report, duplicates=True)["moves"])
        del report["rows"][0]["configured_enabled"]
        g.write_text("changed after scan", "utf8")
        self.assertFalse(optimize.plan_disable(report, duplicates=True)["moves"])

    def test_link_names_resolve_only_for_their_client(self):
        f = self.skill(".agents/skills")
        alias = self.home / ".claude/skills/other"
        alias.parent.mkdir(parents=True)
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(f.parent), str(alias))
        else:
            alias.symlink_to(f.parent, target_is_directory=True)
        self.audit.events = [
            ("Claude Code", "a", self.day(), "other", "显式调用"),
            ("Codex", "b", self.day(), "other", "显式调用"),
        ]
        report = self.audit.run()
        self.assertEqual(report["summary"]["resolved_files"], 1)
        (row,) = report["rows"]
        self.assertEqual(row["evidence"], {"Claude Code · 显式调用": 1})
        self.assertEqual(report["history"]["unresolved_events"], 1)
        self.assertFalse(optimize.plan_disable(report, names=["demo"])["moves"])

    def test_same_size_log_replacement_and_partial_cache_reparse(self):
        log = self.home / ".codex/sessions/a.jsonl"
        log.parent.mkdir(parents=True)
        entry = json.dumps(dict(type="session_meta", payload=dict(id="first")))
        log.write_text(entry, "utf8")
        cache = self.home / "cache.json"

        def replay():
            audit = health.Audit(self.home)
            audit._cache = scan_cache.ScanCache(path=cache)
            audit.run()
            return audit.seen

        self.assertEqual(replay(), {"first"})
        original = log.stat()
        alt = log.with_suffix(".new")
        alt.write_text(entry.replace("first", "other"), "utf8")
        os.utime(alt, ns=(original.st_atime_ns, original.st_mtime_ns))
        alt.replace(log)
        self.assertEqual(replay(), {"other"})
        saved = json.loads(cache.read_bytes())
        del next(iter(saved["files"].values()))["data"]["thread"]
        cache.write_text(json.dumps(saved), "utf8")
        self.assertEqual(replay(), {"other"})

    def test_mixed_catalog_rendering_keeps_individual_description_flags(self):
        f = self.skill(".agents/skills", "first")
        g = self.skill(".agents/skills", "second")
        catalog = (
            "### Available skills\n"
            f"- first: (file: {f.as_posix()})\n"
            f"- second: with description (file: {g.as_posix()})"
        )
        meta = dict(type="session_meta", payload=dict(id="demo"))
        payload = dict(type="message", role="developer", content=[dict(text=catalog)])
        event = dict(type="response_item", timestamp=self.day(), payload=payload)
        log = self.home / ".codex/sessions/test.jsonl"
        log.parent.mkdir(parents=True)
        log.write_text("\n".join(map(json.dumps, (meta, event))), "utf8")
        result = self.audit.run()
        counts = result["summary"]
        self.assertEqual(
            (counts["listed"], counts["visible"], counts["no_desc"]), (2, 1, 1)
        )
        self.assertFalse(result["budget"]["overflow_confirmed"])
        dashboard.build(self.home, result)
        page = (self.home / "index.html").read_text("utf8")
        data = json.loads(page.split('id="audit-data">')[1].split("</script>")[0])
        self.assertEqual(data["summary"], counts)
        self.assertEqual(
            [r["visibility"] for r in data["rows"]], ["去简介可见", "可见"]
        )

    def test_same_client_scope_coverage_cannot_be_synthesized_across_agents(self):
        f = self.skill(".agents/skills")
        old = dt.datetime.now().timestamp() - 150 * 86400
        os.utime(f, (old, old))
        self.audit.client_dates["Claude Code"].append(self.day(150))
        self.audit.agy_desktop = (self.day(), [f])
        result = self.audit.run()
        self.assertFalse(result["cleanup_plan"]["personal_moves"])
        self.assertEqual(result["rows"][0]["suggestion"], "继续观察")

    def test_mode_specific_roo_skills_are_not_replaceable_copies(self):
        for mode in ("code", "debug"):
            self.skill(".roo/skills-" + mode)
        report = self.audit.run()
        self.assertEqual(report["summary"]["entries"], 2)
        self.assertEqual(report["summary"]["duplicate_groups"], 1)
        self.assertFalse(optimize.plan_disable(report, duplicates=True)["moves"])
        self.assertNotIn(
            "duplicates", {a["kind"] for a in report["optimization"]["actions"]}
        )

    def test_legacy_dashboard_removes_operational_advice(self):
        self.skill(".codex/skills")
        legacy = self.audit.run()
        legacy.pop("schema")
        legacy["rows"][0].update(
            suggestion="可停用观察", disable_guide={"disable_path": "/old-advice"}
        )
        legacy["cleanup_plan"] = {"unused_plugins": [{"plugin": "old"}]}
        data = dashboard.report_data(legacy)
        (row,) = data["rows"]
        self.assertNotIn("disable_path", row)
        self.assertNotIn("suggestion", row)
        self.assertFalse(data["unused_plugins"])

    def test_benchmark_targets_use_raw_plugin_ids_not_presentation_labels(self):
        for client in ("Codex", "Claude Code"):
            f = self.skill(client + "/skills")
            self.audit.add(f, "插件", client, "suite")
        report = self.audit.summarize()
        rows = list(dashboard.report_data(report)["rows"])
        for row in rows:
            self.assertNotEqual(row["plugin"], "suite")
            self.assertEqual(row.get("plugin_id"), "suite")
            if row["clients"] == ["Codex"]:
                self.assertNotIn("benchmark_key", row)
            else:
                self.assertEqual(row["benchmark_key"], "suite:demo")
                self.assertEqual(
                    skill_choice.resolve(row["benchmark_key"], ["suite:demo"]),
                    "suite:demo",
                )

    def test_codex_benchmark_inventory_uses_the_directory_name(self):
        f = self.skill(".codex/skills", "folder")
        f.write_text("---\nname: actual\ndescription: local\n---", "utf8")
        row, = dashboard.report_data(self.audit.run())["rows"]
        self.assertEqual(row.get("benchmark_key"), "folder")

    def test_legacy_summary_keeps_activity_but_drops_actionable_claims(self):
        legacy = self.audit.run()
        legacy.pop("schema")
        recent = {"kind": "recent", "count": 2}
        legacy["headline"] = [recent, {"kind": "disable_candidates", "count": 1}]
        with patch("web_report.detect", return_value=[]), patch(
            "platform_utils.detect_ecosystem", return_value=[]
        ):
            data = web_report.summary(self.home, legacy)
        self.assertEqual(data["headline"], [recent])

    def test_qualified_target_never_switches_to_another_plugin(self):
        self.assertEqual(skill_choice.resolve("demo", ["suite:demo"]), "suite:demo")
        with self.assertRaises(ValueError):
            skill_choice.resolve("wrong:demo", ["suite:demo"])
        with self.assertRaises(ValueError):
            skill_choice.resolve("suite:demo", ["suite:demo", "suite:demo"])

    def test_mixed_results_partition_the_inventory(self):
        for name in ("used", "lead", "other"):
            self.skill(".claude/skills", name)
        self.skill(".cursor/skills", "unknown")
        self.audit.stats["Claude Code"]["scanned"] = 1
        self.audit.events = [
            ("Claude Code", "1", self.day(), "used", "显式调用"),
            ("Claude Code", "2", self.day(), "used", "读取线索"),
            ("Claude Code", "3", self.day(-1), "lead", "显式调用"),
        ]
        report = self.audit.run()
        s = report["summary"]
        self.assertEqual(
            [s[k] for k in ("used", "leads", "no_trace", "usage_unknown")], [1, 1, 1, 1]
        )
        self.assertEqual(
            s["entries"], s["listed"] + s["not_in_snapshot"] + s["visibility_unknown"]
        )
        self.assertEqual(s["listed"], s["visible"] + s["no_desc"])
        self.assertLessEqual(s["recent"], s["used"])
