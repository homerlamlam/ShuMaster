"""Exercise the real filesystem with disposable Skills, never the user's home."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import doctor
from scripts import health, optimize
from scripts.local_io import exclusive


class UndoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.health = self.home / "health"
        self.health.mkdir()
        self.log = self.health / "undo-log.json"
        self.folder = self.home / ".codex/skills/demo"
        self.folder.mkdir(parents=True)
        self.file = self.folder / "SKILL.md"
        self.file.write_text("---\nname: demo\ndescription: First copy\n---\n", "utf8")
        self.audit = health.Audit(self.home).run()
        self.plan = optimize.plan_disable(self.audit, names=["demo"])
        self.disabled = Path(self.plan["moves"][0]["destination"])

    def disable(self):
        outcome = optimize.apply_disable(self.plan, self.health)
        self.assertEqual(len(outcome["applied"]), 1, outcome)
        return optimize.plan_restore(self.health)

    def test_overlapping_name_alias_and_path_selectors_preview_one_move(self):
        self.audit["rows"][0]["declared_name"] = "Display"
        with patch.object(optimize, "_unchanged", wraps=optimize._unchanged) as check:
            plan = optimize.plan_disable(
                self.audit, names=["DEMO", "Display", "display"],
                paths=[self.file, self.folder],
            )
        self.assertTrue(plan["dry_run"])
        self.assertEqual(plan["moves"], self.plan["moves"])
        self.assertEqual(check.call_count, 1)
        self.assertFalse(plan["skipped"])
        self.assertTrue(self.file.exists())

    def test_ambiguous_aliases_do_not_override_an_explicit_path(self):
        original = self.audit["rows"][0]
        other = dict(original, name="other", declared_name="DEMO")
        audit = dict(self.audit, rows=[original, other])
        plan = optimize.plan_disable(
            audit, paths=[self.file], names=["missing", "demo"]
        )
        self.assertEqual(len(plan["moves"]), 1)
        self.assertEqual(plan["moves"][0]["reason"], "按路径指定停用")
        self.assertEqual([x["name"] for x in plan["skipped"]], ["demo", "missing"])
        self.assertFalse(self.log.exists())

    def test_rejected_source_reports_file_or_folder_as_appropriate(self):
        for options, expected in (
            ({"managed": True}, self.file),
            ({"single_file": True}, self.file),
            ({"group": "项目"}, self.folder),
            ({"hash": "edited"}, self.folder),
        ):
            row = dict(self.audit["rows"][0], **options)
            with self.subTest(options=options):
                plan = optimize.plan_disable(dict(rows=[row]), paths=[self.file])
                self.assertFalse(plan["moves"])
                self.assertEqual(plan["skipped"][0]["path"], str(expected))
                self.assertTrue(self.file.is_file())

    def test_failed_journal_write_prevents_move(self):
        with patch.object(optimize, "write_json", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                optimize.apply_disable(self.plan, self.health)
        self.assertTrue(self.file.is_file())
        self.assertFalse(self.disabled.exists())

    def test_unreadable_journal_is_never_replaced(self):
        for original in ("[", "{}", '[{"id":"partial"}]'):
            with self.subTest(original=original):
                self.log.write_text(original, "utf8")
                with self.assertRaises(ValueError):
                    optimize.apply_disable(self.plan, self.health)
                self.assertEqual(self.log.read_text("utf8"), original)
                self.assertTrue(self.file.exists())

    def test_cli_explains_damaged_log_without_touching_it(self):
        self.log.write_text("[", "utf8")
        output = io.StringIO()
        with (patch.object(doctor, "BASE", self.home), patch.object(doctor, "verify"),
              redirect_stderr(output), self.assertRaises(SystemExit) as error):
            doctor.main(["restore", "--apply"])
        self.assertNotEqual(error.exception.code, 0)
        self.assertIn("undo-log.json", output.getvalue())
        self.assertEqual(self.log.read_text("utf8"), "[")

    def test_bad_restore_selector_never_expands_to_all_operations(self):
        self.disable()
        before = self.log.read_bytes()
        for selector in (["--id", ""], ["--scan", "demo"], ["--name", "demo"],
                         ["--last", "--all"], ["--path", str(self.folder)]):
            with (
                self.subTest(selector=selector),
                patch.object(doctor, "BASE", self.home),
                patch.object(doctor, "verify"),
                redirect_stderr(io.StringIO()),
                redirect_stdout(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                doctor.main(["restore", "--apply", *selector])
        self.assertEqual(self.log.read_bytes(), before)
        self.assertTrue(self.disabled.is_dir())
        self.assertFalse(self.folder.exists())

    def test_restore_plan_requires_an_unambiguous_scope(self):
        plan = self.disable()
        op_id = plan["moves"][0]["id"]
        for args in (
            dict(op_id=""),
            dict(op_id=op_id, last=True),
            dict(last=True, restore_all=True),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                optimize.plan_restore(self.health, **args)
        for args in (dict(op_id=op_id), dict(last=True), dict(restore_all=True), {}):
            with self.subTest(args=args):
                self.assertEqual(
                    optimize.plan_restore(self.health, **args)["moves"], plan["moves"]
                )

    def test_new_installation_after_restore_preview_is_left_alone(self):
        plan = self.disable()
        self.folder.mkdir()
        self.file.write_text("new copy", "utf8")
        result = optimize.apply_restore(plan, self.health)
        self.assertFalse(result["restored"])
        self.assertEqual(len(result["errors"]), 1)
        self.assertEqual(list(self.folder.iterdir()), [self.file])
        self.assertEqual(self.file.read_text("utf8"), "new copy")
        self.assertIn("First copy", (self.disabled / "SKILL.md").read_text("utf8"))
        self.assertEqual(optimize.plan_restore(self.health)["pending_count"], 1)

    def test_restore_rejects_an_obsolete_plan_for_the_same_paths(self):
        stale = self.disable()
        optimize.apply_restore(stale, self.health)
        fresh = self.disable()
        result = optimize.apply_restore(stale, self.health)
        self.assertFalse(result["restored"])
        self.assertTrue(self.disabled.is_dir())
        self.assertEqual(optimize.plan_restore(self.health)["moves"], fresh["moves"])

    def test_recheck_skill_after_scan_and_after_preview(self):
        self.file.write_text("edited", "utf8")
        self.assertFalse(optimize.plan_disable(self.audit, names=["demo"])["moves"])
        self.assertFalse(optimize.apply_disable(self.plan, self.health)["applied"])
        self.assertTrue(self.file.exists())

    def test_duplicate_cannot_outlive_its_keeper(self):
        other = self.home / "other/skills/demo/SKILL.md"
        other.parent.mkdir(parents=True)
        other.write_bytes(self.file.read_bytes())
        scanner = health.Audit(self.home)
        for path in (self.file, other):
            scanner.add(path, "个人", "Codex")
        plan = optimize.plan_disable(scanner.summarize(), duplicates=True)
        (move,) = plan["moves"]
        candidate = Path(move["source"]) / "SKILL.md"
        keeper = other if candidate == self.file else self.file
        keeper.write_text("different", "utf8")
        self.assertFalse(optimize.apply_disable(plan, self.health)["applied"])
        self.assertTrue(candidate.is_file())

    def test_cannot_disable_only_remaining_copy_by_mixing_selectors(self):
        other = self.home / "other/skills/demo/SKILL.md"
        other.parent.mkdir(parents=True)
        other.write_bytes(self.file.read_bytes())
        scanner = health.Audit(self.home)
        for path in (self.file, other):
            scanner.add(path, "个人", "Codex")
        plan = optimize.plan_disable(
            scanner.summarize(), duplicates=True, paths=[self.file, other]
        )
        self.assertEqual(len(plan["moves"]), 1)
        self.assertTrue(plan["skipped"])

    def test_reinstalled_identical_document_does_not_move_new_directory(self):
        self.folder.rename(self.home / "previous")
        self.folder.mkdir()
        self.file.write_bytes((self.home / "previous/SKILL.md").read_bytes())
        self.assertFalse(optimize.apply_disable(self.plan, self.health)["applied"])
        self.assertTrue(self.file.exists())

    def test_edited_during_journal_write_stays_in_place(self):
        write = optimize.write_json

        def edit_and_write(path, value):
            write(path, value)
            if self.file.exists():
                self.file.write_text("new version", "utf8")

        with patch.object(optimize, "write_json", edit_and_write):
            result = optimize.apply_disable(self.plan, self.health)
        self.assertFalse(result["applied"])
        self.assertEqual(self.file.read_text("utf8"), "new version")
        self.assertFalse(optimize.plan_restore(self.health)["moves"])

    def test_redirected_backup_parent_is_rejected(self):
        elsewhere = self.home / "other"
        elsewhere.mkdir()
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(elsewhere), str(self.disabled.parent))
        else:
            self.disabled.parent.symlink_to(elsewhere, target_is_directory=True)
        result = optimize.apply_disable(self.plan, self.health)
        self.assertFalse(result["applied"])
        self.assertTrue(self.file.is_file())
        self.assertFalse(list(elsewhere.iterdir()))

    def test_swapped_backup_is_not_restored(self):
        plan = self.disable()
        self.disabled.rename(self.home / "saved")
        self.disabled.mkdir()
        (self.disabled / "SKILL.md").write_text("replacement", "utf8")
        self.assertFalse(optimize.plan_restore(self.health)["moves"])
        self.assertFalse(optimize.apply_restore(plan, self.health)["restored"])
        self.assertFalse(self.folder.exists())

    def test_rename_failure_keeps_the_previous_undo_state(self):
        with patch.object(os, "rename", side_effect=PermissionError("busy")):
            result = optimize.apply_disable(self.plan, self.health)
        self.assertFalse(result["applied"])
        self.assertEqual(len(result["errors"]), 1)
        self.assertTrue(self.file.is_file())
        self.assertFalse(self.disabled.exists())
        self.assertEqual(optimize.plan_restore(self.health)["pending_count"], 0)
        plan = self.disable()
        with patch.object(os, "rename", side_effect=PermissionError("busy")):
            result = optimize.apply_restore(plan, self.health)
        self.assertFalse(result["restored"])
        self.assertTrue(self.disabled.is_dir())
        self.assertEqual(optimize.plan_restore(self.health)["pending_count"], 1)

    def test_interruption_after_move_keeps_recovery_information(self):
        rename = os.rename

        def interrupt(*args, **kwargs):
            rename(*args, **kwargs)
            raise KeyboardInterrupt

        with (
            patch.object(os, "rename", interrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            optimize.apply_disable(self.plan, self.health)
        self.assertTrue(self.disabled.is_dir())
        plan = optimize.plan_restore(self.health)
        self.assertEqual(len(plan["moves"]), 1)
        with (
            patch.object(os, "rename", interrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            optimize.apply_restore(plan, self.health)
        self.assertTrue(self.file.is_file())
        self.assertEqual(optimize.plan_restore(self.health)["pending_count"], 0)

    def test_competing_writer_cannot_overwrite_undo_log(self):
        with exclusive(self.health / "undo-log.lock"):
            with self.assertRaises(RuntimeError):
                optimize.apply_disable(self.plan, self.health)
        self.assertTrue(self.file.is_file())
        plan = self.disable()
        with exclusive(self.health / "undo-log.lock"):
            with self.assertRaises(RuntimeError):
                optimize.apply_restore(plan, self.health)
        self.assertTrue(self.disabled.is_dir())

    def test_legacy_operation_is_restorable_without_rewriting_preview(self):
        self.disabled.parent.mkdir()
        self.folder.rename(self.disabled)
        entry = dict(id="old", name="demo", source=str(self.folder),
                     destination=str(self.disabled), restored=False)
        original = json.dumps([entry])
        self.log.write_text(original, "utf8")
        plan = optimize.plan_restore(self.health, op_id="old")
        self.assertEqual(self.log.read_text("utf8"), original)
        result = optimize.apply_restore(plan, self.health)
        self.assertEqual(result["restored"][0]["id"], "old")
        self.assertTrue(self.file.is_file())

    def test_legacy_backup_replaced_after_preview_stays_in_place(self):
        self.disabled.parent.mkdir()
        self.folder.rename(self.disabled)
        entry = dict(id="old", name="demo", source=str(self.folder),
                     destination=str(self.disabled), restored=False)
        original = json.dumps([entry])
        self.log.write_text(original, "utf8")
        plan = optimize.plan_restore(self.health, op_id="old")
        self.disabled.rename(self.home / "prior-backup")
        self.disabled.mkdir()
        replacement = self.disabled / "SKILL.md"
        replacement.write_text("replacement", "utf8")
        result = optimize.apply_restore(plan, self.health)
        self.assertFalse(result["restored"])
        self.assertTrue(result["errors"])
        self.assertEqual(self.log.read_text("utf8"), original)
        self.assertEqual(replacement.read_text("utf8"), "replacement")
        self.assertFalse(self.folder.exists())
