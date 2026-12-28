"""Check resume eligibility in an isolated fixture. No real scan, CLI or model."""
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import run30
from run30 import a, papers

# isort: split
import health
import run_history


class ProbeBoundary(Exception):
    """The next step would spend model quota."""


class ScanBoundary(Exception):
    """The next step would read the user's home."""


class ResumeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "runs" / "sample"
        form = papers.path("screen")
        shutil.copyfile(form, self.base / "screen.json")
        a.save(self.base / "manifest.json", {"screen.json": run30.sha(form)})
        self.root.mkdir(parents=True)
        shutil.copyfile(form, self.root / "frozen.json")
        self.cfg = dict(
            provider="codex",
            id="sample",
            requested_model="demo",
            skill="",
            effort="medium",
            workers=5,
            desktop=False,
            cli="fixture",
            profile="screen",
            model="demo",
            counts={"on": 1, "off": 0},
            inventory={"on": ["sheets"], "off": []},
            form=run30.sha(form),
            bundle=run30.sha(self.base / "manifest.json"),
        )
        a.save(self.root / "config.json", self.cfg)
        a.save(self.root / "ready.json", True)
        for task in papers.read("screen")["chosen"]:
            for arm in ("on", "off"):
                (self.root / arm / task).mkdir(parents=True)
                a.save(self.root / "preflight" / arm / (task + ".json"), dict(
                    count=int(arm == "on"), limit=30, prompt=task, inputs={},
                    prompt_hash=hashlib.sha256(task.encode()).hexdigest()))
        self.last = "3d-scan-calc"

    def attempt(self, effort="medium", extra=(), *, stop_at_scan=False):
        args = run30.parse_args(
            [
                "resume",
                "--confirmed",
                "--id",
                "sample",
                "--agent",
                "codex",
                "--model",
                "demo",
                "--form",
                "screen",
                "--effort",
                effort,
                *extra,
            ]
        )
        with (
            patch.object(run30, "BASE", self.base),
            patch.object(run30, "parse_args", return_value=args),
            patch.object(run30.o, "BANK", self.base, create=True),
            patch.object(a, "MODEL", "demo", create=True),
            patch.object(a, "EFFORT", "medium", create=True),
            patch.dict(os.environ),
            patch.object(health, "scan", return_value=self.base,
                         side_effect=ScanBoundary if stop_at_scan else None),
            patch.object(run_history, "register"),
            patch.object(run30.native, "which", return_value=["fixture"]),
            patch.object(run30.shutil, "which", return_value="fixture"),
            patch.object(run30.sp, "check_output", return_value="fixture"),
            patch.object(run30, "probes", side_effect=ProbeBoundary),
            patch("sys.stdout", new_callable=io.StringIO),
        ):
            run30.main()

    def test_prepared_run_reaches_probe_boundary(self):
        with self.assertRaises(ProbeBoundary):
            self.attempt()

    def test_recent_audit_requires_a_regular_marker_and_offline_report(self):
        folder = self.base / "health/20261011-110022-aaaaa"
        marker = folder / "audit.json"
        marker.mkdir(parents=True)
        (folder / "index.html").write_bytes(b"report")
        with self.assertRaises(ScanBoundary):
            self.attempt(extra=["--recent-audit"], stop_at_scan=True)
        marker.rmdir()
        a.save(marker, dict(rows=[]))
        with self.assertRaises(ProbeBoundary):
            self.attempt(extra=["--recent-audit"], stop_at_scan=True)
        os.utime(marker, (1, 1))
        with self.assertRaises(ScanBoundary):
            self.attempt(extra=["--recent-audit"], stop_at_scan=True)

    def test_missing_control_flags_stop_before_any_probe(self):
        a.save(self.root / "flags.json", {"on": []})
        with (
            patch.object(a, "command", return_value=["synthetic"]),
            patch.object(
                a.sp, "run", side_effect=AssertionError("attempted a paid probe")
            ),
            self.assertRaisesRegex(ValueError, "flags"),
        ):
            run30.probes(self.root, None, self.cfg, resume=True)

    def test_stop_between_codex_probes_blocks_second_call(self):
        a.save(self.root / "flags.json", {"on": [], "off": []})

        def first_probe(*args, **kwargs):
            (self.root.parent / ".stop-sample").touch()
            return subprocess.CompletedProcess(
                [], 0, stdout=b'{"type":"turn.completed"}'
            )

        with (patch.object(a, "command", return_value=["synthetic"]),
              patch.object(a.sp, "run", side_effect=first_probe) as call,
              patch.object(a, "inspect_session", return_value={"thread": "on"}),
              self.assertRaisesRegex(RuntimeError, "SHU_USER_STOP")):
            a.runtime_probes(self.root)
        self.assertEqual(call.call_count, 1)

    def test_stop_between_native_probes_blocks_second_call(self):
        def first_probe(arm, wd, *args):
            (wd / "ready.txt").write_text("OK", "utf8")
            (wd.parents[2] / (".stop-" + wd.parents[1].name)).touch()
            names = ["demo"] if arm == "on" else []
            return dict(
                names=names, count=len(names), first_input=2 if names else 1
            ), {}

        for agent, client in (
            ("claude", run30.native.Native),
            ("gemini", run30.native.Native),
            ("agy", run30.antigravity.Antigravity),
        ):
            runner = Mock(root=self.base / agent, agent=agent, skill="")
            runner.call.side_effect = first_probe
            with (
                self.subTest(agent=agent),
                patch("antigravity.local_names", return_value=set()),
                self.assertRaisesRegex(RuntimeError, "SHU_USER_STOP"),
            ):
                client.probes(runner)
            self.assertEqual(runner.call.call_count, 1)

    def test_codex_probe_failure_preserves_both_saved_inventories(self):
        skill = self.base / "sheets" / "SKILL.md"
        skill.parent.mkdir()
        skill.write_text("fixture", "utf8")
        a.save(
            self.root / "catalog.json", [dict(path=str(skill), sha256=run30.sha(skill))]
        )
        a.save(self.root / "flags.json", {"on": [], "off": []})
        sessions, results = {}, []
        originals = {}
        for arm in ("on", "off"):
            saved = self.root / "evidence" / f"probe{arm}.json"
            a.save(
                saved,
                {"thread": "previous-" + arm, "names": self.cfg["inventory"][arm]},
            )
            originals[saved] = saved.read_bytes()
            sessions[arm] = self.base / (arm + ".jsonl")
            catalog = (
                f"- sheets: (file: {skill.as_posix()})" if arm == "on" else "empty"
            )
            events = [
                dict(type="turn_context", payload=dict(model="demo", effort="medium"))
            ]
            for role, content in (("developer", catalog), ("user", "test")):
                events.append(dict(type="response_item", payload=dict(
                    type="message", role=role, content=[dict(text=content)])))
            sessions[arm].write_text("\n".join(map(json.dumps, events)), "utf8")
            response = json.dumps(dict(thread_id=arm)) + '\n{"type":"turn.completed"}'
            results.append(subprocess.CompletedProcess([], 0, stdout=response.encode()))

        def probe(responses, config):
            with (
                patch.object(a, "command", return_value=["synthetic"]),
                patch.object(a.sp, "run", side_effect=responses),
                patch("skill_evidence.session_path", side_effect=sessions.__getitem__),
                patch.object(run30, "session_path", side_effect=sessions.__getitem__),
                patch("sys.stdout", new_callable=io.StringIO),
            ):
                run30.probes(self.root, None, config, resume=True)

        with self.assertRaises(subprocess.TimeoutExpired):
            probe(
                [results[0], subprocess.TimeoutExpired("synthetic", 1)], self.cfg.copy()
            )
        self.assertEqual({p: p.read_bytes() for p in originals}, originals)
        with self.assertRaisesRegex(RuntimeError, "changed"):
            probe(results, self.cfg.copy())  # Saved config has no matching fingerprint.
        self.assertEqual({p: p.read_bytes() for p in originals}, originals)
        config = self.cfg.copy()
        config.update(
            skills=run30.native.fingerprint([run30.sha(skill)]),
            evidence="session paths + SHA256",
        )
        a.save(self.root / "config.json", config)
        probe(results, config.copy())
        for arm in ("on", "off"):
            evidence = a.read(self.root / "evidence" / f"probe{arm}.json")
            self.assertEqual((evidence["thread"], evidence["model"]), (arm, "demo"))

    def test_targeted_probes_require_only_the_resolved_skill(self):
        def probe(skill, names, count, off=()):
            runner = Mock(skill=skill)
            runner.probes.return_value = {
                "on": dict(
                    thread="on",
                    model="demo",
                    names=names,
                    count=count,
                    method="init.skills",
                ),
                "off": dict(
                    thread="off",
                    model="demo",
                    names=list(off),
                    count=0,
                    method="init.skills",
                ),
            }
            cfg = dict(
                provider="claude", requested_model="demo", effort="medium", skill=skill
            )
            with patch("sys.stdout", new_callable=io.StringIO):
                run30.probes(self.root, runner, cfg, resume=False)
            return cfg["inventory"]["on"]

        target = ["suite:sheets"]
        both = ["other", *target]
        self.assertEqual(probe("sheets", target, 1), target)
        self.assertEqual(probe("", both, 2), both)
        for args in ((both, 2), (["other"], 1), (target, 2), (target, 1, ["other"])):
            with self.subTest(args=args), self.assertRaises((RuntimeError, ValueError)):
                probe("sheets", *args)

    def test_targeted_resume_rejects_mixed_inventory_before_retry_or_probes(self):
        args = ["--skill", "sheets"]
        a.save(self.root / "config.json", dict(self.cfg, skill="sheets"))
        with self.assertRaises(ProbeBoundary):
            self.attempt(extra=args)
        # Preflight counts agree with the saved catalog and no trials exist yet.
        with patch.object(run30, "isolate_failed_trials") as archive:
            for on, off in ((["other", "sheets"], []), (["sheets"], ["other"])):
                inventory = {"on": on, "off": off}
                counts = {arm: len(names) for arm, names in inventory.items()}
                for arm, count in counts.items():
                    for path in (self.root / "preflight" / arm).glob("*.json"):
                        a.save(path, dict(a.read(path), count=count))
                a.save(
                    self.root / "config.json",
                    dict(self.cfg, skill="sheets", counts=counts, inventory=inventory),
                )
                for extra in (args, [*args, "--retry-failed"]):
                    with (
                        self.subTest(args=extra, inventory=inventory),
                        self.assertRaises((RuntimeError, ValueError)),
                    ):
                        self.attempt(extra=extra)
            archive.assert_not_called()

    def test_targeted_trial_rejects_unrelated_reads_and_activations(self):
        cfg = dict(self.cfg, provider="claude", skill="sheets")
        run = dict(k=self.last, arm="on", model="demo", effort="medium", skill_count=1)
        ev = dict(
            model="demo",
            names=["sheets"],
            count=1,
            injected=[],
            confirmed=[],
            read_paths=[],
        )
        run30.check_trial_config(run, ev, cfg, "on", self.last)
        for key in ("injected", "confirmed"):
            run30.check_trial_config(run, {**ev, key: ["sheets"]}, cfg, "on", self.last)
            with self.subTest(key=key), self.assertRaises((RuntimeError, ValueError)):
                run30.check_trial_config(
                    run, {**ev, key: ["sheets", "other"]}, cfg, "on", self.last
                )

    def save_trial(self, arm):
        name = self.last + ".json"
        pre = a.read(self.root / "preflight" / arm / name)
        a.save(
            self.root / "runs" / arm / name,
            dict(
                k=self.last,
                arm=arm,
                model="demo",
                effort="medium",
                skill_count=pre["count"],
                prompt_hash=pre["prompt_hash"],
                exit_code=0,
                total=5,
                usage=[{"input_tokens": 3, "output_tokens": 2}],
            ),
        )
        a.save(
            self.root / "evidence" / arm / name,
            dict(
                thread="finished", names=self.cfg["inventory"][arm], count=pre["count"]
            ),
        )

    def test_invalid_accounting_or_inventory_stops_before_probes(self):
        for changes in (
            {"exit_code": False}, {"skill_count": True}, {"total": 6}, {"total": True},
            {"usage": [1]}, {"usage": [{"input_tokens": -1, "output_tokens": 6}]},
        ):
            with self.subTest(changes=changes):
                self.save_trial("on")
                path = self.root / "runs/on" / (self.last + ".json")
                a.save(path, {**a.read(path), **changes})
                with self.assertRaisesRegex(RuntimeError, self.last):
                    run30.check_resume(self.root, papers.path("screen"))

    def test_current_config_requires_provider_evidence_even_before_new_probes(self):
        self.save_trial("on")
        path = self.root / "evidence/on" / (self.last + ".json")
        saved = a.read(path)
        for provider, method, flags in (
            ("codex", "session paths + SHA256", {"path_hashes_verified": True}),
            ("claude", "init.skills", {"native_inventory_verified": True}),
            (
                "gemini",
                "skills list --all before and after",
                {"native_inventory_verified": True},
            ),
            (
                "agy",
                run30.antigravity.METHOD,
                {"agy_mask_checked": True, "agy_permissions_checked": True},
            ),
        ):
            cfg = dict(self.cfg, provider=provider, evidence=method)
            a.save(self.root / "config.json", cfg)
            valid = dict(saved, **flags, injected=[], read_paths=[])
            if provider != "codex":
                valid.update(model="demo", method=method, confirmed=[])
            a.save(path, valid)
            self.assertEqual(run30.check_resume(self.root, papers.path("screen")), [])
            for field in (*flags, "injected", "read_paths", "method"):
                with self.subTest(provider=provider, field=field):
                    bad = valid.copy()
                    if field == "method":
                        bad[field] = "different method"
                    else:
                        del bad[field]
                    a.save(path, bad)
                    with self.assertRaisesRegex(RuntimeError, self.last):
                        run30.check_resume(self.root, papers.path("screen"))

    def test_input_change_after_preflight_blocks_first_model_call(self):
        runner = Mock()
        runner.solve.side_effect = AssertionError("model turn reached")
        (self.root / "on" / self.last / "new-file").touch()
        with (patch("sys.stdout", new_callable=io.StringIO),
              self.assertRaisesRegex(RuntimeError, "Unexpected input files")):
            run30.trial(self.root, runner, self.cfg, "on", self.last)
        runner.solve.assert_not_called()

    def test_retry_archives_inconsistent_usage_without_replaying_good_arm(self):
        self.save_trial("on")
        self.save_trial("off")
        path = self.root / "runs/off" / (self.last + ".json")
        a.save(path, dict(a.read(path), total=50))
        other = self.root / "evidence/off" / path.name
        a.save(other, dict(a.read(other), thread="different"))
        (self.root / "source" / self.last / "environment").mkdir(parents=True)
        with self.assertRaises(ProbeBoundary):
            self.attempt(extra=["--retry-failed"])
        self.assertFalse(path.exists())
        [archived] = (self.root / "rejected").glob("retry-*/off/*/run.json")
        self.assertEqual(a.read(archived)["total"], 50)
        self.assertTrue((self.root / "runs/on" / path.name).is_file())

    def test_invalid_session_and_bad_usage_also_fail_at_trial_time(self):
        cfg = dict(self.cfg, provider="claude")
        for bad_run, bad_ev in (({}, {"thread": "   "}), ({"total": 50}, {})):
            with self.subTest(run=bad_run, ev=bad_ev):
                self.save_trial("on")
                name = self.last + ".json"
                path = self.root / "runs/on" / name
                ev = self.root / "evidence/on" / name
                a.save(path, dict(a.read(path), **bad_run))
                a.save(ev, dict(a.read(ev), model="demo", **bad_ev))
                with (patch("sys.stdout", new_callable=io.StringIO),
                      self.assertRaisesRegex(RuntimeError, self.last)):
                    run30.trial(self.root, object(), cfg, "on", self.last)

    def test_retry_does_not_move_first_answer_if_later_inputs_cannot_be_built(self):
        first = papers.read("screen")["chosen"][0]
        (self.root / "source" / first / "environment").mkdir(parents=True)
        drafts = [self.root / "on" / task / "draft.txt" for task in (first, self.last)]
        for draft in drafts:
            draft.write_bytes(b"not graded")
        with self.assertRaises(FileNotFoundError):
            self.attempt(extra=["--retry-failed"])
        self.assertTrue(all(path.is_file() for path in drafts))
        self.assertFalse((self.root / "rejected").exists())

    def test_failed_second_install_restores_both_original_directories(self):
        (self.root / "source" / self.last / "environment").mkdir(parents=True)
        drafts = [self.root / arm / self.last / "draft.txt" for arm in ("on", "off")]
        for draft in drafts:
            draft.write_text(draft.parent.parent.name, "utf8")
        rename = Path.rename

        def fail_once(path, destination):
            if destination == drafts[1].parent and not (path / "draft.txt").exists():
                raise OSError("cannot install second input")
            return rename(path, destination)

        with (
            patch.object(Path, "rename", fail_once),
            self.assertRaisesRegex(OSError, "second input"),
        ):
            run30.isolate_failed_trials(self.root, papers.path("screen"))
        self.assertEqual(
            [p.read_text("utf8") if p.exists() else None for p in drafts], ["on", "off"]
        )

    def test_stop_during_retry_preparation_preserves_work(self):
        (self.root / "source" / self.last / "environment").mkdir(parents=True)
        draft = self.root / "on" / self.last / "draft.txt"
        draft.write_bytes(b"draft")
        prepare = run30.pilot30.prepare_work

        def prepare_then_stop(*args, **kwargs):
            prepare(*args, **kwargs)
            (self.root.parent / ".stop-sample").touch()

        with (patch.object(run30.pilot30, "prepare_work", prepare_then_stop),
              self.assertRaisesRegex(RuntimeError, "SHU_USER_STOP")):
            run30.isolate_failed_trials(self.root, papers.path("screen"))
        self.assertEqual(draft.read_bytes(), b"draft")

    def test_saved_negative_evidence_or_malformed_reads_stop_before_probes(self):
        for changes in ({"path_hashes_verified": False}, {"injected": "sheets"},
                        {"confirmed": [None]}, {"names": ["sheets", 1]}):
            with self.subTest(changes=changes):
                self.save_trial("on")
                ev = self.root / "evidence/on" / (self.last + ".json")
                a.save(ev, dict(a.read(ev), **changes))
                with self.assertRaisesRegex(RuntimeError, self.last):
                    run30.check_resume(self.root, papers.path("screen"))

    def test_saved_model_or_effort_drift_stops_before_probes(self):
        self.save_trial("on")
        path = self.root / "runs/on" / (self.last + ".json")
        saved = a.read(path)
        for key in ("model", "effort"):
            with self.subTest(key=key):
                a.save(path, {**saved, key: "changed"})
                with self.assertRaisesRegex(RuntimeError, self.last):
                    self.attempt()

    def test_saved_answer_from_different_task_or_arm_is_rejected(self):
        self.save_trial("on")
        path = self.root / "runs/on" / (self.last + ".json")
        saved = a.read(path)
        for change in (dict(arm="off"), dict(k="another")):
            with self.subTest(change=change):
                a.save(path, {**saved, **change})
                with self.assertRaisesRegex(RuntimeError, self.last):
                    self.attempt()

    def test_saved_inventory_drift_stops_before_probes(self):
        for part, change in (
            ("evidence", dict(names=["other"])),
            ("evidence", dict(count=2)),
            ("runs", dict(skill_count=0)),
            ("preflight", dict(count=0)),
        ):
            with self.subTest(part=part, change=change):
                self.save_trial("on")
                path = self.root / part / "on" / (self.last + ".json")
                saved = a.read(path)
                a.save(path, {**saved, **change})
                try:
                    with self.assertRaisesRegex(RuntimeError, self.last):
                        self.attempt()
                finally:
                    a.save(path, saved)

    def test_missing_native_model_evidence_stops_before_probes(self):
        self.save_trial("on")
        a.save(self.root / "config.json", dict(self.cfg, provider="gemini"))
        with self.assertRaisesRegex(RuntimeError, self.last):
            run30.check_resume(self.root, papers.path("screen"))

    def test_valid_native_evidence_still_accepted(self):
        self.save_trial("on")
        path = self.root / "evidence/on" / (self.last + ".json")
        a.save(path, dict(a.read(path), model="demo"))
        for provider in ("claude", "gemini", "agy"):
            with self.subTest(provider=provider):
                a.save(self.root / "config.json", dict(self.cfg, provider=provider))
                run30.check_resume(self.root, papers.path("screen"))

    def test_codex_model_is_still_required_at_trial_time(self):
        self.save_trial("on")
        with (
            patch.object(run30, "codex_context"),
            patch("sys.stdout", new_callable=io.StringIO),
        ):
            with self.assertRaisesRegex(RuntimeError, "Model changed"):
                run30.trial(self.root, None, self.cfg, "on", self.last)

    def test_finished_retry_is_allowed_and_default_codex_effort_is_rechecked(self):
        (self.root / "rejected/on" / self.last).mkdir(parents=True)
        self.save_trial("on")
        (self.root / "on" / self.last / "answer.txt").write_text(
            "a finished answer", "utf8"
        )
        with self.assertRaises(ProbeBoundary):
            self.attempt(effort="default")

    def test_new_file_in_unstarted_work_is_preserved_and_rejected(self):
        extra = self.root / "off" / self.last / "extra.txt"
        extra.write_text("extra", "utf8")
        with self.assertRaisesRegex(RuntimeError, "input"):
            self.attempt()
        self.assertEqual(extra.read_text("utf8"), "extra")

    def test_pristine_and_changed_task_inputs(self):
        for arm in ("on", "off"):
            pre = self.root / "preflight" / arm / (self.last + ".json")
            inputs = {"data.txt": hashlib.sha256(b"same").hexdigest()}
            a.save(pre, dict(a.read(pre), inputs=inputs))
            (self.root / arm / self.last / "data.txt").write_bytes(b"same")
        with self.assertRaises(ProbeBoundary):
            self.attempt()
        changed = self.root / "on" / self.last / "data.txt"
        changed.write_bytes(b"edit")
        with self.assertRaisesRegex(RuntimeError, "input"):
            self.attempt()
        self.assertEqual(changed.read_bytes(), b"edit")

    def test_missing_input_in_unstarted_work(self):
        for arm in ("on", "off"):
            pre = self.root / "preflight" / arm / (self.last + ".json")
            a.save(
                pre,
                dict(
                    a.read(pre),
                    inputs={"missing.txt": hashlib.sha256(b"lost").hexdigest()},
                ),
            )
        with self.assertRaisesRegex(RuntimeError, "input"):
            self.attempt()

    def test_finished_and_unstarted_arms_must_have_started_equal(self):
        self.save_trial("on")
        pre = self.root / "preflight/on" / (self.last + ".json")
        a.save(pre, dict(a.read(pre), inputs={"other": None}))
        with self.assertRaisesRegex(RuntimeError, "input"):
            self.attempt()

    def test_repeated_session_stops_before_probes(self):
        self.save_trial("on")
        self.save_trial("off")
        with self.assertRaisesRegex(RuntimeError, "Repeated session"):
            self.attempt()

    def test_broken_evidence_is_preserved(self):
        self.save_trial("on")
        evidence = self.root / "evidence/on" / (self.last + ".json")
        evidence.write_bytes(b'{"thread":')
        with self.assertRaisesRegex(RuntimeError, self.last):
            self.attempt()
        self.assertEqual(evidence.read_bytes(), b'{"thread":')

    def test_stop_request_is_preserved(self):
        marker = self.root.parent / ".stop-sample"
        marker.touch()
        with self.assertRaisesRegex(RuntimeError, "SHU_USER_STOP"):
            self.attempt()
        self.assertTrue(marker.exists())

    def test_incomplete_preparation_stops_before_probes(self):
        a.save(self.root / "ready.json", False)
        with self.assertRaisesRegex(RuntimeError, "Incomplete setup"):
            self.attempt()

    def test_changed_form_stops_before_probes(self):
        a.save(self.root / "frozen.json", papers.read("quick"))
        with self.assertRaisesRegex(RuntimeError, "Form changed"):
            self.attempt()

    def test_incomplete_saved_result_stops_before_probes(self):
        a.save(self.root / "runs/on" / (self.last + ".json"), {"exit_code": 1})
        with self.assertRaisesRegex(RuntimeError, self.last):
            self.attempt()

    def test_missing_answer_requires_a_complete_grade_to_resume(self):
        self.save_trial("on")
        (self.root / "on" / self.last).rmdir()
        with self.assertRaisesRegex(RuntimeError, self.last):
            run30.check_resume(self.root, papers.path("screen"))
        verifier = self.root / "source" / self.last / "verifier/test_outputs.py"
        verifier.parent.mkdir(parents=True)
        verifier.write_bytes(b"# fixture")
        checks = self.root / "verify/on/checks" / self.last
        a.save(checks / "score.json", dict(
            verifier=run30.sha(verifier), score=1, passed=1, tests=1, end=3))
        with self.assertRaisesRegex(RuntimeError, self.last):
            run30.check_resume(self.root, papers.path("screen"))
        (checks / "tests.xml").write_text(
            '<testsuite><testcase name="check"/></testsuite>', "utf8"
        )
        with self.assertRaises(ProbeBoundary):
            self.attempt(extra=["--retry-failed"])
        self.assertFalse((self.root / "rejected").exists())
        verifier.write_bytes(b"# changed")
        with self.assertRaisesRegex(ValueError, "verifier"):
            self.attempt(extra=["--retry-failed"])
        self.assertTrue((checks / "score.json").exists())

    def test_mismatched_pair_stops_before_probes(self):
        path = self.root / "preflight/off" / (self.last + ".json")
        a.save(
            path,
            dict(
                a.read(path),
                prompt="changed",
                prompt_hash=hashlib.sha256(b"changed").hexdigest(),
            ),
        )
        with self.assertRaisesRegex(RuntimeError, self.last):
            self.attempt()

    def test_partial_trace_in_last_pair_stops_before_probes(self):
        trace = self.root / "trace/off" / (self.last + ".jsonl")
        trace.parent.mkdir(parents=True)
        trace.write_bytes(b"partial")
        with self.assertRaisesRegex(RuntimeError, self.last):
            self.attempt()
        self.assertEqual(trace.read_bytes(), b"partial")

    def test_unfinished_fallback_stops_before_probes(self):
        (self.root / "rejected/on" / self.last).mkdir(parents=True)
        with self.assertRaisesRegex(RuntimeError, self.last):
            self.attempt()

    def test_changed_prompt_stops_before_probes(self):
        path = self.root / "preflight/off" / (self.last + ".json")
        a.save(path, dict(a.read(path), prompt="changed"))
        with self.assertRaisesRegex(RuntimeError, self.last):
            self.attempt()

    def test_changed_explicit_effort_stops_before_probes(self):
        with self.assertRaisesRegex(RuntimeError, "Incompatible resume"):
            self.attempt(effort="high")

    def test_incompatible_retry_does_not_move_unfinished_work(self):
        partial = self.root / "on" / self.last / "draft.txt"
        partial.write_text("partial", "utf8")
        a.save(self.root / "config.json", dict(self.cfg, cli="different"))
        with self.assertRaisesRegex(RuntimeError, "Incompatible resume"):
            self.attempt(extra=["--retry-failed"])
        self.assertEqual(partial.read_text("utf8"), "partial")
        self.assertFalse((self.root / "rejected").exists())

    def test_retry_preparation_failure_preserves_partial_work_and_trace(self):
        work = self.root / "on" / self.last / "draft.txt"
        work.write_text("draft", "utf8")
        trace = self.root / "trace/on" / (self.last + ".jsonl")
        trace.parent.mkdir(parents=True)
        trace.write_bytes(b"partial")
        with (
            patch.object(
                run30.pilot30, "prepare_work", side_effect=OSError("disk full")
            ),
            self.assertRaisesRegex(OSError, "disk full"),
        ):
            self.attempt(extra=["--retry-failed"])
        self.assertEqual(work.read_text("utf8"), "draft")
        self.assertEqual(trace.read_bytes(), b"partial")
        self.assertFalse((self.root / "rejected").exists())

    def test_unpaired_grade_is_rejected_then_archived_on_explicit_retry(self):
        grade = self.root / "verify/on/checks" / self.last / "score.json"
        (self.root / "source" / self.last / "environment").mkdir(parents=True)
        a.save(grade, {"previous": True})
        with self.assertRaisesRegex(RuntimeError, self.last):
            self.attempt()
        self.assertTrue(grade.exists())
        with self.assertRaises(ProbeBoundary):
            self.attempt(extra=["--retry-failed"])
        self.assertFalse(grade.exists())
        [saved] = (self.root / "rejected").glob("retry-*/on/*/checks/score.json")
        self.assertTrue(a.read(saved)["previous"])

    def test_retry_failed_isolates_partial_trial_and_reaches_probe_boundary(self):
        self.save_trial("on")
        src_env = self.root / "source" / self.last / "environment"
        src_env.mkdir(parents=True)
        (src_env / "data.txt").write_bytes(b"orig")
        pre = self.root / "preflight/off" / (self.last + ".json")
        inputs = {"data.txt": hashlib.sha256(b"orig").hexdigest()}
        a.save(pre, dict(a.read(pre), inputs=inputs))
        pre_on = self.root / "preflight/on" / (self.last + ".json")
        a.save(pre_on, dict(a.read(pre_on), inputs=inputs))
        (self.root / "off" / self.last / "data.txt").write_bytes(b"corrupted")
        (self.root / "off" / self.last / "partial.txt").write_text("junk", "utf8")
        trace = self.root / "trace/off" / (self.last + ".jsonl")
        trace.parent.mkdir(parents=True, exist_ok=True)
        trace.write_bytes(b"partial-trace")
        # Plain resume still strictly rejects partial trace.
        with self.assertRaisesRegex(RuntimeError, self.last):
            self.attempt()
        # With --retry-failed, partial trial is archived and clean input restored.
        with self.assertRaises(ProbeBoundary):
            self.attempt(extra=("--retry-failed",))
        self.assertTrue((self.root / "runs/on" / (self.last + ".json")).is_file())
        self.assertFalse(trace.exists())
        self.assertEqual(
            (self.root / "off" / self.last / "data.txt").read_bytes(), b"orig"
        )
        self.assertFalse((self.root / "off" / self.last / "partial.txt").exists())
        archived = list(
            (self.root / "rejected").glob("retry-*/off/" + self.last + "/trace.jsonl")
        )
        self.assertEqual(len(archived), 1)
        self.assertEqual(archived[0].read_bytes(), b"partial-trace")
