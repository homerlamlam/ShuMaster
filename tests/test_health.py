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


def backdate(p, days=120):
    import os
    ts = (dt.datetime.now() - dt.timedelta(days=days)).timestamp()
    os.utime(p, (ts, ts))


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
            [2, 1, 1, 0],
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
            f"Get-Content '{path}'; Write-Host done",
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
        self.assertEqual((r["sessions"], r["signals"]), (1, 1))
        self.assertEqual(r["evidence"], {"Gemini CLI · 读取成功": 1})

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
        self.assertEqual(by_name["demo"]["suggestion"], "继续观察")
        self.assertEqual(by_name["demo"]["funnel"]["visible"], "去简介可见")
        self.assertEqual(by_name["hidden"]["visibility"], "未在最近清单")
        self.assertEqual(by_name["hidden"]["suggestion"], "继续观察")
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
            fp = self.root / f".agents/skills/{name}/SKILL.md"
            save(fp, f"---\nname: {name}\ndescription: Desc\n---")
            backdate(fp, 120)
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
        self.assertEqual(by_name["s91"]["suggestion"], "继续观察")
        self.assertEqual(by_name["s0"]["suggestion"], "继续观察")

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
        backdate(self.root / ".agents/skills/stale/SKILL.md", 120)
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
        self.assertEqual(agy_events[0][2], "")
        self.assertEqual(agy_events[0][4], "读取线索")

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
        self.assertIsNone(rp)
        self.assertEqual(res["budget"]["host_tokens"], 150)
        self.assertEqual(res["budget"]["budget_tokens"], 100)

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
        backdate(self.root / ".agents/skills/oldone/SKILL.md", 120)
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
        self.assertNotIn("disable_guide", by_name["oldone"])
        self.assertNotIn("disable_guide", by_name["u1"])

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

    def test_diff_orders_same_second_scans_by_completion_not_random_id(self):
        import os
        base = self.root / "health"
        first = "20261222-101010-fffff"
        last = "20261222-101010-00001"
        # A copied, older scan can have a newer file time. An unfinished scan has no marker.
        for scan_id, entries, tick in (
            ("20261221-101010-aaaaa", 5, 3), (first, 1, 1), (last, 2, 2)
        ):
            marker = base / scan_id / "audit.json"
            save(marker, json.dumps({"summary": {"entries": entries}, "rows": []}))
            os.utime(marker, (1_800_000_000 + tick, 1_800_000_000 + tick))
        save(base / "20261222-101011-11111" / "index.html", "pending")

        result = health.compare_scans(base)
        self.assertEqual((result["old_id"], result["new_id"]), (first, last))
        self.assertEqual(result["delta"]["entries"], 1)
        reverse = health.compare_scans(base, old_id=last, new_id=first)
        self.assertEqual(reverse["delta"]["entries"], -1)

    def test_newly_installed_skill_not_marked_stale(self):
        today = dt.date.today()
        d120 = (today - dt.timedelta(days=120)).isoformat()
        fresh_skill = self.root / ".agents/skills/just-installed/SKILL.md"
        save(fresh_skill, "---\nname: just-installed\ndescription: Brand new skill\n---")
        catalog = (
            "### Available skills\n- `r0` = `"
            + (self.root / ".agents/skills").as_posix()
            + "`\n- just-installed: Brand new skill (file: r0/just-installed/SKILL.md)"
        )
        entries = [
            dict(type="session_meta", payload=dict(id="new-1", cwd="daily", timestamp=d120 + "T09:00:00Z")),
            dict(
                type="response_item",
                timestamp=d120 + "T09:00:01Z",
                payload=dict(type="message", role="developer", content=[dict(text=catalog)]),
            ),
        ]
        save(self.root / ".codex/sessions/new-1.jsonl", "\n".join(map(json.dumps, entries)))
        res = health.Audit(self.root).run()
        by_name = {r["name"]: r for r in res["rows"]}
        self.assertEqual(by_name["just-installed"]["suggestion"], "继续观察")
        self.assertIn("不足 90 天", by_name["just-installed"]["suggestion_note"])

    def test_cjk_token_estimation(self):
        zh_desc = "这是一个用于自动化分析财务报表并生成周报摘要的中文技能说明"
        en_desc = "Analyze financial reports and produce weekly executive summaries"
        zh_tok = health.row_est_tokens({"name": "zh-skill", "description": zh_desc})
        en_tok = health.row_est_tokens({"name": "en-skill", "description": en_desc})
        self.assertGreater(zh_tok, int(len(zh_desc) * 1.2))
        self.assertGreater(zh_tok, len(zh_desc) // 4 * 4)
        self.assertGreater(en_tok, 10)

    def test_workspace_project_skills_discovery(self):
        ws = self.root / "repo"
        save(ws / ".claude/skills/team-lint/SKILL.md", "---\nname: team-lint\ndescription: Team lint rules\n---")
        save(ws / ".agents/skills/team-deploy/SKILL.md", "---\nname: team-deploy\ndescription: Team deploy flow\n---")
        res = health.Audit(self.root, workspace=ws).run()
        by_name = {r["name"]: r for r in res["rows"]}
        for name in ("team-lint", "team-deploy"):
            self.assertEqual(by_name[name]["group"], "项目")
            self.assertEqual(by_name[name]["suggestion"], "随项目管理")

    def test_export_sanitized_redacts_home_paths(self):
        hdir = self.root / "health" / "20261222-120000-abcde"
        hdir.mkdir(parents=True)
        fake_home = self.root
        raw_path = (fake_home / ".agents/skills/secret-skill/SKILL.md").as_posix()
        audit = dict(
            date="2026-12-22",
            rows=[
                dict(
                    name="secret-skill",
                    group="个人",
                    plugin="",
                    clients=["Codex"],
                    desktop=False,
                    path=raw_path,
                    description="Demo",
                    intro="Demo",
                    est_tokens=20,
                    sessions=0,
                    reads=0,
                    recent=0,
                    last="",
                    signals=0,
                    copies=1,
                    namesakes=1,
                    visibility="未知",
                    suggestion="继续观察",
                    suggestion_note="观察中",
                    disable_guide=dict(
                        mode="move_folder",
                        disable_path=(fake_home / ".agents/skills-disabled/secret-skill").as_posix(),
                        disable_hint="Move it",
                        restore_hint=f"Move back to {raw_path}",
                    ),
                )
            ],
            summary=dict(entries=1, unique_names=1, desktop=0, used=0, recent=0, leads=0, no_trace=1, duplicate_groups=0, plugins=0, grouped={"个人": 1}, visible=0, no_desc=0, truncated=0, not_in_snapshot=0, visibility_unknown=1, disable_candidates=0, fix_visibility=0, issues=0, overlap_groups=0),
            visibility=dict(codex=dict(has_snapshot=False, catalog_rows=0, omit_descriptions=None, budget_tokens=None, used_tokens=None, used_chars=None, estimated_full_tokens=20, omitted_count=None, warning=f"warn {raw_path}", descriptions_present=None), antigravity=dict(has_snapshot=False, catalog_rows=0, date="")),
            plugins={},
            budget=dict(estimated_full_tokens=20, all_estimated_tokens=20, by_client_tokens={"Codex": 20}, budget_tokens=None, top_skills=[], top_plugins=[], recovery_plan=None),
            overlap_groups=[],
            cleanup_plan=dict(read_only=True, personal_moves=[dict(name="secret-skill", source=raw_path, destination=raw_path, disable_cmd_ps=raw_path, disable_cmd_sh=raw_path, restore_cmd_ps=raw_path, restore_cmd_sh=raw_path)], unused_plugins=[]),
            headline=[],
            clients={},
            history=dict(logs=0, excluded=0, codex_sessions=0, earliest_codex="", catalog_date="", catalog_rows=0, errors=0),
            source="local",
        )
        save(hdir / "audit.json", json.dumps(audit, ensure_ascii=False))
        out = health.export_sanitized(hdir, home=fake_home)
        safe_json = out["audit"].read_text("utf8")
        safe_html = out["report"].read_text("utf8")
        self.assertIn("<USER_HOME>", safe_json)
        self.assertNotIn(fake_home.name, safe_json)
        self.assertNotIn(fake_home.name, safe_html)
        self.assertIn("脱敏导出版本", safe_html)

    def test_cleanup_plan_generated_read_only(self):
        today = dt.date.today()
        d120 = (today - dt.timedelta(days=120)).isoformat()
        stale_fp = self.root / ".codex/skills/dusty/SKILL.md"
        save(stale_fp, "---\nname: dusty\ndescription: Old unused skill\n---")
        backdate(stale_fp, 120)
        catalog = (
            "### Available skills\n- `r0` = `"
            + (self.root / ".codex/skills").as_posix()
            + "`\n- dusty: Old unused skill (file: r0/dusty/SKILL.md)"
        )
        entries = [
            dict(type="session_meta", payload=dict(id="cp-1", cwd="daily", timestamp=d120 + "T09:00:00Z")),
            dict(
                type="response_item",
                timestamp=today.isoformat() + "T12:00:00",
                payload=dict(type="message", role="developer", content=[dict(text=catalog)]),
            ),
        ]
        save(self.root / ".codex/sessions/cp-1.jsonl", "\n".join(map(json.dumps, entries)))
        for age in range(0,121,6):
            date = (today - dt.timedelta(days=age)).isoformat()
            save(self.root / f".codex/sessions/day-{age}.jsonl", json.dumps(
                dict(type="session_meta",payload=dict(id=f"day-{age}",timestamp=date))))
        res = health.Audit(self.root).run()
        self.assertTrue(stale_fp.is_file())
        cp = res["cleanup_plan"]
        self.assertTrue(cp["read_only"])
        self.assertEqual([m["name"] for m in cp["personal_moves"]], ["dusty"])
        self.assertIn("Move-Item", cp["personal_moves"][0]["disable_cmd_ps"])
        self.assertIn("mv ", cp["personal_moves"][0]["disable_cmd_sh"])

    def test_long_desc_separated_from_file_issues_in_summary_and_headline(self):
        long_only = self.root / ".agents/skills/long_only/SKILL.md"
        broken_ref = self.root / ".agents/skills/broken_ref/SKILL.md"
        save(long_only, f"---\nname: long_only\ndescription: {'a' * 340}\n---\nBody")
        save(broken_ref, "---\nname: broken_ref\ndescription: Short ok\n---\nSee scripts/nope.py")
        res = health.Audit(self.root).run()
        self.assertEqual(res["summary"]["long_desc"], 1)
        self.assertEqual(res["summary"]["file_issues"], 1)
        self.assertEqual(res["summary"]["issues"], 2)
        issue_hl = [h for h in res["headline"] if h["kind"] == "issues"]
        self.assertEqual(len(issue_hl), 1)
        self.assertEqual(issue_hl[0]["count"], 1)
        self.assertEqual(issue_hl[0]["samples"], ["broken_ref"])

    def test_declared_name_and_skill_choice_resolve(self):
        import skill_choice
        fp = self.root / ".agents/skills/ShuMaster/SKILL.md"
        save(fp, "---\nname: shumaster\ndescription: Skill audit\n---")
        res = health.Audit(self.root).run()
        row = next(r for r in res["rows"] if r["name"] == "ShuMaster")
        self.assertEqual(row["declared_name"], "shumaster")
        inv = ["shumaster", "cloudbase:miniprogram-development", "p1:dup", "p2:dup"]
        self.assertEqual(skill_choice.resolve("shumaster", inv), "shumaster")
        self.assertEqual(skill_choice.resolve("ShuMaster", inv), "shumaster")
        self.assertEqual(
            skill_choice.resolve("miniprogram-development", inv),
            "cloudbase:miniprogram-development",
        )
        self.assertEqual(skill_choice.resolve("p1:dup", inv), "p1:dup")
        with self.assertRaises(ValueError):
            skill_choice.resolve("dup", inv)
        with self.assertRaises(ValueError):
            skill_choice.resolve("missing", inv)


if __name__ == "__main__":
    unittest.main()
