"""Codex plugin discovery and runtime evidence, without an account or model."""

import io
import json
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from run30 import a

bench = a.bench


class CodexTests(unittest.TestCase):
    def setUp(self):
        stdout_patch = patch("sys.stdout", new_callable=io.StringIO)
        stdout_patch.start()
        self.addCleanup(stdout_patch.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.skills = []
        for name in ("local", "plugin:remote", "plugin:explicit", "disabled"):
            path = self.root / name.split(":")[-1] / "SKILL.md"
            path.parent.mkdir()
            path.write_text(name, "utf8")
            self.skills.append(
                {"name": name, "path": str(path), "enabled": name != "disabled"}
            )
        policy = self.root / "explicit/agents/openai.yaml"
        policy.parent.mkdir()
        policy.write_text("policy:\n  allow_implicit_invocation: false\n", "utf8")

    def stage(self, remaining=None):
        if remaining is None:
            remaining = [dict(s, enabled=False) for s in self.skills]
        with (
            patch.object(
                bench, "list_skills", side_effect=[self.skills, remaining] * 3
            ),
            patch("time.sleep"),
            patch("subprocess.run"),
        ):
            return a.stage(self.root)

    def test_control_disables_even_explicit_only_skills(self):
        paths = self.stage()
        self.assertEqual(
            paths, {self.root / k / "SKILL.md" for k in ("local", "remote")}
        )
        flags = a.read(self.root / "flags.json")
        self.assertNotIn("skills.config", str(flags["on"]))
        for skill in self.skills:
            self.assertIn(skill["name"], str(flags["off"]))

    def stage_one(self, skill="remote", *, resume=False, restricted=None):
        off = [dict(s, enabled=False) for s in self.skills]
        if restricted is None:
            restricted = [dict(s, enabled=i == 1) for i, s in enumerate(self.skills)]
        with (
            patch.object(
                bench, "list_skills", side_effect=[self.skills, off, restricted] * 3
            ) as query,
            patch("time.sleep"),
            patch("subprocess.run") as run,
        ):
            a.stage(self.root, skill=skill, resume=resume)
        if resume:
            run.assert_not_called()
        flags = a.read(self.root / "flags.json")
        for arm, request in zip(("off", "on"), query.call_args_list[1:], strict=True):
            self.assertEqual(request.args, (self.root / arm, flags[arm]))
            overrides = tomllib.loads(flags[arm][-1])["skills"]["config"]
            self.assertFalse(any(r["enabled"] for r in overrides))
            self.assertEqual(
                {r["name"] for r in overrides},
                {
                    s["name"]
                    for i, s in enumerate(self.skills)
                    if arm == "off" or i != 1
                },
            )
        return a.read(self.root / "catalog.json")

    def test_selected_skill_is_the_only_enabled_path_before_any_probe(self):
        (target,) = self.stage_one()
        self.assertEqual(target["name"], "plugin:remote")
        self.assertEqual(target["path"], self.skills[1]["path"])
        self.assertEqual(self.stage_one("PLUGIN:REMOTE", resume=True), [target])

    def test_selected_missing_disabled_explicit_only_or_ambiguous_never_starts(self):
        for name in ("typo", "wrong:remote", "disabled", "plugin:explicit"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.stage_one(name)
        self.skills.append(dict(self.skills[0], name="other:remote"))
        with self.assertRaises(ValueError):
            self.stage_one("remote")
        self.skills[-1].update(name="plugin:remote", enabled=False)
        with self.assertRaises(ValueError):
            self.stage_one("plugin:remote")
        self.skills.pop()
        self.skills[1]["name"] = "invalid\nname"
        with self.assertRaises(ValueError):
            self.stage_one("remote")
        self.assertFalse((self.root / "flags.json").exists())
        self.assertFalse((self.root / "catalog.json").exists())

    def test_selected_rechecks_enabled_paths_even_if_not_prompt_visible(self):
        for enabled in ({0}, {1, 2}, {1, 3}, set()):
            restricted = [
                dict(s, enabled=i in enabled) for i, s in enumerate(self.skills)
            ]
            with (
                self.subTest(enabled=enabled),
                self.assertRaisesRegex(ValueError, "selected"),
            ):
                self.stage_one(restricted=restricted)
        self.assertFalse((self.root / "flags.json").exists())
        self.assertFalse((self.root / "catalog.json").exists())

    def test_selected_resume_never_overwrites_snapshot(self):
        self.stage_one()
        files = [self.root / name for name in ("flags.json", "catalog.json")]
        saved = [path.read_bytes() for path in files]
        self.skills[0]["name"] = "new"
        with self.assertRaisesRegex(ValueError, "changed"):
            self.stage_one(resume=True)
        self.skills[0]["name"] = "local"
        (self.root / "remote/SKILL.md").write_text("changed", "utf8")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.stage_one(resume=True)
        self.assertEqual([path.read_bytes() for path in files], saved)

    def test_selected_recovery_rejects_explicit_only_leak(self):
        self.stage_one()
        flags = a.read(self.root / "flags.json")["on"]
        hidden_leak = [dict(s, enabled=i in (1, 2)) for i, s in enumerate(self.skills)]
        with (
            patch.object(bench, "list_skills", return_value=hidden_leak),
            patch("time.sleep"),
            self.assertRaisesRegex(ValueError, "did not recover"),
        ):
            a.confirm_plugins(self.root, flags)

    def test_selected_inventory_and_access_are_checked_independently(self):
        self.stage_one("plugin:remote")
        target = (self.root / "remote/SKILL.md").as_posix()
        other = (self.root / "other/remote/SKILL.md").as_posix()
        thread = "b" * 36
        log = self.root / "session.jsonl"

        def inspect(cmd="", name="", path=target):
            injection = (
                f"<skill><name>{name}</name><path>{path}</path></skill>"
                if name
                else "task"
            )
            catalog = f"- {self.skills[1]['name']}: (file: {target})"
            messages = [
                dict(type="message", role=role, content=[dict(text=text)])
                for role, text in (("developer", catalog), ("user", injection))
            ]
            log.write_text("\n".join(
                json.dumps(dict(type="response_item", payload=msg)) for msg in messages
            ), "utf8")
            events = [dict(thread_id=thread), dict(type="item.completed", item=dict(
                type="command_execution", command=cmd, exit_code=0,
            ))]
            with patch("skill_evidence.session_path", return_value=log):
                return a.inspect_session(self.root, "on", events)

        self.assertEqual(inspect()["names"], ["plugin:remote"])
        self.assertEqual(inspect(f'cat "{target}"')["read_paths"], [target])
        self.assertEqual(inspect(name="plugin:remote")["injected"], ["plugin:remote"])
        for args in [
            dict(cmd=f'cat "{other}"'), dict(cmd=f'echo ok; cat "{other}"'),
            dict(name="other:remote"), dict(name="remote", path=other),
        ]:
            with (
                self.subTest(args=args),
                self.assertRaisesRegex(ValueError, "Unexpected"),
            ):
                inspect(**args)
        self.skills[1]["name"] = "plugin:declared"
        self.stage_one("remote")
        self.assertEqual(inspect()["names"], ["remote"])
        self.stage_one("plugin:declared")
        self.assertEqual(inspect(f'cat "{target}"')["confirmed"], ["plugin:declared"])

    def test_control_leak_aborts_before_probe(self):
        with self.assertRaisesRegex(ValueError, "control"):
            self.stage(self.skills)
        self.assertFalse((self.root / "flags.json").exists())
        self.assertFalse((self.root / "catalog.json").exists())

    def test_late_plugins_rebuild_control_flags(self):
        off = [dict(s, enabled=False) for s in self.skills]
        late = off[:1] + self.skills[1:]
        with (
            patch.object(bench, "list_skills", side_effect=[
                self.skills[:1], late, self.skills, off
            ]) as query,
            patch("time.sleep") as sleep,
            patch("subprocess.run"),
        ):
            paths = a.stage(self.root)
        sleep.assert_called_once_with(1)
        self.assertNotIn("plugin:remote", str(query.call_args_list[1].args[1]))
        self.assertIn("plugin:remote", str(query.call_args_list[3].args[1]))
        self.assertIn(self.root / "remote/SKILL.md", paths)

    def test_shared_fallback_after_larger_inventory_is_rejected(self):
        off = [dict(self.skills[0], enabled=False)]
        with (
            patch.object(bench, "list_skills", side_effect=[
                self.skills, off, self.skills[:1], off, self.skills[:1], off
            ]),
            patch("time.sleep"),
            patch("subprocess.run"),
            self.assertRaisesRegex(ValueError, "after 3 attempts"),
        ):
            a.stage(self.root)

    def test_pending_inventory_retries_both_groups(self):
        off = [dict(s, enabled=False) for s in self.skills]
        pending = bench.InventoryPending("loading")
        with (
            patch.object(bench, "list_skills", side_effect=[
                pending, self.skills, pending, self.skills, off
            ]),
            patch("time.sleep") as sleep,
            patch("subprocess.run"),
        ):
            a.stage(self.root)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1, 3])

    def test_incomplete_control_rejected(self):
        with self.assertRaisesRegex(ValueError, "changed"):
            self.stage([])

    def test_plugin_loading_precedes_stable_inventory(self):
        replies = [
            {"id": 1, "result": {}},
            {"method": "notification"},
            {"id": 2, "result": {"marketplaceLoadErrors": []}},
        ]
        snapshots = [self.skills[:1]] * 3 + [self.skills] * 4
        for ident, skills in enumerate(snapshots, 3):
            replies.append(
                {
                    "id": ident,
                    "result": {
                        "data": [
                            {"cwd": str(self.root), "errors": [], "skills": skills}
                        ]
                    },
                }
            )
        with patch("subprocess.Popen") as popen, patch("time.sleep"):
            proc = popen.return_value.__enter__.return_value
            proc.stdout = [json.dumps(r).encode() for r in replies]
            proc.stdin = io.BytesIO()
            self.assertEqual(bench.list_skills(self.root, []), self.skills)
            sent = [json.loads(line) for line in proc.stdin.getvalue().splitlines()]
            self.assertEqual(
                [r["method"] for r in sent],
                ["initialize", "initialized", "plugin/list"]
                + ["skills/list"] * len(snapshots),
            )
            self.assertTrue(all(r["params"]["forceReload"] for r in sent[3:]))
            proc.kill.assert_called_once()

    def test_duplicate_path_rejected(self):
        self.skills.append(self.skills[0])
        with self.assertRaises(ValueError):
            self.stage()

    def test_recovery_requires_frozen_paths(self):
        self.stage()
        with (
            patch.object(bench, "list_skills", return_value=self.skills[:1]) as query,
            patch("time.sleep"),
        ):
            with self.assertRaisesRegex(ValueError, "did not recover"):
                a.confirm_plugins(self.root, [])
            self.assertEqual(query.call_count, 3)

    def test_retry_archives_work_and_never_accepts_second_fallback(self):
        self.check_retry(False)

    def test_recovered_trial_counts_only_valid_attempt(self):
        self.check_retry(True)

    def test_fallback_preserves_first_attempt_if_frozen_inputs_changed(self):
        self.check_retry(True, interrupt="input")

    def test_stop_during_plugin_recovery_blocks_second_attempt(self):
        self.check_retry(True, interrupt="stop")

    def check_retry(self, recover, *, interrupt=None):
        import pilot30
        self.root = self.root / "job"
        self.root.mkdir()
        self.stage()
        task = "sample"
        src = self.root / "source/sample/environment"
        src.mkdir(parents=True)
        (src / "input").write_bytes(b"original")
        pilot30.prepare_work(self.root, "on", task)
        work = self.root / "on/sample"
        a.save(
            self.root / "preflight/on/sample.json",
            dict(
                prompt="test",
                count=2,
                prompt_hash="h",
                inputs=pilot30.input_snapshot(work),
            ),
        )
        events = [
            dict(type="thread.started", thread_id="a" * 36),
            dict(type="turn.completed", usage=dict(input_tokens=3, output_tokens=2)),
        ]

        def execute(cmd, cwd, stdout, **kwargs):
            self.assertEqual((cwd / "input").read_bytes(), b"original")
            (cwd / "input").write_bytes(b"modified")
            if interrupt == "input":
                (src / "input").write_bytes(b"changed after setup")
            for event in events:
                stdout.write(json.dumps(event).encode() + b"\n")
            return a.sp.CompletedProcess(cmd, 0)

        def recover_plugins(*args):
            if interrupt == "stop":
                (self.root.parent / (".stop-" + self.root.name)).touch()
            return self.skills

        second = (
            dict(read_paths=[], injected=[]) if recover else a.PluginFallback("again")
        )
        with (
            patch("subprocess.run", side_effect=execute) as run,
            patch.object(
                a, "inspect_session", side_effect=[a.PluginFallback("missing"), second]
            ),
            patch.object(
                bench,
                "list_skills",
                side_effect=recover_plugins
                if interrupt
                else [self.skills[:1], self.skills],
            ),
            patch("time.sleep"),
        ):
            if interrupt:
                message = (
                    "SHU_USER_STOP" if interrupt == "stop" else "Changed input files"
                )
                with self.assertRaisesRegex(RuntimeError, message):
                    a.solve(self.root, task, "on")
                self.assertEqual(run.call_count, 1)
                self.assertEqual((work / "input").read_bytes(), b"modified")
                self.assertTrue((self.root / "trace/on/sample.jsonl").is_file())
                self.assertFalse((self.root / "runs/on/sample.json").exists())
                return
            if recover:
                self.assertEqual(a.solve(self.root, task, "on")["total"], 5)
            else:
                with self.assertRaises(a.PluginFallback):
                    a.solve(self.root, task, "on")
            self.assertEqual(run.call_count, 2)
        archive = self.root / "rejected/on/sample"
        self.assertEqual((archive / "work/input").read_bytes(), b"modified")
        self.assertEqual(a.read(archive / "attempt.json")["total"], 5)
        self.assertTrue((archive / "sample.jsonl").is_file())
        self.assertTrue((self.root / "trace/on/sample.jsonl").is_file())
        self.assertEqual((self.root / "runs/on/sample.json").exists(), recover)

    def test_session_is_checked_against_independent_snapshot(self):
        self.stage()
        thread = "a" * 36
        log = self.root / ".codex/sessions/1/2/3" / (thread + ".jsonl")
        log.parent.mkdir(parents=True)

        def inspect(arm, names):
            text = f"`r0` = `{self.root.as_posix()}`\n" + "".join(
                f"(file: r0/{name}/SKILL.md)\n" for name in names
            )
            log.write_text(
                "\n".join(
                    json.dumps(
                        {
                            "type": "response_item",
                            "payload": {
                                "type": "message",
                                "role": role,
                                "content": [{"text": text}],
                            },
                        }
                    )
                    for role in ("developer", "user")
                ),
                "utf8",
            )
            with patch.dict("os.environ", {"CODEX_HOME": str(self.root / ".codex")}):
                return a.inspect_session(
                    self.root, arm, [{"type": "thread.started", "thread_id": thread}]
                )

        self.assertEqual(inspect("on", ["local", "remote"])["count"], 2)
        self.assertEqual(inspect("off", [])["count"], 0)
        remote = self.root / "openai-curated-remote/remote"
        remote.parent.mkdir()
        (self.root / "remote").rename(remote)
        self.skills[1]["path"] = str(remote / "SKILL.md")
        self.stage()
        with self.assertRaises(a.PluginFallback):
            inspect("on", ["local", "openai-bundled/remote"])
        with self.assertRaises(ValueError) as failure:
            inspect("on", ["openai-curated-remote/remote"])
        self.assertNotIsInstance(failure.exception, a.PluginFallback)
        remote.rename(self.root / "remote")
        self.skills[1]["path"] = str(self.root / "remote/SKILL.md")
        self.stage()
        for arm, names in [
            ("off", ["remote"]),
            ("on", ["local"]),
            ("on", ["local", "disabled"]),
            ("on", ["local", "remote", "remote"]),
        ]:
            with self.assertRaises(ValueError):
                inspect(arm, names)
        (self.root / "remote/SKILL.md").write_text("changed", "utf8")
        with self.assertRaises(ValueError):
            inspect("on", ["local", "remote"])
