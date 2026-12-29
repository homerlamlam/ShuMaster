"""Offline checks for public tasks, immutable papers and selected Skill groups."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run30

# isort: split
import papers
import question_bank as bank
import skill_choice
import trial_records


class QuestionBankTests(unittest.TestCase):
    def test_exact_public_union(self):
        ids = {t for k in papers.CORE_PROFILES for t in papers.read(k)["chosen"]}
        self.assertEqual(len(ids), 159)
        self.assertEqual(ids, set(bank.ITEMS))
        registry = json.loads((papers.BASE / "method/domains.json").read_bytes())
        origins = {
            (q["source"]["name"], q["source"]["ref"]) for q in bank.ITEMS.values()
        }
        self.assertEqual(len(origins), len(ids))
        for key in ids:
            item = bank.question(key, detail=True)
            self.assertIn(item["domain"], papers.PUBLIC_DOMAINS)
            self.assertTrue(item["topic"] and len(item["tags"]) >= 2)
            self.assertGreater(len(item["summary"]), 15)
            self.assertTrue(item["source"]["ref"])
            self.assertTrue(item["prompt"].strip())
            url = item["source"]["url"]
            if key.startswith("pub-"):
                if key[4:] in registry["tasks"]:
                    self.assertEqual(
                        item["source"]["ref"], registry["tasks"][key[4:]]["source_id"]
                    )
                self.assertIn(url, (papers.BASE / item["card"]).read_text("utf8"))
            elif key not in papers.read("pro")["chosen"]:
                self.assertEqual(url, item["card"])
            else:
                self.assertIn(papers.read("pro")["revision"], url)

    def test_matching_and_tiers(self):
        self.assertEqual(len(bank.search("med", "")), 40)
        self.assertEqual(bank.search("med", "中文字幕")[0]["id"], "field-captions")
        self.assertEqual(bank.search("", "虚构专项"), [])
        self.assertIn("人口", bank.question("sales-pivot-analysis")["title"])
        ids = [
            "field-rough",
            "field-captions",
            "video-silence-remover",
            "field-mix",
            "video-duck",
        ]
        variants = bank.tiers(ids)
        self.assertEqual([len(v) for v in variants.values()], [2, 4, 5])
        self.assertEqual(variants["full"], ids)
        self.assertTrue(all(v == ids[:1] for v in bank.tiers(ids[:1]).values()))
        for bad in [[], ids * 2, ["../test"], ["dialogue-parser"]]:
            with self.assertRaises(ValueError):
                bank.tiers(bad)

    def test_replay_and_tamper(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(bank, "STORE", Path(tmp)),
        ):
            tasks = ["field-rough", "shock-analysis-supply"]
            spec = bank.store(tasks, "复测", saved=True)
            key = spec["profile"]
            self.assertEqual(papers.read(key), spec)
            self.assertEqual(papers.details(key)["network_count"], 1)
            self.assertTrue(papers.needs_media(key))
            self.assertEqual(run30.parse_args(["check", "--form", key]).form, key)
            bank.store(tasks[:1], "复测", saved=False)
            self.assertEqual([p["profile"] for p in bank.saved()], [key])
            path = papers.path(key)
            path.write_text(json.dumps(dict(spec, chosen=["../fake"])), "utf8")
            with self.assertRaises(ValueError):
                papers.read(key)
            with self.assertRaises(ValueError):
                papers.path("saved-../../foo")

    def test_process_skill_does_not_imply_a_coding_benchmark(self):
        import skill_match

        for name in ("using-superpowers", "suite:using-superpowers", "brainstorming"):
            match = skill_match.match_skill(dict(name=name, group="个人"))
            self.assertEqual((match["fit"], match["forms"]), ("低", []))
        unrelated = skill_match.match_skill(dict(name="helper", plugin="superpowers"))
        self.assertNotIn("dev", unrelated["forms"])
        coding = skill_match.match_skill(dict(name="debugging", plugin="superpowers"))
        self.assertIn("dev", coding["forms"])

    def test_office_review_distinguishes_candidates_tiers_and_one_time_paper(self):
        import doctor

        def library(*args):
            return doctor._library(doctor._parse_args(list(args))[1])

        ids = (
            "xlsx-recover-data,sales-pivot-analysis,pub-off-sb-pdf-excel-diff,"
            "offer-letter-generator,exceltable-in-ppt"
        )
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(bank, "STORE", Path(tmp)),
        ):
            review = library("compose", "--tasks", ids)
            self.assertEqual(review["domain_counts"], {"off": 29})
            self.assertEqual(review["preview"]["answers"], 10)
            self.assertEqual(review["preview"]["probes"], 2)
            self.assertEqual(
                review["tier_choices"],
                [
                    dict(tiers=["light"], numbers=[1, 2, 3]),
                    dict(tiers=["medium", "full"], numbers=[1, 2, 3, 4, 5]),
                ],
            )
            rows = review["questions"]
            self.assertEqual([r["number"] for r in rows], [1, 2, 3, 4, 5])
            self.assertEqual([r["id"] for r in rows], ids.split(","))
            self.assertEqual(rows[2]["source"]["ref"], "SB:pdf-excel-diff")
            for row in rows:
                self.assertEqual(row["domain_title"], papers.title("off"))
                self.assertTrue(row["topic"] and row["tags"] and row["summary"])
                self.assertTrue((papers.BASE / row["card"]).is_file())
            self.assertIn("全部可用 Skill", "".join(review["next_steps"]))
            self.assertFalse(list(Path(tmp).iterdir()))
            draft = library("compose", "--tasks", ids, "--draft")
            self.assertNotIn("tier_choices", draft)
            self.assertIn("暂不运行", "".join(draft["next_steps"]))
            self.assertFalse(draft["saved"])
            self.assertEqual(library("saved")["papers"], [])
            reopened = library("saved", "--id", draft["profile"])
            self.assertEqual(reopened["questions"], rows)
            self.assertEqual(reopened["path"], draft["path"])
            self.assertNotIn("tier_choices", reopened)
            self.assertFalse(reopened["saved"])
            reduced = library("compose", "--tasks", ids, "--tier", "light")
            self.assertEqual(reduced["questions"], rows[:3])
            self.assertNotIn("tier_choices", reduced)
            repeated = library(
                "compose", "--tasks",
                "exceltable-in-ppt,pptx-reference-formatting,offer-letter-generator",
            )
            self.assertEqual(
                repeated["tier_choices"],
                [
                    dict(tiers=["light", "medium"], numbers=[1, 3]),
                    dict(tiers=["full"], numbers=[1, 2, 3]),
                ],
            )

    def test_group_is_enforced(self):
        args = run30.parse_args(["check", "--skill", "a", "--skill", "b"])
        self.assertEqual(args.skill, "a,b")
        cfg = dict(provider="gemini", skill=args.skill)
        trial_records.check_skill_arm(cfg, "on", ["b", "plugin:a"], 2)
        for wrong in [["a"], ["a", "c"], ["a", "b", "c"]]:
            with self.assertRaises((ValueError, RuntimeError)):
                trial_records.check_skill_arm(cfg, "on", wrong, len(wrong))
        with self.assertRaises(ValueError):
            skill_choice.resolve_group("a,plugin:a", ["plugin:a", "b"])
        self.assertIn("a", skill_choice.instruction(args.skill))

    def test_cli_preview_save_reopen_and_confirm_boundary(self):
        import contextlib
        import io
        import sys

        import doctor

        def call(*argv):
            messages = io.StringIO()
            with contextlib.redirect_stdout(messages), patch.object(doctor, "verify"):
                doctor.main(list(argv))
            return json.loads(messages.getvalue().split("CHAT_RESULT=")[-1])

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(bank, "STORE", Path(tmp)),
        ):
            ids = "field-rough,field-captions,field-mix"
            self.assertEqual(call("questions", "--domain", "med")["count"], 40)
            item = call("questions", "--tasks", "field-captions", "--detail")
            self.assertIn("draft.srt", item["questions"][0]["prompt"])
            draft = call("compose", "--tasks", ids)
            self.assertEqual(draft["preview"]["answers"], 6)
            self.assertFalse(list(Path(tmp).iterdir()))
            saved = call("compose", "--tasks", ids, "--save", "--title", "口播")
            profile = saved["profile"]
            self.assertEqual(call("saved")["papers"][0]["profile"], profile)
            self.assertEqual(
                call("saved", "--id", profile)["preview"], draft["preview"]
            )
            with (
                patch.object(sys, "argv", ["run30.py", "run", "--form", profile]),
                patch.object(run30, "_client") as client,
                self.assertRaisesRegex(RuntimeError, "confirmation"),
            ):
                run30.main()
            client.assert_not_called()
            with (
                patch.object(sys, "argv", ["run30.py", "check", "--form", profile]),
                patch.object(run30, "verify_files", return_value={}),
                patch.object(run30, "_run") as check,
            ):
                run30.main()
            self.assertEqual(check.call_args.args[-1], ids.split(","))

    def test_codex_allowlist_and_evidence(self):
        import skill_evidence

        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        names = ["suite:cut", "titles", "other"]
        records = []
        for name in names:
            card = root / name.split(":")[-1] / "SKILL.md"
            card.parent.mkdir()
            card.write_text("example", "utf8")
            records.append(dict(path=str(card), name=name, enabled=True))
        control = [dict(r, enabled=False) for r in records]
        filtered = [records[0], records[1], control[2]]
        with (
            patch.object(run30.a.sp, "run"),
            patch.object(
                run30.a.bench, "list_skills", side_effect=[records, control, filtered]
            ),
        ):
            paths = run30.a.stage(root, "titles,cut")
        self.assertEqual(paths, {Path(i["path"]) for i in records[:2]})
        flags = run30.a.read(root / "flags.json")["on"][-1]
        self.assertIn("other", flags)
        self.assertNotIn("titles", flags)
        context = "\n".join(f"- skill (file: {p.as_posix()})" for p in paths)
        events = [dict(thread_id="mock")]
        with (
            patch.object(skill_evidence, "session_path", return_value=root),
            patch.object(skill_evidence, "_context", return_value=(context, [])),
            patch.object(
                skill_evidence, "read_paths", return_value=[records[0]["path"]]
            ) as reads,
        ):
            ev = skill_evidence.inspect_session(root, "on", events)
            self.assertEqual(ev["names"], ["suite:cut", "titles"])
            self.assertEqual(ev["confirmed"], ["suite:cut"])
            reads.return_value = [records[2]["path"]]
            with self.assertRaisesRegex(ValueError, "outside selected"):
                skill_evidence.inspect_session(root, "on", events)
        with (
            patch.object(run30.a.sp, "run"),
            patch.object(run30.a.bench, "list_skills", side_effect=[records, control]),
            self.assertRaisesRegex(ValueError, "aliases"),
        ):
            run30.a.stage(root, "suite:cut,cut")

    def test_native_scopes(self):
        native = run30.native
        args = native.arguments("claude", "demo", "default", "on", "cut,sub")
        self.assertIn("Skill(cut),Skill(sub)", args[args.index("--allowedTools") + 1])
        raw = native._scoped_prompt("prompt", ["cut", "sub"])
        self.assertEqual(
            json.loads(raw.splitlines()[0])["request"]["skills"], ["cut", "sub"]
        )
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        wd = root / "on" / "test"
        wd.mkdir(parents=True)
        with (
            patch.object(native, "which", return_value=["gemini"]),
            patch.object(native, "config_env", return_value={}),
            patch.object(
                native,
                "gemini_catalog",
                side_effect=[
                    (["cut", "sub", "other"], ["disabled"]),
                    (["cut", "sub"], []),
                ],
            ),
        ):
            runner = native.Native(root, "gemini", "demo", "default", skill="sub,cut")
            names, settings = runner._prepare_gemini("on", wd, {})
            self.assertEqual(names, ["cut", "sub"])
            self.assertEqual(
                json.loads(settings)["skills"]["disabled"], ["disabled", "other"]
            )
        agy = run30.antigravity
        for n in ["cut", "sub", "other"]:
            (root / n).mkdir()
            (root / n / "SKILL.md").write_text("test", "utf8")
        with patch.object(agy, "directories", return_value=[root]):
            rules = agy.targeted_permissions(wd, "cut,sub")
        for name in ("cut", "sub"):
            self.assertIn(name, str(rules["allow"]))
            self.assertNotIn(name, str(rules["deny"]))
        self.assertIn("other", str(rules["deny"]))
        self.assertNotIn("other", str(rules["allow"]))

    def test_custom_report_and_group_credit(self):
        import share
        from report_values import on_evidence
        from tests.test_web import screen_report

        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(bank, "STORE", root / "papers"))
        spec = bank.store(
            ["field-rough", "field-captions", "field-mix"], "口播卷", saved=True
        )
        data = screen_report(reads="suite:cut,sub")
        data.update(skill="cut,sub", selection=spec)
        for row, key in zip(data["rows"], spec["chosen"], strict=True):
            row.update(task=key)
            row["on"]["skill_count"] = 2
            run30.report30.assignment(row, data["skill"], ["sub", "suite:cut"])
        self.assertEqual(on_evidence(data["rows"]).for_target("cut,sub"), 1)
        cfg = dict(
            provider="codex", workers=1, profile=spec["profile"], skill=data["skill"]
        )
        run30.report30.render(root, data["rows"], data["summary"], cfg)
        page = (root / "index.html").read_text("utf8")
        for token in ("口播卷", "薯大师自制", "口播精剪", "field-captions"):
            self.assertIn(token, page)
        share.draw(data, root / "share.png")
        self.assertGreater((root / "share.png").stat().st_size, 200)

    def test_local_paper_prepares_identical_inputs_and_resumes(self):
        """Exercise the real setup and recovery code without invoking clients."""
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(bank, "STORE", root / "papers"))
        tasks = ["field-captions", "pub-dev-ev-humaneval-146"]
        spec = bank.store(tasks, "混合卷", saved=False)
        form = papers.path(spec["profile"])
        config = dict(
            provider="codex",
            skill="editor,sub",
            inventory={"on": ["editor", "sub"], "off": []},
            counts={"off": 0, "on": 2},
        )
        run30.a.save(root / "config.json", config)
        for arm in ("off", "on"):
            (root / arm).mkdir()
            run30.a.save(
                root / "evidence" / f"probe{arm}.json",
                dict(count=config["counts"][arm]),
            )
        with (
            patch.object(run30, "ensure_shared_venv"),
            patch.object(
                run30.platform_utils, "resolve_venv", return_value=root / "env"
            ),
        ):
            run30.prepare(root, form)
            run30.pilot30.setup(root, skill=config["skill"])
        run30.a.save(root / "ready.json", True)
        for t in tasks:
            off, on = [
                run30.a.read(root / "preflight" / arm / (t + ".json"))
                for arm in ("off", "on")
            ]
            self.assertEqual(off["prompt"], on["prompt"])
            self.assertEqual(off["inputs"], on["inputs"])
            self.assertIn("editor,sub", on["prompt"])
        self.assertFalse(run30.check_resume(root, form))
        run30.a.save(root / "config.json", dict(config, skill="editor"))
        with self.assertRaises(RuntimeError):
            run30.check_resume(root, form)
