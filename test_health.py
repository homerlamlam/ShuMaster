"""Synthetic fixtures only. No CLI launches or user session access."""

import datetime as dt
import json, unittest, uuid, shutil, sqlite3
from pathlib import Path
import run30
import health
from unittest.mock import patch


def save(p, body):
    p.parent.mkdir(exist_ok=True, parents=True)
    p.write_text(body, "utf8")


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.root=Path.cwd()/("health-test-"+uuid.uuid4().hex)
        self.root.mkdir()
        if self.root.resolve().parent==Path.cwd().resolve():
            self.addCleanup(shutil.rmtree,self.root)
        self.path = self.root / ".agents/skills/demo/SKILL.md"
        save(self.path, "---\nname: demo\ndescription: Personal demo\n---")

    def log(self, name, cwd="daily", success=True, session="day", command=None):
        call = dict(
            type="function_call",
            name="shell_command",
            arguments=json.dumps(
                dict(command=command or 'Get-Content "$HOME/.agents/skills/demo/SKILL.md"')
            ),
            call_id=name,
        )
        out = dict(
            type="function_call_output",
            call_id=name,
            output="Exit code: " + ("0" if success else "1"),
        )
        entries = [
            dict(
                type="session_meta", payload=dict(cwd=cwd, session_id=session, id=name)
            )
        ]
        for item in [call, out]:
            entries.append(
                dict(
                    type="response_item", timestamp="2026-01-01T09:10:11Z", payload=item
                )
            )
        save(
            self.root / ".codex/sessions" / (name + ".jsonl"),
            "\n".join(map(json.dumps, entries)),
        )

    def test_additional_skill_directories(self):
        for folder in (".config/opencode", ".qwen", ".kimi", ".cursor", ".cline", ".roo"):
            save(self.root / folder / "skills/example/SKILL.md", "demo")
        audit = health.Audit(self.root)
        audit.discover()
        self.assertEqual(len(audit.files), 7)

    def test_calls(self):
        self.log("one")
        self.log("two")
        self.log("bad", success=False)
        self.log("test", "C:/ShuMaster/runs/test/on/hvac-control", session="other")
        res = health.Audit(self.root).run()
        self.assertEqual(res["history"]["excluded"], 1)
        row = res["rows"][0]
        self.assertEqual((row["sessions"], row["reads"]), (1, 2))

    def test_mention(self):
        self.log("bad", success=False)
        self.assertEqual(health.Audit(self.root).run()["summary"]["used"], 0)
        self.assertFalse(
            list(
                health.actions(
                    "Get-ChildItem $HOME/.agents/skills/demo/SKILL.md",
                    self.root,
                    "daily",
                )
            )
        )

    def test_no_history_and_copy(self):
        save(self.root / ".codex/skills/demo/SKILL.md", self.path.read_text())
        m = health.Audit(self.root).run()["summary"]
        self.assertEqual(
            [m[k] for k in ("entries", "unique_names", "duplicate_groups", "no_trace")],
            [2, 1, 1, 2],
        )

    def test_writing_skill_files_is_not_usage(self):
        path = self.path.as_posix()
        commands = [
            f"open('{path}', 'w').write('text')",
            f"open('{path}', mode='ab')",
            f"open('{path}', 'x')",
            f"open('{path}', encoding='utf8', mode='w')",
            f"open('{path}', mode=unknown)",
            f"open('{path}', 'r+').write('update')",
            f"Path('{path}').write_text('text')",
        ]
        for i, command in enumerate(commands):
            self.log(f"write-{i}", command=command)
        row, = health.Audit(self.root).run()["rows"]
        self.assertEqual((row["sessions"], row["reads"], row["signals"]), (0, 0, 0))

    def test_skill_backups_and_printed_commands_are_not_reads(self):
        path = self.path.as_posix()
        commands = [
            f"Get-Content '{path}.bak'",
            f"cat '{path}-old'",
            f'Get-Content -LiteralPath "{path} (copy)"',
            f"type('{path}')",
            f'echo "Get-Content {path}"',
            f"Write-Output 'cat {path}'",
            f"print('Get-Content {path}')",
        ]
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual(list(health.actions(command, self.root, self.root)), [])

    def test_read_only_skill_commands_still_count(self):
        path = self.path.as_posix()
        commands = [
            f"open('{path}').read()",
            f"open(r'{self.path}', 'r').read()",
            f"open('{path}', 'rb').read()",
            f"open('{path}', encoding='utf8').read()",
            f"open('{path}', mode='rt', encoding='utf8')",
            f"Path('{path}').read_text('utf8')",
            f"Path(r'{self.path}').read_bytes()",
            f"Get-Content -LiteralPath '{path}' | Out-String",
            f"""tools.exec_command({{cmd: "Get-Content -LiteralPath '{path}'"}})""",
            f'Get-Content("{path}")',
            f"Get-Content {path}; Write-Host done",
            f"cat '{path}'",
            f"type '{path}'",
            f"readFileSync('{path}', 'utf8')",
        ]
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual(list(health.actions(command, self.root, self.root)), [health.norm(path)])

    def test_other_clients(self):
        one = dict(
            sessionId="x",
            message=dict(
                content=[
                    dict(
                        type="tool_use", name="Skill", id="a", input=dict(skill="demo")
                    )
                ]
            ),
        )
        two = dict(
            sessionId="x",
            message=dict(
                content=[dict(type="tool_result", tool_use_id="a", is_error=False)]
            ),
        )
        save(
            self.root / ".claude/projects/z/x.jsonl",
            json.dumps(one) + "\n" + json.dumps(two),
        )
        save(
            self.root / ".gemini/tmp/z/chats/session-x.json",
            json.dumps(
                dict(
                    messages=[
                        dict(
                            toolCalls=[
                                dict(
                                    name="read_file",
                                    status="success",
                                    args=dict(path=str(self.path)),
                                )
                            ]
                        )
                    ]
                )
            ),
        )
        db = self.root / ".gemini/antigravity-cli/conversations/test.db"
        db.parent.mkdir(parents=True)
        c = sqlite3.connect(db)
        c.execute("create table steps(step_type,status,step_payload)")
        c.execute(
            "insert into steps values(132,3,?)",
            (("read_file " + str(self.path)).encode(),),
        )
        c.commit()
        c.close()
        r = health.Audit(self.root).run()["rows"][0]
        self.assertEqual((r["sessions"], r["signals"]), (2, 1))

    def test_catalog_only(self):
        path = self.root / ".codex/plugins/cache/demo/pack/1/skills/special/SKILL.md"
        save(path, "---\nname: special\n---")
        text = (
            "### Available skills\n- `r0` = `"
            + path.parent.parent.as_posix()
            + "`\n- pack:special: (file: r0/special/SKILL.md)"
        )
        msg = dict(
            type="response_item",
            timestamp="2026-01-01",
            payload=dict(type="message", role="developer", content=[dict(text=text)]),
        )
        save(
            self.root / ".codex/sessions/z.jsonl",
            json.dumps(dict(payload=dict(id="xx"))) + "\n" + json.dumps(msg),
        )
        out = health.Audit(self.root).run()["summary"]
        self.assertEqual((out["desktop"], out["used"]), (1, 0))

    def test_no_model(self):
        with (
            patch("sys.argv", ["run30.py", "audit"]),
            patch("health.scan") as scan,
            patch("native.select", side_effect=AssertionError),
            patch("run30.sp.run", side_effect=AssertionError),
        ):
            run30.main()
            scan.assert_called_once()

    def test_codex_budget_warning_and_world_state_visibility(self):
        hidden = self.root / ".agents/skills/hidden/SKILL.md"
        save(hidden, "---\nname: hidden\ndescription: Hidden by budget\n---")
        text = (
            "### Available skills\n- `r0` = `"
            + (self.root / ".agents/skills").as_posix()
            + "`\n- demo: (file: r0/demo/SKILL.md)"
        )
        entries = [
            dict(type="session_meta", payload=dict(id="vis-1", cwd="daily", timestamp="2026-12-01T00:00:00Z")),
            dict(
                type="world_state",
                timestamp="2026-12-01T00:00:01Z",
                payload=dict(
                    full=True,
                    state=dict(
                        host_skills=dict(
                            instructionsSent=True,
                            omitDescriptions=True,
                            usage=dict(tokens=4157, characters=16319),
                            entries=dict(demo=dict(shown=True)),
                        ),
                        cloud_skills=dict(allocation=dict(totalBudget=dict(tokens=5440))),
                    ),
                ),
            ),
            dict(
                type="item.completed",
                timestamp="2026-12-01T00:00:01Z",
                item=dict(
                    id="item_2",
                    type="error",
                    message=(
                        "Exceeded skills context budget. All skill descriptions were removed "
                        "and 59 additional skills were not included in the model-visible skills list."
                    ),
                    severity="warning",
                ),
            ),
            dict(
                type="response_item",
                timestamp="2026-12-01T00:00:02Z",
                payload=dict(type="message", role="developer", content=[dict(text=text)]),
            ),
        ]
        save(self.root / ".codex/sessions/vis-1.jsonl", "\n".join(map(json.dumps, entries)))
        res = health.Audit(self.root).run()
        by_name = {r["name"]: r for r in res["rows"]}
        self.assertEqual(by_name["demo"]["visibility"], "去简介可见")
        self.assertEqual(by_name["demo"]["suggestion"], "需先修可见性")
        self.assertEqual(by_name["demo"]["funnel"]["visible"], "去简介可见")
        self.assertEqual(by_name["hidden"]["visibility"], "被截断")
        self.assertEqual(by_name["hidden"]["suggestion"], "需先修可见性")
        cvis = res["visibility"]["codex"]
        self.assertTrue(cvis["omit_descriptions"])
        self.assertEqual(cvis["omitted_count"], 59)
        self.assertEqual(cvis["budget_tokens"], 5440)
        self.assertEqual(cvis["used_tokens"], 4157)
        self.assertEqual(res["headline"][0]["kind"], "visibility")

    def test_codex_intact_descriptions_visibility(self):
        text = (
            "### Available skills\n- `r0` = `"
            + (self.root / ".agents/skills").as_posix()
            + "`\n- demo: Personal demo (file: r0/demo/SKILL.md)"
        )
        entries = [
            dict(type="session_meta", payload=dict(id="vis-2", cwd="daily", timestamp="2026-12-01T00:00:00Z")),
            dict(
                type="world_state",
                timestamp="2026-12-01T00:00:01Z",
                payload=dict(
                    full=True,
                    state=dict(
                        host_skills=dict(
                            instructionsSent=True,
                            omitDescriptions=False,
                            usage=dict(tokens=120, characters=480),
                            entries=dict(demo=dict(shown=True)),
                        ),
                    ),
                ),
            ),
            dict(
                type="response_item",
                timestamp="2026-12-01T00:00:02Z",
                payload=dict(type="message", role="developer", content=[dict(text=text)]),
            ),
        ]
        save(self.root / ".codex/sessions/vis-2.jsonl", "\n".join(map(json.dumps, entries)))
        res = health.Audit(self.root).run()
        row = res["rows"][0]
        self.assertEqual(row["visibility"], "可见")
        self.assertTrue(res["visibility"]["codex"]["descriptions_present"])

    def test_non_codex_visibility_is_unknown_never_visible(self):
        save(self.root / ".claude/skills/onlyclaude/SKILL.md", "---\nname: onlyclaude\ndescription: Claude only\n---")
        res = health.Audit(self.root).run()
        by_name = {r["name"]: r for r in res["rows"]}
        self.assertEqual(by_name["onlyclaude"]["visibility"], "未知")
        self.assertEqual(by_name["onlyclaude"]["suggestion"], "继续观察")

    def test_reversible_disable_candidate_boundary_89_vs_91_days(self):
        today = dt.date.today()
        d120 = (today - dt.timedelta(days=120)).isoformat()
        d91 = (today - dt.timedelta(days=91)).isoformat()
        d89 = (today - dt.timedelta(days=89)).isoformat()
        for name in ("s89", "s91", "s0"):
            save(self.root / f".agents/skills/{name}/SKILL.md", f"---\nname: {name}\ndescription: Desc\n---")
        catalog = (
            "### Available skills\n- `r0` = `"
            + (self.root / ".agents/skills").as_posix()
            + "`\n- s89: Desc (file: r0/s89/SKILL.md)"
            + "\n- s91: Desc (file: r0/s91/SKILL.md)"
            + "\n- s0: Desc (file: r0/s0/SKILL.md)"
        )
        entries = [
            dict(type="session_meta", payload=dict(id="hist-long", cwd="daily", timestamp=d120 + "T09:00:00Z")),
            dict(
                type="response_item",
                timestamp=d120 + "T09:00:01Z",
                payload=dict(type="message", role="developer", content=[dict(text=catalog)]),
            ),
            dict(
                type="response_item",
                timestamp=d89 + "T09:00:00Z",
                payload=dict(
                    type="function_call",
                    name="shell_command",
                    arguments=json.dumps(dict(command='Get-Content "$HOME/.agents/skills/s89/SKILL.md"')),
                    call_id="c89",
                ),
            ),
            dict(
                type="response_item",
                timestamp=d89 + "T09:00:01Z",
                payload=dict(type="function_call_output", call_id="c89", output="Exit code: 0"),
            ),
            dict(
                type="response_item",
                timestamp=d91 + "T09:00:00Z",
                payload=dict(
                    type="function_call",
                    name="shell_command",
                    arguments=json.dumps(dict(command='Get-Content "$HOME/.agents/skills/s91/SKILL.md"')),
                    call_id="c91",
                ),
            ),
            dict(
                type="response_item",
                timestamp=d91 + "T09:00:01Z",
                payload=dict(type="function_call_output", call_id="c91", output="Exit code: 0"),
            ),
        ]
        save(self.root / ".codex/sessions/hist-long.jsonl", "\n".join(map(json.dumps, entries)))
        res = health.Audit(self.root).run()
        by_name = {r["name"]: r for r in res["rows"]}
        self.assertEqual(by_name["s89"]["suggestion"], "建议保留")
        self.assertEqual(by_name["s91"]["suggestion"], "可停用观察")
        self.assertEqual(by_name["s0"]["suggestion"], "可停用观察")

        # Short history (< 90 days) must NOT recommend disabling never-read skills.
        short_root = self.root / "short"
        save(short_root / ".agents/skills/s0/SKILL.md", "---\nname: s0\ndescription: Desc\n---")
        d30 = (today - dt.timedelta(days=30)).isoformat()
        short_cat = (
            "### Available skills\n- `r0` = `"
            + (short_root / ".agents/skills").as_posix()
            + "`\n- s0: Desc (file: r0/s0/SKILL.md)"
        )
        short_entries = [
            dict(type="session_meta", payload=dict(id="hist-short", cwd="daily", timestamp=d30 + "T09:00:00Z")),
            dict(
                type="response_item",
                timestamp=d30 + "T09:00:01Z",
                payload=dict(type="message", role="developer", content=[dict(text=short_cat)]),
            ),
        ]
        save(short_root / ".codex/sessions/hist-short.jsonl", "\n".join(map(json.dumps, short_entries)))
        short_res = health.Audit(short_root).run()
        self.assertEqual(short_res["rows"][0]["suggestion"], "继续观察")

    def test_plugin_summary_and_headline_limit(self):
        today = dt.date.today()
        d120 = (today - dt.timedelta(days=120)).isoformat()
        d2 = (today - dt.timedelta(days=2)).isoformat()
        save(self.root / ".codex/skills/demo/SKILL.md", self.path.read_text("utf8"))
        save(self.root / ".agents/skills/stale/SKILL.md", "---\nname: stale\ndescription: Old\n---")
        save(self.root / ".agents/skills/fresh/SKILL.md", "---\nname: fresh\ndescription: Used\n---")
        save(self.root / ".agents/skills/hidden/SKILL.md", "---\nname: hidden\ndescription: Cut\n---")
        plugin_skill = self.root / ".codex/plugins/cache/reg/myplug/1/skills/p1/SKILL.md"
        save(plugin_skill, "---\nname: p1\ndescription: Plugin tool\n---")
        catalog = (
            "### Available skills\n"
            f"- `r0` = `{(self.root / '.agents/skills').as_posix()}`\n"
            f"- `r1` = `{plugin_skill.parent.parent.as_posix()}`\n"
            "- stale: (file: r0/stale/SKILL.md)\n"
            "- fresh: (file: r0/fresh/SKILL.md)\n"
            "- myplug:p1: (file: r1/p1/SKILL.md)"
        )
        entries = [
            dict(type="session_meta", payload=dict(id="hl-1", cwd="daily", timestamp=d120 + "T09:00:00Z")),
            dict(
                type="item.completed",
                timestamp=d120 + "T09:00:01Z",
                item=dict(
                    type="error",
                    message="Exceeded skills context budget. All skill descriptions were removed and 12 additional skills were not included.",
                ),
            ),
            dict(
                type="response_item",
                timestamp=d120 + "T09:00:02Z",
                payload=dict(type="message", role="developer", content=[dict(text=catalog)]),
            ),
            dict(
                type="response_item",
                timestamp=d2 + "T09:00:00Z",
                payload=dict(
                    type="function_call",
                    name="shell_command",
                    arguments=json.dumps(dict(command='Get-Content "$HOME/.agents/skills/fresh/SKILL.md"')),
                    call_id="cf",
                ),
            ),
            dict(
                type="response_item",
                timestamp=d2 + "T09:00:01Z",
                payload=dict(type="function_call_output", call_id="cf", output="Exit code: 0"),
            ),
            dict(
                type="response_item",
                timestamp=d2 + "T09:00:02Z",
                payload=dict(
                    type="function_call",
                    name="shell_command",
                    arguments=json.dumps(dict(command=f'Get-Content "{plugin_skill.as_posix()}"')),
                    call_id="cp",
                ),
            ),
            dict(
                type="response_item",
                timestamp=d2 + "T09:00:03Z",
                payload=dict(type="function_call_output", call_id="cp", output="Exit code: 0"),
            ),
        ]
        save(self.root / ".codex/sessions/hl-1.jsonl", "\n".join(map(json.dumps, entries)))
        res = health.Audit(self.root).run()
        self.assertLessEqual(len(res["headline"]), 3)
        self.assertTrue(all({"kind", "count", "title", "samples"} <= h.keys() for h in res["headline"]))
        self.assertEqual(res["headline"][0]["kind"], "visibility")
        self.assertIn("myplug", res["plugins"])
        ps = res["plugins"]["myplug"]
        self.assertEqual((ps["count"], ps["used"], ps["recent"], ps["leads"], ps["no_trace"]), (1, 1, 1, 0, 0))
        self.assertGreater(ps["est_tokens"], 0)
        self.assertEqual(ps["last"], d2)

    def test_codex_visibility_isolated_per_thread(self):
        catalog = (
            "### Available skills\n- `r0` = `"
            + (self.root / ".agents/skills").as_posix()
            + "`\n- demo: Personal demo (file: r0/demo/SKILL.md)"
        )
        old_entries = [
            dict(type="session_meta", payload=dict(id="old-vis", cwd="daily", timestamp="2026-11-01T00:00:00Z")),
            dict(
                type="item.completed",
                timestamp="2026-11-01T00:00:01Z",
                item=dict(
                    type="error",
                    message="Exceeded skills context budget. All skill descriptions were removed and 59 additional skills were not included.",
                ),
            ),
            dict(
                type="response_item",
                timestamp="2026-11-01T00:00:02Z",
                payload=dict(type="message", role="developer", content=[dict(text=catalog)]),
            ),
        ]
        new_entries = [
            dict(type="session_meta", payload=dict(id="new-vis", cwd="daily", timestamp="2026-12-10T00:00:00Z")),
            dict(
                type="world_state",
                timestamp="2026-12-10T00:00:01Z",
                payload=dict(
                    full=True,
                    state=dict(
                        host_skills=dict(
                            instructionsSent=True,
                            omitDescriptions=False,
                            usage=dict(tokens=2000, characters=8000),
                            entries=dict(demo=dict(shown=True)),
                        ),
                        cloud_skills=dict(allocation=dict(totalBudget=dict(tokens=5440))),
                    ),
                ),
            ),
            dict(
                type="response_item",
                timestamp="2026-12-10T00:00:02Z",
                payload=dict(type="message", role="developer", content=[dict(text=catalog)]),
            ),
        ]
        save(self.root / ".codex/sessions/old-vis.jsonl", "\n".join(map(json.dumps, old_entries)))
        save(self.root / ".codex/sessions/new-vis.jsonl", "\n".join(map(json.dumps, new_entries)))
        res = health.Audit(self.root).run()
        cvis = res["visibility"]["codex"]
        self.assertIsNone(cvis["omitted_count"])
        self.assertFalse(cvis["omit_descriptions"])
        self.assertEqual(cvis["warning"], "")
        self.assertEqual(cvis["used_tokens"], 2000)
        by_name = {r["name"]: r for r in res["rows"]}
        self.assertEqual(by_name["demo"]["visibility"], "可见")

    def test_antigravity_gen_metadata_visibility_and_date(self):
        agy_seen = self.root / ".gemini/antigravity-cli/skills/agy_seen/SKILL.md"
        agy_miss = self.root / ".gemini/antigravity-cli/skills/agy_miss/SKILL.md"
        save(agy_seen, "---\nname: agy_seen\ndescription: Visible in agy\n---")
        save(agy_miss, "---\nname: agy_miss\ndescription: Missing in agy\n---")
        db_path = self.root / ".gemini/antigravity-cli/conversations/agy-vis.db"
        db_path.parent.mkdir(parents=True)
        conn = sqlite3.connect(db_path)
        conn.execute("create table steps(step_type,status,step_payload)")
        conn.execute("create table gen_metadata(idx,data,size)")
        conn.execute(
            "insert into steps values(132,3,?)",
            (("read_file " + str(agy_seen)).encode("utf8"),),
        )
        gm = (
            f"<skills>\nAvailable skills:\n"
            f"- agy_seen ({agy_seen}): Visible in agy\n"
            f"</skills>"
        ).encode("utf8")
        conn.execute("insert into gen_metadata values(1,?,?)", (gm, len(gm)))
        conn.commit()
        conn.close()
        audit = health.Audit(self.root)
        res = audit.run()
        by_name = {r["name"]: r for r in res["rows"]}
        self.assertEqual(by_name["agy_seen"]["visibility"], "可见")
        self.assertEqual(by_name["agy_miss"]["visibility"], "未在最近清单")
        self.assertTrue(res["visibility"]["antigravity"]["has_snapshot"])
        agy_events = [e for e in audit.events if e[0] == "Antigravity"]
        self.assertTrue(agy_events and agy_events[0][2])

    def test_profile_static_lint_issues_and_shadow_peers(self):
        no_fm = self.root / ".agents/skills/no_fm/SKILL.md"
        no_desc = self.root / ".agents/skills/no_desc/SKILL.md"
        broken = self.root / ".agents/skills/broken/SKILL.md"
        shadow = self.root / ".codex/skills/demo/SKILL.md"
        save(no_fm, "# Just markdown\nNo frontmatter here.")
        save(no_desc, "---\nname: no_desc\n---\nBody")
        long_desc = "x" * 320
        save(
            broken,
            f"---\nname: broken\ndescription: {long_desc}\n---\n"
            "See scripts/missing.py and ../ghost/SKILL.md for details.",
        )
        save(shadow, "---\nname: demo\ndescription: Different copy\n---\nExtra line\n")
        res = health.Audit(self.root).run()
        by_name = {r["name"]: r for r in res["rows"]}
        self.assertIn("缺少 YAML frontmatter", by_name["no_fm"]["issues"])
        self.assertIn("缺少 description 字段", by_name["no_desc"]["issues"])
        b_issues = "\n".join(by_name["broken"]["issues"])
        self.assertIn("简介偏长", b_issues)
        self.assertIn("引用文件不存在：scripts/missing.py", b_issues)
        self.assertIn("引用文件不存在：../ghost/SKILL.md", b_issues)
        self.assertGreaterEqual(res["summary"]["issues"], 3)
        demo_rows = [r for r in res["rows"] if r["name"] == "demo"]
        self.assertEqual(len(demo_rows), 2)
        for r in demo_rows:
            self.assertEqual(len(r["shadow_peers"]), 1)
            self.assertFalse(r["shadow_peers"][0]["hash_same"])
            self.assertGreater(r["shadow_peers"][0]["lines"], 0)

    def test_budget_breakdown_and_recovery_plan(self):
        p_big = self.root / ".codex/plugins/cache/reg/bigplug/1/skills/b1/SKILL.md"
        p_small = self.root / ".codex/plugins/cache/reg/smallplug/1/skills/s1/SKILL.md"
        save(p_big, f"---\nname: b1\ndescription: {'bigword ' * 60}\n---")
        save(p_small, f"---\nname: s1\ndescription: {'small ' * 15}\n---")
        catalog = (
            "### Available skills\n"
            f"- `r0` = `{p_big.parent.parent.as_posix()}`\n"
            f"- `r1` = `{p_small.parent.parent.as_posix()}`\n"
            "- bigplug:b1: (file: r0/b1/SKILL.md)\n"
            "- smallplug:s1: (file: r1/s1/SKILL.md)"
        )
        entries = [
            dict(type="session_meta", payload=dict(id="bud-1", cwd="daily", timestamp="2026-12-10T00:00:00Z")),
            dict(
                type="world_state",
                timestamp="2026-12-10T00:00:01Z",
                payload=dict(
                    full=True,
                    state=dict(
                        host_skills=dict(
                            instructionsSent=True,
                            omitDescriptions=True,
                            usage=dict(tokens=150, characters=600),
                            entries=dict(b1=dict(shown=True), s1=dict(shown=True)),
                        ),
                        cloud_skills=dict(allocation=dict(totalBudget=dict(tokens=100))),
                    ),
                ),
            ),
            dict(
                type="response_item",
                timestamp="2026-12-10T00:00:02Z",
                payload=dict(type="message", role="developer", content=[dict(text=catalog)]),
            ),
        ]
        save(self.root / ".codex/sessions/bud-1.jsonl", "\n".join(map(json.dumps, entries)))
        res = health.Audit(self.root).run()
        top = res["budget"]["top_plugins"]
        self.assertEqual([p["plugin"] for p in top], ["bigplug", "smallplug"])
        self.assertGreater(top[0]["est_tokens"], top[1]["est_tokens"])
        rp = res["budget"]["recovery_plan"]
        self.assertIsNotNone(rp)
        self.assertTrue(rp["reaches_budget"])
        self.assertEqual(rp["candidate_plugins"][0]["plugin"], "bigplug")

    def test_functional_overlap_groups_and_disable_guide(self):
        today = dt.date.today()
        d120 = (today - dt.timedelta(days=120)).isoformat()
        save(
            self.root / ".agents/skills/deck-a/SKILL.md",
            "---\nname: deck-a\ndescription: PowerPoint slide deck layout table export formatting\n---",
        )
        save(
            self.root / ".agents/skills/deck-b/SKILL.md",
            "---\nname: deck-b\ndescription: PowerPoint slide deck layout table export report\n---",
        )
        save(
            self.root / ".codex/skills/deck-a/SKILL.md",
            (self.root / ".agents/skills/deck-a/SKILL.md").read_text("utf8"),
        )
        plugin_skill = self.root / ".codex/plugins/cache/reg/unusedplug/1/skills/u1/SKILL.md"
        save(plugin_skill, "---\nname: u1\ndescription: Completely unrelated audio mixer\n---")
        save(self.root / ".agents/skills/oldone/SKILL.md", "---\nname: oldone\ndescription: Unique old utility\n---")
        catalog = (
            "### Available skills\n"
            f"- `r0` = `{(self.root / '.agents/skills').as_posix()}`\n"
            f"- `r1` = `{plugin_skill.parent.parent.as_posix()}`\n"
            "- oldone: Unique old utility (file: r0/oldone/SKILL.md)\n"
            "- unusedplug:u1: Completely unrelated audio mixer (file: r1/u1/SKILL.md)"
        )
        entries = [
            dict(type="session_meta", payload=dict(id="ov-1", cwd="daily", timestamp=d120 + "T00:00:00Z")),
            dict(
                type="response_item",
                timestamp=d120 + "T00:00:01Z",
                payload=dict(type="message", role="developer", content=[dict(text=catalog)]),
            ),
        ]
        save(self.root / ".codex/sessions/ov-1.jsonl", "\n".join(map(json.dumps, entries)))
        res = health.Audit(self.root).run()
        self.assertEqual(len(res["overlap_groups"]), 1)
        g = res["overlap_groups"][0]
        self.assertGreaterEqual(g["max_similarity"], 0.45)
        self.assertEqual({m["name"] for m in g["members"]}, {"deck-a", "deck-b"})
        by_name = {r["name"]: r for r in res["rows"]}
        self.assertEqual(by_name["oldone"]["disable_guide"]["mode"], "move_folder")
        self.assertIn("skills-disabled", by_name["oldone"]["disable_guide"]["disable_path"])
        self.assertEqual(by_name["u1"]["disable_guide"]["mode"], "disable_plugin")

    def test_diff_audits_and_compare_scans(self):
        hdir = self.root / "health"
        self.assertFalse(health.compare_scans(hdir)["available"])
        s1 = hdir / "20261201-100000-aaaaa"
        s2 = hdir / "20261215-100000-bbbbb"
        old_audit = dict(
            date="2026-12-01",
            rows=[
                dict(name="a", group="个人", plugin="", path="p/a/SKILL.md", reads=0, suggestion="可停用观察", est_tokens=10),
                dict(name="old_only", group="个人", plugin="", path="p/old/SKILL.md", reads=0, suggestion="继续观察", est_tokens=20),
            ],
            summary=dict(entries=2, used=0, recent=0, no_trace=2, truncated=0, no_desc=2),
            visibility=dict(codex=dict(omit_descriptions=True, used_tokens=300, estimated_full_tokens=30)),
            budget=dict(estimated_full_tokens=30),
        )
        new_audit = dict(
            date="2026-12-15",
            rows=[
                dict(name="a", group="个人", plugin="", path="p/a/SKILL.md", reads=2, suggestion="建议保留", est_tokens=10),
                dict(name="new_only", group="个人", plugin="", path="p/new/SKILL.md", reads=0, suggestion="继续观察", est_tokens=15),
            ],
            summary=dict(entries=2, used=1, recent=1, no_trace=1, truncated=0, no_desc=0),
            visibility=dict(codex=dict(omit_descriptions=False, used_tokens=180, estimated_full_tokens=25)),
            budget=dict(estimated_full_tokens=25),
        )
        save(s1 / "audit.json", json.dumps(old_audit))
        self.assertFalse(health.compare_scans(hdir)["available"])
        save(s2 / "audit.json", json.dumps(new_audit))
        diff = health.compare_scans(hdir)
        self.assertTrue(diff["available"])
        self.assertEqual([x["name"] for x in diff["added"]], ["new_only"])
        self.assertEqual([x["name"] for x in diff["removed"]], ["old_only"])
        self.assertTrue(diff["visibility_change"]["restored_descriptions"])
        self.assertEqual(diff["delta"]["est_tokens"], -5)
        self.assertEqual(len(diff["newly_used"]), 1)
        self.assertEqual(diff["newly_used"][0]["name"], "a")
        self.assertEqual(diff["newly_used"][0]["old_suggestion"], "可停用观察")


if __name__ == "__main__":
    unittest.main()
