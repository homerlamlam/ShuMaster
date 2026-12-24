"""Tests for scan speed/caching, multi-agent compatibility, linting, matching, and reversible optimization."""

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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
        self.assertEqual(by_name["my-skill"]["reads"], 1)
        self.assertTrue(by_name["my-skill"]["agy_visible"])
        self.assertEqual(res["visibility"]["antigravity"]["catalog_rows"], 1)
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
        self.assertIn("说明过短", tips_text)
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
        self.assertEqual(res["summary"]["duplicate_groups"], 0)
        self.assertEqual(rows[0]["reads"], 1)
        self.assertTrue(cli_b.is_file())

    def test_optimize_and_reversible_disable_restore(self):
        # Shared canonical + duplicate personal copy
        dup_text = "---\nname: dup-skill\ndescription: " + ("long word " * 45) + "\n---\nBody\n"
        shared = save(self.root / ".agents/skills/dup-skill/SKILL.md", dup_text)
        codex_dup = save(self.root / ".codex/skills/dup-skill/SKILL.md", dup_text)
        sys_skill = save(self.root / ".codex/skills/.system/sys-one/SKILL.md", "---\nname: sys-one\ndescription: Builtin\n---\n")

        audit = health.Audit(self.root).run()
        opt = audit["optimization"]
        self.assertGreater(opt["token_savings"]["from_duplicates"], 0)
        self.assertGreater(opt["token_savings"]["from_long_descriptions"], 0)
        self.assertGreater(opt["token_savings"]["total"], 0)
        self.assertTrue(opt["actions"])

        # Dry-run must NOT move anything
        plan = optimize.plan_disable(audit, duplicates=True, names=["sys-one"])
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


if __name__ == "__main__":
    unittest.main()
