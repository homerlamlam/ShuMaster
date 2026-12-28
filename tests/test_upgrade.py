"""Tests for scan speed/caching, multi-agent compatibility, linting, matching, and reversible optimization."""

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import scripts  # noqa: F401
import doctor
import health
import local_profile
import model_catalog
import native
import optimize
import papers
import platform_utils
import public_forms
import scan_cache
import skill_match
import web_report


def save(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf8")
    return path


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_scan_cache_hit_invalidation_and_corrupt_recovery(self):
        cpath = self.root / "cache.json"
        target = save(self.root / "sample.jsonl", "line1\n")
        st = target.stat()

        c = scan_cache.ScanCache(enabled=True, path=cpath)
        self.assertIsNone(c.get(target, st))
        c.put(target, st, {"ok": True, "count": 3})
        c.save()

        c2 = scan_cache.ScanCache(enabled=True, path=cpath)
        self.assertEqual(c2.get(target, st), {"ok": True, "count": 3})

        # Dates in cached events depend on the time zone in which they were parsed.
        with patch("time.tzname", ("Different local zone", "Different daylight zone")):
            self.assertIsNone(scan_cache.ScanCache(path=cpath).get(target, st))

        # Mutate size -> cache invalidates automatically
        save(target, "line1\nline2\n")
        st2 = target.stat()
        self.assertIsNone(c2.get(target, st2))

        # Corrupt cache recovers cleanly
        cpath.write_text("{corrupt", encoding="utf8")
        c3 = scan_cache.ScanCache(enabled=True, path=cpath)
        self.assertIsNone(c3.get(target, st2))

    def test_agy_desktop_transcript_and_builtin_discovery(self):
        builtin_skill = save(
            self.root / ".gemini/antigravity/builtin/skills/demo-builtin/SKILL.md",
            "---\nname: demo-builtin\ndescription: Builtin skill for testing.\n---\n",
        )
        personal_skill = save(
            self.root / ".agents/skills/my-skill/SKILL.md",
            "---\nname: my-skill\ndescription: Help analyze Excel spreadsheets and CSV files.\n---\n",
        )
        transcript = self.root / ".gemini/antigravity/brain/conv-123/.system_generated/logs/transcript.jsonl"
        events = [
            {
                "type": "USER_INPUT",
                "content": f"Please use my skill.\n<skills>\n- my-skill ({personal_skill}): desc\n</skills>",
            },
            {
                "type": "PLANNER_RESPONSE",
                "tool_calls": [
                    {
                        "name": "read_file",
                        "args": {"Path": json.dumps(str(personal_skill))},
                    }
                ],
            },
        ]
        save(transcript, "\n".join(json.dumps(e) for e in events))

        res = health.Audit(self.root).run()
        by_name = {r["name"]: r for r in res["rows"]}
        self.assertIn("demo-builtin", by_name)
        self.assertEqual(by_name["demo-builtin"]["group"], "系统")
        self.assertIn("my-skill", by_name)
        self.assertEqual(by_name["my-skill"]["reads"], 0)
        self.assertEqual(by_name["my-skill"]["signals"], 1)
        self.assertFalse(by_name["my-skill"]["agy_visible"])
        self.assertEqual(res["visibility"]["antigravity"]["catalog_rows"], 0)
        self.assertEqual(by_name["my-skill"]["bench_match"]["fit"], "高")
        self.assertIn("sheets", by_name["my-skill"]["bench_match"]["forms"])
        self.assertTrue(builtin_skill.is_file())

    def test_expanded_agent_and_workspace_discovery(self):
        ws = self.root / "repo"
        save(self.root / ".codeium/windsurf/skills/ws-skill/SKILL.md", "---\nname: ws-skill\ndescription: Used when editing.\n---\n")
        save(self.root / ".copilot/skills/cp-skill/SKILL.md", "---\nname: cp-skill\ndescription: Used when reviewing.\n---\n")
        save(self.root / ".trae/skills/tr-skill/SKILL.md", "---\nname: tr-skill\ndescription: Used when coding.\n---\n")
        save(self.root / ".kiro/skills/kr-skill/SKILL.md", "---\nname: kr-skill\ndescription: Used when building.\n---\n")
        save(self.root / ".config/amp/skills/am-skill/SKILL.md", "---\nname: am-skill\ndescription: Used when testing.\n---\n")
        save(self.root / ".config/goose/skills/gs-skill/SKILL.md", "---\nname: gs-skill\ndescription: Used when automating.\n---\n")
        save(self.root / ".cursor/skills-cursor/cur-sys/SKILL.md", "---\nname: cur-sys\ndescription: Cursor builtin.\n---\n")
        save(ws / ".windsurf/skills/proj-ws/SKILL.md", "---\nname: proj-ws\ndescription: Project skill.\n---\n")
        save(ws / ".github/skills/proj-gh/SKILL.md", "---\nname: proj-gh\ndescription: Copilot project skill.\n---\n")

        res = health.Audit(self.root, workspace=ws).run()
        by_name = {r["name"]: r for r in res["rows"]}
        for name in ("ws-skill", "cp-skill", "tr-skill", "kr-skill", "am-skill", "gs-skill", "cur-sys", "proj-ws", "proj-gh"):
            self.assertIn(name, by_name)
        self.assertEqual(by_name["cur-sys"]["group"], "系统")
        self.assertEqual(by_name["proj-ws"]["group"], "项目")
        self.assertEqual(by_name["proj-gh"]["group"], "项目")

        eco = platform_utils.detect_ecosystem(home=self.root)
        for label in ("Windsurf", "GitHub Copilot", "Trae", "Kiro", "Amp", "Goose", "Cursor"):
            self.assertIn(label, eco)

    def test_profile_avoids_doc_example_false_positives_and_reports_quality(self):
        doc_skill = save(
            self.root / ".agents/skills/doc-skill/SKILL.md",
            "---\n"
            "name: different-name\n"
            "description: Short helper\n"
            "---\n"
            "Invoke scripts with `bash scripts/tool.sh` or `node scripts/tool.js`.\n"
            "Optional logo such as `assets/logo.svg` can be added.\n"
            "| Field | Example such as `assets/icon.png` |\n"
            "```text\n"
            "├── assets/preview.png\n"
            "└── references/api_docs.md\n"
            "```\n"
            + ("# section\n" * 510),
        )
        info = local_profile.profile(doc_skill)
        self.assertEqual(info["issues"], [])
        self.assertGreater(info["body_tokens"], 500)
        tips_text = "\n".join(info["quality_tips"])
        self.assertIn("说明较短", tips_text)
        self.assertIn("声明名 different-name", tips_text)
        self.assertIn("正文较长", tips_text)

        real_broken = save(
            self.root / ".agents/skills/real-broken/SKILL.md",
            "---\nname: real-broken\ndescription: Used when testing broken refs.\n---\n"
            "Run scripts/actually_missing.py and consult ../nonexistent/SKILL.md.\n",
        )
        broken_info = local_profile.profile(real_broken)
        self.assertIn("引用文件不存在：scripts/actually_missing.py", broken_info["issues"])
        self.assertIn("引用文件不存在：../nonexistent/SKILL.md", broken_info["issues"])

        extra_doc = save(
            self.root / ".agents/skills/extra-doc/SKILL.md",
            "---\nname: extra-doc\ndescription: Used when documenting plugins.\n---\n"
            "- **Examples:** `references/schema.md`, `assets/logo.png`, `assets/slides.pptx`\n"
            "curl -L -o assets/images/logo.png \"https://example.com/logo.png\"\n"
            "Verify the generated directory contains `SKILL.md`, `assets/preview.png`, `assets/reference.png`.\n"
            "Create `~/.gemini/config/plugins/<name>/plugin.json` with `assets/logo.svg`.\n",
        )
        self.assertEqual(local_profile.profile(extra_doc)["issues"], [])

    def test_agy_cli_and_desktop_identical_builtins_deduplicated(self):
        body = "---\nname: shared-builtin\ndescription: Identical builtin.\n---\nSame\n"
        cli_b = save(self.root / ".gemini/antigravity-cli/builtin/skills/shared-builtin/SKILL.md", body)
        app_b = save(self.root / ".gemini/antigravity/builtin/skills/shared-builtin/SKILL.md", body)
        transcript = self.root / ".gemini/antigravity/brain/conv-99/.system_generated/logs/transcript.jsonl"
        save(
            transcript,
            json.dumps({
                "type": "PLANNER_RESPONSE",
                "tool_calls": [{"name": "read_file", "args": {"Path": json.dumps(str(app_b))}}],
            }),
        )
        res = health.Audit(self.root).run()
        rows = [r for r in res["rows"] if r["name"] == "shared-builtin"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(res["summary"]["resolved_files"], 2)
        self.assertEqual(res["summary"]["duplicate_groups"], 0)
        self.assertEqual(rows[0]["reads"], 0)
        self.assertEqual(rows[0]["signals"], 1)
        self.assertTrue(cli_b.is_file())

    def test_optimize_and_reversible_disable_restore(self):
        # Shared canonical + duplicate personal copy
        dup_text = "---\nname: dup-skill\ndescription: " + ("long word " * 45) + "\n---\nBody\n"
        shared = save(self.root / ".agents/skills/dup-skill/SKILL.md", dup_text)
        codex_dup = save(self.root / ".codex/skills/dup-skill/SKILL.md", dup_text)
        sys_skill = save(self.root / ".codex/skills/.system/sys-one/SKILL.md", "---\nname: sys-one\ndescription: Builtin\n---\n")

        audit = health.Audit(self.root).run()
        opt = audit["optimization"]
        self.assertFalse(opt["token_savings"]["known"])
        self.assertEqual(opt["token_savings"]["total"], 0)
        self.assertFalse(optimize.plan_disable(audit, duplicates=True)["moves"])
        self.assertTrue(opt["actions"])

        # Dry-run must NOT move anything
        plan = optimize.plan_disable(audit, paths=[codex_dup], names=["sys-one"])
        self.assertEqual(len(plan["moves"]), 1)
        self.assertEqual(Path(plan["moves"][0]["source"]).resolve(), codex_dup.parent.resolve())
        self.assertEqual(len(plan["skipped"]), 1)
        self.assertTrue(codex_dup.is_file())
        self.assertTrue(shared.is_file())
        self.assertTrue(sys_skill.is_file())

        # Apply moves redundant copy only
        health_dir = self.root / "health"
        applied = optimize.apply_disable(plan, health_dir)
        self.assertEqual(len(applied["applied"]), 1)
        self.assertFalse(codex_dup.exists())
        self.assertTrue(shared.is_file())
        moved_dest = Path(applied["applied"][0]["destination"])
        self.assertTrue((moved_dest / "SKILL.md").is_file())

        # Restore dry-run then apply restores back to original path
        rplan = optimize.plan_restore(health_dir, last=True)
        self.assertEqual(len(rplan["moves"]), 1)
        self.assertFalse(codex_dup.exists())
        restored = optimize.apply_restore(rplan, health_dir)
        self.assertEqual(len(restored["restored"]), 1)
        self.assertTrue(codex_dup.is_file())
        self.assertFalse(moved_dest.exists())

    def test_doctor_env_and_optimize_cli(self):
        with (
            patch.object(doctor, "verify"),
            patch("sys.stdout", new_callable=io.StringIO) as out,
        ):
            doctor.main(["env"])
        env = json.loads(out.getvalue().split("CHAT_RESULT=")[1])
        self.assertIn("os", env)
        self.assertIn("python", env)
        self.assertIn("benchmark_clients", env)
        self.assertIn("detected_skill_agents", env)
        self.assertIn("readiness", env)
        self.assertTrue(env["readiness"]["static_scan"])

    def test_papers_and_selector_include_estimates_for_all_core_forms(self):
        info = web_report.papers_info()
        for key, item in info.items():
            self.assertIsNotNone(item["est_minutes"], key)
            self.assertIsNotNone(item["est_tokens_median"], key)
            self.assertIn("needs_media", item)
        self.assertEqual(info["quick"]["est_minutes"], 68)
        self.assertFalse(info["quick"]["est_is_scaled"])
        self.assertTrue(info["dev"]["est_is_scaled"])
        self.assertFalse(info["dev"]["needs_media"])
        self.assertTrue(info["med"]["needs_media"])

        sel = list(public_forms.selector())
        ids = [x["id"] for x in sel]
        self.assertIn("screen", ids)
        self.assertIn("sheets", ids)
        self.assertIn("domains-all", ids)

    def test_skill_match_distinguishes_high_medium_low_fit(self):
        high = skill_match.match_skill({"name": "excel-helper", "group": "个人", "description": "Build Excel pivot tables and xlsx workbooks"})
        self.assertEqual(high["fit"], "高")
        self.assertIn("sheets", high["forms"])

        mid = skill_match.match_skill({"name": "karpathy-guidelines", "group": "个人", "description": "Keep refactoring surgical and minimal"})
        self.assertEqual(mid["fit"], "中")
        self.assertIn("code", mid["forms"])

        low_meta = skill_match.match_skill({"name": "brainstorming", "group": "个人", "description": "Creative brainstorming workflow"})
        self.assertEqual(low_meta["fit"], "低")
        self.assertEqual(low_meta["forms"], [])

        low_ext = skill_match.match_skill({"name": "notion-sync", "group": "个人", "description": "Connect to Notion workspace via MCP"})
        self.assertEqual(low_ext["fit"], "低")
        self.assertEqual(low_ext["forms"], [])

    def test_claude_allows_python3_and_top_level_model_fallback(self):
        args = native.arguments("claude", "sonnet", "medium", "on")
        allowed = args[args.index("--allowedTools") + 1]
        self.assertIn("Bash(python *)", allowed)
        self.assertIn("Bash(python3 *)", allowed)

        settings = self.root / "settings.json"
        settings.write_text(json.dumps({"env": {"ANTHROPIC_BASE_URL": "https://relay.invalid"}, "model": "deepseek-v4"}), "utf8")
        with patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.root)}, clear=True):
            models = model_catalog.claude_models()
            self.assertIn("deepseek-v4", models)
            self.assertIn("default", models)

        settings.write_text(json.dumps({"env": {"ANTHROPIC_BASE_URL": "https://relay.invalid"}}), "utf8")
        with patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.root)}, clear=True):
            fallback = model_catalog.claude_models()
            self.assertEqual(set(fallback), {"default"})

    def test_codex_extension_discovery_and_runner_resolution(self):
        import advanced
        import bench

        exe_name = "codex.exe" if platform_utils.is_windows() else "codex"
        older = save(
            self.root / f".vscode/extensions/openai.chatgpt-26.1001.1/bin/arch/{exe_name}",
            "binary",
        )
        newer = save(
            self.root / f".vscode/extensions/openai.chatgpt-26.1021.22027/bin/arch/{exe_name}",
            "binary",
        )
        os.utime(older, (1_700_000_000, 1_700_000_000))
        os.utime(newer, (1_700_000_100, 1_700_000_100))

        with (
            patch("platform_utils.shutil.which", return_value=None),
            patch.dict(os.environ, {"LOCALAPPDATA": str(self.root / "Local"), "APPDATA": str(self.root / "Roaming")}, clear=False),
        ):
            found = platform_utils.client_path("codex", home=self.root)
            self.assertEqual(found, str(newer))

        with (
            patch("platform_utils.shutil.which", return_value=None),
            patch("shutil.which", return_value=None),
            patch("pathlib.Path.home", return_value=self.root),
            patch.dict(os.environ, {"LOCALAPPDATA": str(self.root / "Local"), "APPDATA": str(self.root / "Roaming")}, clear=True),
        ):
            self.assertEqual(advanced.command(["--test"])[0], str(newer))
            self.assertEqual(bench.codex_exe(), str(newer))
            self.assertEqual(native.select("auto"), "codex")

    def test_agy_plugin_skills_discovered_and_disabled_skipped(self):
        ws = self.root / "repo"
        # Marketplace plugin with numeric dir ID and human-readable plugin.json name
        save(
            self.root / ".gemini/config/plugins/-1870732469/plugin.json",
            json.dumps({"name": "gdrive-plugin"}),
        )
        save(
            self.root / ".gemini/config/plugins/-1870732469/skills/drive-search/SKILL.md",
            "---\nname: drive-search\ndescription: Search Google Drive files.\n---\n",
        )
        # Disabled plugin (shipped disabled in plugin.json) must be skipped
        save(
            self.root / ".gemini/config/plugins/shipped-off/plugin.json",
            json.dumps({"name": "shipped-off", "disabled": True}),
        )
        save(
            self.root / ".gemini/config/plugins/shipped-off/skills/hidden-skill/SKILL.md",
            "---\nname: hidden-skill\ndescription: Should not load.\n---\n",
        )
        # Built-in plugin skill
        save(
            self.root / ".gemini/antigravity/builtin/plugins/core-pack/plugin.json",
            json.dumps({"name": "core-pack"}),
        )
        save(
            self.root / ".gemini/antigravity/builtin/plugins/core-pack/skills/core-helper/SKILL.md",
            "---\nname: core-helper\ndescription: Builtin plugin helper.\n---\n",
        )
        # Workspace plugin skill
        save(
            ws / ".agents/plugins/team-kit/plugin.json",
            json.dumps({"name": "team-kit"}),
        )
        save(
            ws / ".agents/plugins/team-kit/skills/team-lint/SKILL.md",
            "---\nname: team-lint\ndescription: Team lint workflow.\n---\n",
        )

        res = health.Audit(self.root, workspace=ws).run()
        by_name = {r["name"]: r for r in res["rows"]}
        self.assertIn("drive-search", by_name)
        self.assertEqual(by_name["drive-search"]["group"], "插件")
        self.assertEqual(by_name["drive-search"]["plugin"], "gdrive-plugin")
        self.assertIn("Antigravity", by_name["drive-search"]["clients"])
        self.assertNotIn("hidden-skill", by_name)
        self.assertIn("core-helper", by_name)
        self.assertEqual(by_name["core-helper"]["group"], "系统")
        self.assertIn("team-lint", by_name)
        self.assertEqual(by_name["team-lint"]["group"], "项目")

    def test_papers_disclose_network_dependency(self):
        for net_form in ("pro", "all", "finance", "fin", "domains-all"):
            self.assertTrue(papers.needs_network(net_form), net_form)
        for offline_form in ("screen", "quick", "code", "dev", "sec", "sci", "ind", "mat", "med", "off", "sheets", "office"):
            self.assertFalse(papers.needs_network(offline_form), offline_form)
        info = web_report.papers_info()
        self.assertTrue(info["fin"]["needs_network"])
        self.assertTrue(info["domains-all"]["needs_network"])
        self.assertIn("联网", info["fin"]["scope"])
        self.assertIn("联网", info["domains-all"]["scope"])
        self.assertFalse(info["dev"]["needs_network"])

    def test_results_page_surfaces_zero_read_short_form_and_ceiling_warnings(self):
        import results_page

        def make_rows(n, *, read_first=False, off_score=70.0, on_score=70.0, skill=""):
            rows = []
            for i in range(n):
                rec = "karpathy-guidelines" if (read_first and i == 0) else ""
                status = (
                    ("有读取或激活记录" if rec else "未检测到指定项读取")
                    if skill
                    else "自主选择"
                )
                rows.append(
                    dict(
                        task=f"t{i}",
                        off=dict(
                            model="gemini-4-neon-medium", effort="default", prompt_hash="h",
                            seconds=10.0, total=100, input_tokens=100, cached_input_tokens=0,
                            output_tokens=0, uncached_plus_output=100, passed=1, tests=1,
                            score=off_score, continuous=off_score, reads="", injected="",
                            skill_count=0, assignment_status="关闭", skill_records="",
                        ),
                        on=dict(
                            model="gemini-4-neon-medium", effort="default", prompt_hash="h",
                            seconds=12.0, total=110, input_tokens=110, cached_input_tokens=0,
                            output_tokens=0, uncached_plus_output=110, passed=1, tests=1,
                            score=on_score, continuous=on_score, reads=rec, injected="",
                            skill_count=10, assignment_status=status, skill_records=rec,
                        ),
                    )
                )
            return rows

        def make_summary(n, *, reads=0, off_score=70.0, on_score=70.0):
            return dict(
                off=dict(seconds=10.0 * n, commands=n, total=100 * n, input_tokens=100 * n, cached_input_tokens=0, output_tokens=0, uncached_plus_output=100 * n, passed=n, tests=n, score=off_score, continuous=off_score, median_seconds=10.0, reads=0, full=n if off_score == 100 else 0),
                on=dict(seconds=12.0 * n, commands=n, total=110 * n, input_tokens=110 * n, cached_input_tokens=0, output_tokens=0, uncached_plus_output=110 * n, passed=n, tests=n, score=on_score, continuous=on_score, median_seconds=12.0, reads=reads, full=n if on_score == 100 else 0),
                score=dict(delta=on_score - off_score, win=0, tie=n, loss=0, sign_p=1.0),
                continuous=dict(delta=on_score - off_score, win=0, tie=n, loss=0, sign_p=1.0),
                wall=20.0,
                with_grading=22.0,
            )

        out = self.root / "rep1"
        out.mkdir()
        results_page.render(
            out,
            make_rows(3, read_first=False, off_score=96.0, on_score=96.0),
            make_summary(3, reads=0, off_score=96.0, on_score=96.0),
            dict(provider="agy", workers=2, profile="screen", skill=""),
        )
        html_short_zero = (out / "index.html").read_text("utf8")
        self.assertIn("零触发提示", html_short_zero)
        self.assertIn("--skill", html_short_zero)
        self.assertIn("短卷波动提示", html_short_zero)
        self.assertIn("高分天花板提示", html_short_zero)

        out2 = self.root / "rep2"
        out2.mkdir()
        results_page.render(
            out2,
            make_rows(7, read_first=True, off_score=70.0, on_score=80.0, skill="karpathy-guidelines"),
            make_summary(7, reads=1, off_score=70.0, on_score=80.0),
            dict(provider="agy", workers=2, profile="dev", skill="karpathy-guidelines"),
        )
        html_normal = (out2 / "index.html").read_text("utf8")
        self.assertNotIn("零触发提示", html_normal)
        self.assertNotIn("短卷波动提示", html_normal)
        self.assertNotIn("高分天花板提示", html_normal)

    def test_shared_helpers_package_imports_and_compare_without_magic_216(self):
        import compare
        import rebuild_manifest
        from scripts import health as pkg_health, report30 as pkg_report30, web_report as pkg_web

        self.assertIsNotNone(pkg_health)
        self.assertIsNotNone(pkg_report30)
        self.assertIsNotNone(pkg_web)

        self.assertEqual(papers.title("screen"), "极速体检")
        self.assertEqual(papers.title("quick"), "快速跑分")
        self.assertEqual(papers.title("pro"), "专业测评")
        self.assertEqual(papers.title("dev"), "软件工程")
        self.assertEqual(papers.title("missing", "兜底"), "兜底")

        self.assertEqual(
            local_profile.est_text_tokens("demo 中文说明") + 6,
            health.row_est_tokens({"name": "demo", "description": "中文说明"}),
        )

        self.assertTrue(rebuild_manifest._is_non_runtime("test_upgrade.py"))
        self.assertTrue(rebuild_manifest._is_non_runtime("tests/test_upgrade.py"))
        self.assertTrue(rebuild_manifest._is_non_runtime("tests/__init__.py"))
        self.assertFalse(rebuild_manifest._is_non_runtime("source/task/verifier/test_outputs.py"))
        self.assertTrue(rebuild_manifest._is_non_runtime("README.md"))
        self.assertTrue(rebuild_manifest._is_non_runtime("docs/CONTRIBUTING.md"))
        self.assertFalse(rebuild_manifest._is_non_runtime("scripts/health.py"))
        self.assertFalse(rebuild_manifest._is_non_runtime("forms/screen.json"))

        # Legacy config without "counts" and skill_count=17 (not magic 216) must validate cleanly
        paper = papers.read("screen")
        cfg = dict(
            id="legacy17", profile="screen", provider="codex", model="demo", effort="low",
            skills="abcdef1234567890",
            form=doctor.sha_file(papers.path("screen")),
        )
        rows = []
        for i, task in enumerate(paper["chosen"]):
            rec = dict(
                model="demo", effort="low", prompt_hash=task, total=10, seconds=1.0,
                start=i * 2, end=i * 2 + 1, verified=i * 2 + 2, uncached_plus_output=10,
                verifier=doctor.sha_file(papers.BASE / "source" / task / "verifier/test_outputs.py"),
            )
            rows.append(dict(
                task=task,
                on=dict(rec, skill_count=17, score=100, continuous=100.0),
                off=dict(rec, skill_count=0, score=100, continuous=100.0),
            ))
        side = dict(total=30, seconds=3.0, uncached_plus_output=30, score=100, continuous=100.0)
        summary = dict(
            on=side, off=side,
            score={"delta": 0.0}, continuous={"delta": 0.0}, wall=5.0, with_grading=6.0,
        )
        out_row = compare.load_report(
            dict(selection=paper, rows=rows, summary=summary, agent="codex"), cfg
        )
        self.assertEqual(out_row[5], 17)

    def test_modular_health_split_issue_codes_and_explicit_codex_params(self):
        import advanced
        import health_agy
        import health_clients
        import health_codex
        import health_common

        self.assertIsNotNone(health_common)
        self.assertIsNotNone(health_codex)
        self.assertIsNotNone(health_agy)
        hc_lines = Path(health_clients.__file__).read_text("utf8").count("\n") + 1
        self.assertLess(hc_lines, 600)

        long_skill = save(
            self.root / ".agents/skills/long-one/SKILL.md",
            "---\nname: long-one\ndescription: " + ("word " * 80) + "\n---\nSee scripts/missing.py\n",
        )
        prof = local_profile.profile(long_skill)
        self.assertIn("long_description", prof["issue_codes"])
        self.assertIn("broken_reference", prof["issue_codes"])

        # Rewording Chinese display copy must NOT break long_description / file_issues classification
        synthetic_audit = {
            "rows": [
                {
                    "name": "reworded-skill",
                    "group": "个人",
                    "path": "/tmp/reworded/SKILL.md",
                    "hash": "h1",
                    "issues": ["说明文字太长了（360 字）"],
                    "issue_codes": ["long_description"],
                    "desc_chars": 200,
                    "savable_tokens": 35,
                    "est_tokens": 90,
                }
            ],
            "summary": {},
        }
        plan = optimize.build_optimization_plan(synthetic_audit)
        kinds = {a["kind"] for a in plan["actions"]}
        self.assertIn("long_descriptions", kinds)
        self.assertNotIn("file_issues", kinds)

        orig_model, orig_effort = advanced.MODEL, advanced.EFFORT
        cmd = advanced.command(["--demo"], model="gpt-explicit", effort="high")
        self.assertIn("gpt-explicit", cmd)
        self.assertIn('model_reasoning_effort="high"', cmd)
        self.assertEqual((advanced.MODEL, advanced.EFFORT), (orig_model, orig_effort))


if __name__ == "__main__":
    unittest.main()
