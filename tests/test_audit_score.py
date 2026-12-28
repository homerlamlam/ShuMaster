"""Regression tests using only synthetic schema 2 audit payloads."""

import unittest

from scripts.audit_score import directory_info, score_audit


def skill(name="alpha", **fields):
    row = dict(
        name=name,
        clients=["Codex"],
        group="个人",
        issue_codes=[],
        desc_chars=100,
        lines=100,
        body_tokens=800,
        recent_reads_by_client={"Codex": 1},
        visibility_by_client={"Codex": "去简介可见"},
        last="2026-12-10",
        reads=1,
        history_status="confirmed",
        old_enough=False,
    )
    return {**row, **fields}


def audit(*rows):
    return dict(
        schema=2,
        rows=list(rows),
        date="2026-12-28",
        summary=dict(entries=len(rows)),
        history=dict(
            discovery_errors=0,
            catalog_date="2026-12-28",
            coverage={"Codex": dict(state="partial", unresolved=12)},
            unresolved_events=12,
        ),
        budget=dict(overflow_confirmed=False, host_tokens=450, budget_tokens=1000),
        visibility=dict(codex=dict(has_snapshot=True, used_tokens=450)),
    )


def part(data, key):
    result = score_audit(data)
    return next(s for s in result["sections"] + result["reminders"] if s["id"] == key)


class DirectoryInfoTest(unittest.TestCase):
    def test_other_clients_do_not_inherit_a_codex_warning_or_measurement(self):
        for client in ("Claude Code", "Gemini CLI", "Cursor"):
            with self.subTest(client=client):
                data = audit(
                    skill("codex-only"),
                    skill("other", clients=[client]),
                    skill("off", clients=[client], configured_enabled=False),
                )
                data["report_agent"] = client
                data["budget"]["overflow_confirmed"] = True
                data["visibility"]["codex"].update(omitted_count=7, catalog_rows=50)
                data["agent_metrics"] = {
                    client: dict(used=2, reads=9, recent=1, recent_reads=3, listed=99)
                }
                section = part(data, "budget")
                self.assertIsNone(section["points"])
                self.assertEqual(section["title"], f"{client} 目录状态")
                self.assertNotIn("Codex", str(section))
                self.assertNotIn("仅列名称", str(section))
                self.assertIsNone(section["overflow_confirmed"])
                self.assertIn("1", section["summary"])
                info = directory_info(data)
                self.assertEqual((info["candidates"], info["reads"]), (1, 9))
                self.assertEqual((info["used"], info["recent_reads"]), (2, 3))
                self.assertFalse(info["has_snapshot"])
                for key in (
                    "listed",
                    "date",
                    "catalog_rows",
                    "used_tokens",
                    "budget_tokens",
                    "omitted_count",
                    "overflow_confirmed",
                ):
                    self.assertIsNone(info[key], key)

    def test_antigravity_snapshot_does_not_establish_descriptions_or_limits(self):
        data = audit(
            skill(
                clients=["共享"],
                applicable_clients=["Codex", "Antigravity"],
                visibility_by_client={"Codex": "去简介可见", "Antigravity": "可见"},
            )
        )
        data["report_agent"] = "Antigravity"
        data["visibility"]["antigravity"] = dict(
            has_snapshot=True,
            date=data["date"],
            catalog_rows=2,
            sources=dict(
                desktop=dict(
                    file_date=data["date"],
                    catalog_rows=3,
                    matched_entries=2,
                    catalog_chars=543,
                    timestamp_source="event",
                    private="secret",
                ),
                cli=dict(
                    file_date="2026-12-27",
                    catalog_rows=1,
                    matched_entries=1,
                    catalog_chars=86,
                    timestamp_source="file",
                ),
            ),
        )
        data["agent_metrics"] = {"Antigravity": dict(listed=2, reads=3)}
        info = directory_info(data)
        self.assertFalse(info["current"])
        self.assertEqual(info["sources"]["desktop"]["catalog_chars"], 543)
        self.assertEqual((info["listed"], info["reads"]), (2, 3))
        self.assertNotIn("secret", str(info))
        self.assertIsNone(info["used_tokens"])
        self.assertIsNone(info["budget_tokens"])
        self.assertIsNone(part(data, "budget")["points"])
        data["visibility"]["antigravity"]["sources"]["cli"]["file_date"] = data["date"]
        self.assertTrue(directory_info(data)["current"])
        item = part(data, "budget")
        self.assertIsNone(item["points"])
        self.assertIn("简介", item["summary"])
        self.assertNotIn("Codex", str(item))

    def test_legacy_fallback_only_uses_a_confirmed_codex_snapshot(self):
        data = audit(skill())
        data["visibility"]["codex"].update(catalog_rows=3, used_chars=55)
        data["summary"]["desktop"] = 2
        info = directory_info(data)
        self.assertEqual((info["agent"], info["used_tokens"]), ("Codex", 450))
        self.assertEqual((info["budget_tokens"], info["used_chars"]), (1000, 55))
        self.assertEqual((info["catalog_rows"], info["listed"]), (3, 2))
        self.assertTrue(info["current"])
        data["visibility"]["codex"]["has_snapshot"] = False
        self.assertIsNone(directory_info(data)["agent"])
        self.assertNotIn("Codex", part(data, "budget")["title"])
        data["visibility"]["codex"]["has_snapshot"] = True
        for unknown in (None, "", "  ", "unknown", "UNKNOWN"):
            with self.subTest(unknown=unknown):
                data["report_agent"] = unknown
                self.assertIsNone(directory_info(data)["agent"])
                self.assertIsNone(directory_info(data)["used_tokens"])
                self.assertIsNone(part(data, "budget")["points"])

    def test_stale_or_missing_codex_snapshot_cannot_imply_current_measurements(self):
        data = audit(skill())
        data["report_agent"] = "Codex"
        data["history"]["catalog_date"] = "2026-12-27"
        info = directory_info(data)
        self.assertEqual(info["date"], "2026-12-27")
        self.assertFalse(info["current"])
        self.assertIsNone(info["overflow_confirmed"])
        self.assertIsNone(part(data, "budget")["points"])
        data["visibility"]["codex"]["has_snapshot"] = False
        info = directory_info(data)
        self.assertEqual(info["agent"], "Codex")
        self.assertIsNone(info["date"])
        self.assertIsNone(info["used_tokens"])
        self.assertIsNone(info["budget_tokens"])
        self.assertIsNone(part(data, "budget")["points"])

    def test_selecting_agent_only_changes_the_directory_dimension(self):
        data = audit(skill("demo"))
        before = score_audit(data)
        data["report_agent"] = "Claude Code"
        after = score_audit(data)
        self.assertEqual((before["maximum"], before["total"]), (100, 100))
        self.assertEqual((after["maximum"], after["total"]), (100, 100))
        self.assertEqual(before["sections"], after["sections"])
        self.assertNotEqual(before["reminders"][0], after["reminders"][0])
        self.assertEqual(before["reminders"][1:], after["reminders"][1:])


class ScoreAuditTest(unittest.TestCase):
    def test_usage_counts_every_candidate_including_unknown_plugin_members(self):
        unknown = dict(
            history_status="unknown", reads=0, last="", group="插件",
            recent_reads_by_client={},
        )
        data = audit(
            skill("hit", group="插件", plugin="pack"),
            *(skill(str(i), plugin="pack", **unknown) for i in range(99)),
            skill("built-in", group="系统"),
            skill("off", configured_enabled=False, conditional=True),
            skill("conditional", conditional=True),
        )
        item = part(data, "usage")
        self.assertIsNone(item["points"])
        self.assertEqual(score_audit(data)["total"], 100)
        self.assertEqual(item["coverage"]["unknown"], 99)
        self.assertIn("103", item["rule"])
        self.assertIn("禁用 1", item["rule"])
        self.assertIn("条件 1", item["rule"])
        self.assertIn("1.0%", item["summary"])
        self.assertEqual(item["coverage"]["confirmed"], 1)

    def test_large_plugin_changes_usage_but_only_missing_entries_change_coverage(self):
        personal = [skill(str(i)) for i in range(10)]
        plugin = [
            skill(
                str(i), group="插件", plugin="pack", reads=int(i == 0),
                last="2026-12-10" if i == 0 else "",
                history_status="confirmed" if i == 0 else "unknown",
                recent_reads_by_client={} if i else {"Codex": 1},
            )
            for i in range(100)
        ]
        data = audit(*personal, *plugin)
        self.assertEqual(score_audit(data)["total"], 100)
        self.assertEqual(score_audit(audit(*personal))["total"], 100)
        self.assertEqual(part(data, "names")["points"], 15)
        self.assertEqual(part(data, "listed")["pairs"], 110)
        self.assertEqual(part(data, "recent")["pairs"], 11)
        self.assertEqual(part(data, "usage")["status"], "10.0% 有记录")
        plugin[0]["visibility_by_client"]["Codex"] = "未在最近清单"
        self.assertEqual(part(data, "listed")["points"], 29.7)
        self.assertEqual(part(data, "recent")["points"], 18.2)
        self.assertEqual(score_audit(data)["total"], 97.9)

    def test_a_rounded_full_score_still_discloses_broken_references(self):
        data = audit(
            skill("personal"),
            *(skill(str(i), group="插件", plugin="large") for i in range(60)),
            *(skill("other", group="插件", plugin=f"group-{i}") for i in range(19)),
        )
        data["rows"][1]["issue_codes"] = ["broken_reference"]
        self.assertEqual(score_audit(data)["total"], 100)
        self.assertEqual(part(data, "files")["problem_count"], 1)
        self.assertIn("引用的文件不存在", part(data, "files")["evidence"][0])

    def test_history_only_for_unrelated_client_does_not_turn_unknown_into_zero(self):
        data = audit(
            skill(clients=["Cursor"], reads=0, last="", history_status="unknown")
        )
        data["history"]["coverage"]["Codex"]["state"] = "observed"
        self.assertIsNone(part(data, "usage")["points"])

    def test_separate_recent_coverage_never_reassigns_missing_points(self):
        data = audit(
            skill("own", lines=501, visibility_by_client={"Codex": "未在最近清单"}),
            skill(
                "addon", group="插件", plugin="p", issue_codes=["missing_name"],
                recent_reads_by_client={},
            ),
        )
        self.assertEqual(part(data, "files")["points"], 23.3)
        self.assertEqual(part(data, "listed")["points"], 15)
        self.assertEqual(part(data, "recent")["points"], 0)
        self.assertEqual(score_audit(data)["maximum"], 100)
        self.assertIn("20 × 0 ÷ 1", part(data, "recent")["formula"])
        data["rows"][0]["recent_reads_by_client"] = {}
        self.assertIsNone(part(data, "recent")["points"])
        self.assertEqual(part(data, "listed")["points"], 15)
        self.assertEqual(score_audit(data)["maximum"], 80)
        self.assertEqual(score_audit(data)["total"], 53.3)

    def test_four_weighted_sections_and_separate_notices(self):
        data = audit(
            skill("a", issue_codes=["broken_reference"], lines=501),
            skill("b", last="2026-09-29", recent_reads_by_client={}),
            skill("c", visibility_by_client={"Codex": "未在最近清单"}),
        )
        result = score_audit(data)
        self.assertEqual(result["version"], "0.5.1")
        sections = result["sections"]
        self.assertEqual(
            [s["id"] for s in sections], ["files", "listed", "recent", "names"]
        )
        self.assertEqual([s["max"] for s in sections], [35, 30, 20, 15])
        self.assertEqual([s["points"] for s in sections], [23.3, 20, 10, 15])
        self.assertEqual((result["maximum"], result["total"]), (100, 68.3))
        for section in sections:
            self.assertIn("targets", section)
            self.assertNotIn("{points}", section["formula"])
        reminders = result["reminders"]
        self.assertEqual([r["id"] for r in reminders], ["budget", "length", "usage"])
        for notice in reminders:
            self.assertIsNone(notice["points"])
            self.assertNotIn("max", notice)
            self.assertNotIn("formula", notice)
            self.assertTrue(notice["status"])

    def test_warning_length_and_usage_do_not_change_score_or_denominator(self):
        data = audit(skill(), skill("beta", recent_reads_by_client={}))
        before = score_audit(data)
        data["budget"]["overflow_confirmed"] = True
        data["visibility"]["codex"]["omitted_count"] = 2
        data["rows"][1].update(
            desc_chars=800, body_tokens=6000, lines=800,
            issue_codes=["long_description"],
            reads=0, last="", history_status="unknown",
        )
        after = score_audit(data)
        self.assertEqual((after["total"], after["maximum"]), (100, 100))
        self.assertEqual(after["sections"], before["sections"])
        for original, notice in zip(
            before["reminders"], after["reminders"], strict=True
        ):
            self.assertNotEqual(original["summary"], notice["summary"])

    def test_tenths_are_rounded_before_adding(self):
        data = audit(*(
            skill(str(i), issue_codes=["missing_name"] if i else [],
                  visibility_by_client={"Codex": "未在最近清单" if i else "可见"})
            for i in range(3)
        ))
        self.assertEqual(score_audit(data)["total"], 43.4)  # 11.7 + 10 + 6.7 + 15

    def test_personal_and_project_files_share_a_pool_plugins_vote_by_package(self):
        data = audit(
            skill("mine", issue_codes=["missing_frontmatter", "broken_reference"]),
            skill("project", group="项目", issue_codes=["long_description"]),
            skill("a", group="插件", plugin="large"),
            skill("b", group="插件", plugin="large"),
            skill("c", group="插件", plugin="large"),
            skill("d", group="插件", plugin="small", issue_codes=["missing_name"]),
            skill("e", configured_enabled=False),
            skill("f", conditional=True),
            skill("g", group="系统"),
        )
        self.assertEqual(score_audit(data)["count"], 6)
        files = part(data, "files")
        self.assertEqual(files["points"], 17.5)
        self.assertEqual(len(files["evidence"]), 2)
        self.assertEqual(files["targets"][0]["name"], "mine")
        self.assertIn("缺少文件头、引用的文件不存在", str(files["evidence"]))

    def test_single_source_uses_the_full_weight_and_no_intermediate_rounding(self):
        rows = [
            skill(
                str(i),
                issue_codes=["missing_name"] if i else [],
                lines=501 if i else 500,
            )
            for i in range(3)
        ]
        plugins = [dict(r, group="插件", plugin="bundle") for r in rows]
        for data in (audit(*rows), audit(*plugins), audit(*rows, *plugins)):
            self.assertEqual(part(data, "files")["points"], 11.7)
            self.assertIsNone(part(data, "length")["points"])
        # Round 35 × (2 × 1/3 + 1/6) ÷ 3 only after combining the sources.
        combined = audit(*rows, *plugins, *([plugins[-1]] * 3))
        self.assertEqual(part(combined, "files")["points"], 9.7)
        tied = audit(
            *(
                skill(str(i), issue_codes=["missing_name"] if i else [])
                for i in range(4)
            )
        )
        self.assertEqual(part(tied, "files")["points"], 8.8)

    def test_size_deduplicates_within_source_and_counts_each_plugin_once(self):
        data = audit(
            skill("a", hash="same", desc_chars=301, lines=501, body_tokens=4501),
            skill(
                "copy",
                group="项目",
                hash="same",
                desc_chars=301,
                lines=501,
                body_tokens=4501,
            ),
            skill("threshold", desc_chars=300, lines=500, body_tokens=4500),
            skill("b", group="插件", plugin="one", hash="same", lines=501),
            skill("b-copy", group="插件", plugin="one", hash="same", lines=501),
            skill("c", group="插件", plugin="one"),
            skill("d", group="插件", plugin="two", hash="same", lines=501),
        )
        item = part(data, "length")
        self.assertIsNone(item["points"])
        self.assertIn("3 份偏长", item["summary"])
        self.assertIn("2 份副本", item["summary"])
        self.assertEqual(len(item["evidence"]), 3)
        self.assertIn("个人和项目 2 份", item["summary"])
        self.assertEqual(item["targets"][0]["name"], "a")
        self.assertEqual(part(data, "files")["points"], 35)

    def test_missing_hash_keeps_both_and_missing_size_does_not_pass(self):
        data = audit(skill("a", hash="", desc_chars=301), skill("b", hash=""))
        self.assertIn("2 份文档中有 1 份偏长", part(data, "length")["summary"])
        data = audit(skill("a"), skill("b", group="插件", plugin="p", lines=None))
        self.assertIsNone(part(data, "length")["points"])
        self.assertIn("缺少", part(data, "length")["summary"])
        data = audit(skill("a", hash="abc"), skill("b", hash="abc", lines=None))
        self.assertIn("1 份文档中有 0 份偏长", part(data, "length")["summary"])
        self.assertEqual(score_audit(data)["maximum"], 100)

    def test_usage_has_fixed_denominator_and_exact_90_calendar_day_window(self):
        data = audit(
            skill("first", clients=["共享"], last="2026-09-30"),
            skill("last", group="插件", plugin="p", last="2026-12-28"),
            skill("before", group="插件", plugin="p", last="2026-09-29"),
            skill("too-new", last="2026-12-29"),
            skill("invalid", last="2026-11-31"),
            skill("lead", history_status="lead", reads=0, last=""),
            skill("unknown", history_status="unknown", reads=0, last=""),
            skill("none", history_status="no_trace", reads=0, last=""),
            skill("disabled", configured_enabled=False),
        )
        usage = part(data, "usage")
        self.assertIsNone(usage["points"])
        self.assertIn("25.0%", usage["summary"])
        self.assertIn("仅有线索 1", str(usage))
        self.assertIn("历史未知 1", str(usage))
        self.assertIn("请勿据此停用", usage["action"])
        self.assertNotIn("可停用观察", str(usage))

    def test_no_observation_is_unassessed_but_observed_no_hits_is_zero(self):
        data = audit(
            skill(reads=0, last="", history_status="unknown", recent_reads_by_client={})
        )
        self.assertIn("没有可核对", part(data, "usage")["summary"])
        data["history"]["coverage"]["Codex"]["state"] = "missing"
        self.assertIn("没有可核对", part(data, "usage")["summary"])
        data["history"]["coverage"]["Codex"].update(state="partial", days=1)
        self.assertIn("0.0%", part(data, "usage")["summary"])
        data["history"]["coverage"]["Codex"]["state"] = "observed"
        data["rows"][0]["history_status"] = "no_trace"
        self.assertIn("0.0%", part(data, "usage")["summary"])

    def test_usage_does_not_change_with_cleanup_plan_or_file_age(self):
        data = audit(
            skill("old", last="2026-09-01", old_enough=True),
            skill("new", reads=4, old_enough=False),
        )
        before = part(data, "usage")
        self.assertIn("50.0%", before["summary"])
        data["history"]["coverage"]["Codex"]["state"] = "observed_90d"
        data["rows"][0].update(suggestion="可停用观察", old_enough=False)
        data["cleanup_plan"] = dict(unused_plugins=[dict(plugin="p")])
        self.assertEqual(part(data, "usage"), before)

    def test_fail_closed_on_invalid_or_redacted_reports(self):
        for bad in (
            None,
            {},
            audit(),
            dict(audit(skill()), sanitized=True),
            dict(audit(skill()), date="2026-02-29"),
            dict(audit(skill()), history={"discovery_errors": 1}),
            dict(audit(skill()), summary={"entries": 2}),
            audit(skill(issue_codes=["new_check"])),
            audit(skill(clients=[])),
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(score_audit(bad))


class DimensionScoreTest(unittest.TestCase):
    def test_catalog_scope_only_affects_unlisted_codex_pairs(self):
        missing = {"Codex": "未在最近清单", "Antigravity": "未在最近清单"}
        pair = skill(
            "shared", clients=["共享"], applicable_clients=["Codex", "Antigravity"],
            recent_reads_by_client={"Codex": 2, "Antigravity": 1},
            visibility_by_client=missing, codex_catalog_exclusion="explicit_only",
        )
        data = audit(
            pair, skill("listed", codex_catalog_exclusion="explicit_only"),
            skill("other", visibility_by_client=missing,
                  codex_catalog_exclusion="unexpected"),
        )
        data["visibility"]["antigravity"] = dict(
            has_snapshot=True, date=data["date"],
        )
        for key in ("listed", "recent"):
            item = part(data, key)
            self.assertEqual((item["listed"], item["pairs"]), (1, 3))
            self.assertEqual(item["excluded"], {"explicit_only": 1})
            self.assertEqual(len(item["targets"]), 2)
            self.assertIn("Antigravity", item["evidence"][0])
        self.assertEqual(part(data, "listed")["points"], 10)
        self.assertEqual(part(data, "recent")["points"], 6.7)
        self.assertEqual(part(data, "files")["points"], 35)
        self.assertEqual(part(data, "usage")["coverage"]["total"], 3)

    def test_only_exclusions_give_no_free_points_even_with_recent_reads(self):
        data = audit(skill(
            visibility_by_client={"Codex": "未在最近清单"},
            codex_catalog_exclusion="explicit_only",
        ))
        self.assertEqual(score_audit(data)["maximum"], 50)
        for key in ("listed", "recent"):
            item = part(data, key)
            self.assertIsNone(item["points"])
            self.assertIn("显式", item["summary"])
        data["history"]["catalog_date"] = "2026-12-27"
        self.assertFalse(part(data, "listed")["excluded"])

    def test_catalog_client_pairs_and_recent_subset(self):
        pair = skill(
            clients=["共享"],
            applicable_clients=["Codex", "Antigravity"],
            recent_reads_by_client={"Codex": 12, "Antigravity": 1},
            visibility_by_client={"Codex": "去简介可见", "Antigravity": "未在最近清单"},
        )
        data = audit(
            pair,
            skill("other", recent_reads_by_client={"Antigravity": 1}),
            skill("unknown", visibility_by_client={"Codex": "未知"}),
            skill("project", group="项目"),
            skill("inactive", recent_reads_by_client={"Codex": 0}),
            skill("old", recent_reads_by_client={}),
        )
        data["visibility"]["antigravity"] = dict(
            has_snapshot=True,
            date=data["date"],
            sources={"app": {"file_date": data["date"]}},
        )
        item = part(data, "listed")
        self.assertEqual(item["points"], 24)
        recent = part(data, "recent")
        self.assertEqual(recent["points"], 10)
        self.assertIn("12", recent["rule"])
        self.assertEqual((item["pairs"], recent["pairs"]), (5, 2))
        self.assertEqual(item["targets"][0]["client"], "Antigravity")
        data["visibility"]["antigravity"]["sources"]["app"]["file_date"] = "2026-12-27"
        self.assertEqual(part(data, "listed")["points"], 30)
        self.assertEqual(part(data, "recent")["points"], 20)
        data["history"]["catalog_date"] = "2026-12-27"
        self.assertIsNone(part(data, "listed")["points"])
        self.assertIsNone(part(data, "recent")["points"])
        self.assertEqual(score_audit(data)["maximum"], 50)
        self.assertIsNone(part(data, "budget")["points"])

    def test_catalog_fallback_and_alert_independence(self):
        data = audit(
            skill("yes", recent_reads_by_client={}),
            skill(
                "no",
                visibility_by_client={"Codex": "未在最近清单"},
                recent_reads_by_client={},
            ),
        )
        data["budget"]["overflow_confirmed"] = True
        item = part(data, "listed")
        self.assertEqual(item["points"], 15)
        self.assertIn("30 × 1 ÷ 2", item["formula"])
        data["rows"][0]["recent_reads_by_client"] = {"Codex": 3}
        self.assertEqual(part(data, "listed")["points"], 15)
        self.assertEqual(part(data, "recent")["points"], 20)
        self.assertEqual(part(data, "recent")["targets"], [])
        data["rows"][0]["visibility_by_client"] = {"Codex": "未在最近清单"}
        self.assertEqual(part(data, "listed")["points"], 0)

    def test_names_use_client_namespace_and_unicode_casefold(self):
        data = audit(
            skill("a", declared_name="É ", hash="same"),
            skill("b", declared_name="e\u0301", hash="same"),
            skill("c", declared_name="é", hash="same"),
            skill("cross", clients=["Antigravity"], declared_name="é"),
            skill("x", group="插件", plugin="first", declared_name="é"),
            skill("y", group="插件", plugin="second", declared_name="é"),
            skill("z", group="插件", plugin="second", declared_name="é"),
            skill("alias", group="项目", declared_name="é"),
            skill("f", configured_enabled=False),
        )
        item = part(data, "names")
        self.assertEqual(item["points"], 8.6)  # 4 unique groups / 7 qualifying entries
        self.assertEqual([t["count"] for t in item["targets"]], [3, 2])
        self.assertIn("相同", item["evidence"][0])
        self.assertEqual(
            part(audit(skill("Straße"), skill("STRASSE")), "names")["points"], 7.5
        )

    def test_shared_root_and_gemini_priority(self):
        shared = skill(
            "alpha", clients=["共享"], applicable_clients=["Codex", "Gemini CLI"]
        )
        data = audit(shared, skill(), skill(clients=["Gemini CLI"]))
        self.assertEqual(part(data, "names")["points"], 11.3)
        # Without an applicability list, use the scanner's legacy shared-root rules.
        del shared["applicable_clients"]
        self.assertEqual(part(data, "names")["points"], 12)
        self.assertIsNone(part(audit(skill(group="项目")), "names")["points"])

    def test_directory_alert_tiers_and_description_fraction(self):
        data = audit(
            skill("first", visibility_by_client={"Codex": "可见"}),
            skill("second"),
            skill("missing", visibility_by_client={"Codex": "未在最近清单"}),
            skill("unknown", visibility_by_client={"Codex": "未知"}),
        )
        item = part(data, "budget")
        self.assertEqual((item["described"], item["listed"]), (1, 2))
        self.assertIs(item["overflow_confirmed"], False)
        self.assertIn("1 项仅有名称", item["summary"])
        data["budget"]["overflow_confirmed"] = True
        self.assertIn("超限告警", part(data, "budget")["summary"])
        data["visibility"]["codex"]["omitted_count"] = 3
        self.assertEqual(part(data, "budget")["omitted_count"], 3)
        data["budget"]["overflow_confirmed"] = False
        conflict = part(data, "budget")
        self.assertIsNone(conflict["overflow_confirmed"])
        self.assertIsNone(conflict["omitted_count"])
        self.assertIsNone(conflict["points"])

    def test_directory_missing_evidence_does_not_imply_success(self):
        data = audit(skill())
        self.assertIs(part(data, "budget")["overflow_confirmed"], False)
        del data["budget"]["host_tokens"]
        del data["visibility"]["codex"]["used_tokens"]
        partial = part(data, "budget")
        self.assertIsNone(partial["overflow_confirmed"])
        self.assertIn("证据不足", partial["summary"])
        data["visibility"]["codex"]["used_chars"] = 95
        self.assertIs(part(data, "budget")["overflow_confirmed"], False)
        data["visibility"]["codex"]["has_snapshot"] = False
        self.assertIsNone(part(data, "budget")["overflow_confirmed"])

    def test_directory_keeps_warning_when_no_candidate_was_listed(self):
        data = audit(skill(visibility_by_client={"Codex": "未在最近清单"}))
        data["budget"]["overflow_confirmed"] = True
        item = part(data, "budget")
        self.assertIs(item["overflow_confirmed"], True)
        self.assertIn("没有可核对", item["summary"])
        data["visibility"]["codex"]["omitted_count"] = 2
        self.assertIn("省略 2 项", part(data, "budget")["summary"])
        data["budget"]["overflow_confirmed"] = False
        item = part(data, "budget")
        self.assertIsNone(item["overflow_confirmed"])
        self.assertIsNone(item["points"])
