"""Offline regressions for concurrent jobs, evidence boundaries and safe reports."""

import hashlib
import io
import json
import random
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import doctor
import run30

# isort: split
# Runner initializes the shared scripts path for the standalone CLI.
import local_profile
import web_report

import health


def save(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf8")
    return path


class OfflineTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.skill = save(
            self.root / ".agents/skills/demo/SKILL.md",
            "---\nname: demo\ndescription: Local report\n---\n",
        )

    def session(self, name, *events):
        meta = dict(type="session_meta", payload=dict(id=name, cwd="daily"))
        save(
            self.root / ".codex/sessions" / (name + ".jsonl"),
            "\n".join(map(json.dumps, (meta, *events))),
        )

    def test_empty_frontmatter_value_does_not_capture_next_field(self):
        for head, missing in (
            ("name:\ndescription: details", "name"),
            ("description:\nname: demo", "description"),
        ):
            save(self.skill, f"---\n{head}\n---\n")
            info = local_profile.profile(self.skill)
            self.assertIn(f"缺少 {missing} 字段", info["issues"])

    def test_mixed_case_skill_path_and_malformed_session(self):
        alternate = self.skill.with_name("Skill.md")
        if not alternate.exists():
            save(alternate, "Different file on a case-sensitive volume")
        same_file = alternate.samefile(self.skill)
        self.session(
            "broken", {"type": "response_item", "payload": None, "text": "SKILL.md"}
        )
        self.session(
            "valid",
            dict(
                type="response_item",
                payload=dict(
                    type="function_call",
                    call_id="one",
                    arguments=json.dumps(
                        {"cmd": f'cat "{alternate}"'}
                    ),
                ),
            ),
            dict(
                type="response_item",
                payload=dict(
                    type="function_call_output",
                    call_id="one",
                    output="Exit code: 0",
                ),
            ),
        )
        result = health.Audit(self.root).run()
        self.assertEqual(result["summary"]["used"], int(same_file))
        self.assertEqual(result["history"]["unresolved_events"], int(not same_file))
        self.assertEqual(result["history"]["errors"], 1)

    def test_catalog_and_warning_from_separate_threads_do_not_mix(self):
        body = (
            "### Available skills\n"
            f"- \x60r0\x60 = \x60{self.skill.parents[1].as_posix()}\x60\n"
            "- demo: Local report (file: r0/demo/SKILL.md)"
        )
        self.session(
            "one",
            dict(
                type="response_item",
                timestamp="2026-04-01T09:00:00Z",
                payload=dict(type="message", role="developer", content=body),
            ),
        )
        self.session(
            "two",
            dict(
                type="event_msg",
                timestamp="2026-05-01T09:00:00Z",
                payload=dict(
                    message=(
                        "Exceeded skills context budget. "
                        "All skill descriptions were removed."
                    )
                ),
            ),
        )
        report = health.Audit(self.root).run()
        self.assertEqual(report["rows"][0]["visibility"], "可见")
        self.assertFalse(report["visibility"]["codex"]["warning"])

    def test_truncated_line_does_not_erase_prior_claude_evidence(self):
        events = [
            dict(
                sessionId="a",
                message=dict(
                    content=[
                        dict(
                            type="tool_use",
                            name="Skill",
                            id="a",
                            input={"skill": "demo"},
                        ),
                        dict(type="tool_result", tool_use_id="a"),
                    ]
                ),
            ),
        ]
        save(self.root / ".claude/skills/demo/SKILL.md", self.skill.read_text("utf8"))
        save(
            self.root / ".claude/projects/example/day.jsonl",
            json.dumps(events[0]) + "\n{",
        )
        report = health.Audit(self.root).run()
        self.assertEqual(report["rows"][0]["reads"], 1)
        self.assertEqual(report["history"]["errors"], 1)

    def test_corrupt_claude_messages_do_not_erase_successful_reads(self):
        events = [
            dict(
                sessionId="a",
                message=dict(
                    content=[
                        dict(
                            type="tool_use",
                            name="Skill",
                            id="a",
                            input={"skill": "demo"},
                        ),
                        dict(type="tool_result", tool_use_id="a"),
                    ]
                ),
            ),
            dict(message=None),
            dict(message=dict(content=[dict(type="tool_use", name="Read")])),
            dict(
                sessionId="a",
                message=dict(
                    content=[
                        dict(
                            type="tool_use",
                            name="Skill",
                            id="b",
                            input={"skill": "demo"},
                        ),
                        dict(type="tool_result", tool_use_id="b", is_error=True),
                        dict(type="tool_result", tool_use_id="b"),
                    ]
                ),
            ),
        ]
        save(self.root / ".claude/skills/demo/SKILL.md", self.skill.read_text("utf8"))
        save(
            self.root / ".claude/projects/example/day.jsonl",
            "\n".join(map(json.dumps, events)),
        )
        report = health.Audit(self.root).run()
        self.assertEqual(report["rows"][0]["reads"], 1)
        self.assertGreater(report["history"]["errors"], 0)

    def test_malformed_gemini_does_not_crash_or_discard_unrelated_records(self):
        call = dict(status="success", name="activate_skill", args=dict(name="demo"))
        data = dict(sessionId=[], messages=[dict(toolCalls=[call])])
        folder = self.root / ".gemini/tmp/example/chats"
        save(folder / "session-bad.json", json.dumps(data))
        save(
            folder / "session-valid.json",
            json.dumps(
                dict(
                    sessionId="valid",
                    messages=[None, dict(toolCalls=[None, call])],
                )
            ),
        )
        report = health.Audit(self.root).run()
        self.assertEqual(report["rows"][0]["reads"], 1)
        self.assertGreater(report["history"]["errors"], 0)

    def test_invalid_run_metadata_and_non_finite_time_do_not_break_status(self):
        root = self.root / "runs/web-20261399-260099-job"
        save(root / "config.json", '{"workers": true}')
        save(root / "frozen.json", '{"profile": ["x"], "chosen": 7}')
        save(
            root / "runs/off/example.json",
            '{"seconds": 1e999, "start": -1e999, "total": 12}',
        )
        save(root / "trace/off/next.jsonl", "{}")
        report = web_report.progress(root)
        self.assertFalse(report["complete"])
        self.assertIsNone(report["expected_answers"])
        self.assertIn("off/next", report["in_progress"])
        json.dumps(report, allow_nan=False)

    def test_safe_export_removes_other_users_with_spaces_and_prefixes(self):
        data = {
            "paths": [
                "C:/Users/Anne White/notes",
                r"C:\Users\Other Person\Work",
                "/Users/Mac User/Inbox",
                "/home/another/repos",
                "/home/a-b_c.d/projects/demo",
            ]
        }
        result = health.sanitize_audit(data, home="C:/Users/Ann")
        self.assertEqual(
            result["paths"],
            [
                "<USER_HOME>/notes",
                "<USER_HOME>\\Work",
                "<USER_HOME>/Inbox",
                "<USER_HOME>/repos",
                "<USER_HOME>/projects/demo",
            ],
        )

    def test_safe_export_prefers_exact_nested_home_before_generic_names(self):
        home = "C:/Users/Ann Smith/temporary/private"
        paths = [home + "/draft", home.replace("/", "\\") + "\\inbox", "/home/A B/etc"]
        self.assertEqual(
            health.sanitize_audit({"p": paths}, home)["p"],
            [
                "<USER_HOME>/draft",
                "<USER_HOME>\\inbox",
                "<USER_HOME>/etc",
            ],
        )

    def test_safe_export_omits_scan_and_snapshot_paths(self):
        audit = health.Audit(self.root, workspace=self.root / "client-work").run()
        audit["visibility"]["codex"]["cwd"] = "D:/sensitive-client/path"
        safe = health.sanitize_audit(audit, home=self.root)
        self.assertNotIn("sensitive-client", json.dumps(safe))
        self.assertNotIn("client-work", json.dumps(safe))
        self.assertIn("cwd", audit["visibility"]["codex"])

    def test_failed_scan_does_not_publish_or_block_retry(self):
        audit = health.Audit(self.root).run()
        dest = self.root / "new-audit"
        with (
            patch.object(health.Audit, "run", return_value=audit),
            redirect_stdout(io.StringIO()),
        ):
            with patch.object(
                health, "write_records", side_effect=OSError("disk full")
            ):
                with self.assertRaisesRegex(OSError, "disk full"):
                    health.scan_report(dest, briefs={"demo": "test"})
            self.assertFalse(dest.exists())
            health.scan_report(dest)
            saved = (dest / "audit.json").read_bytes()
            with self.assertRaises(FileExistsError):
                health.scan_report(dest)
            self.assertEqual((dest / "audit.json").read_bytes(), saved)

    def test_parallel_scan_keeps_order_and_counts_errors_per_file(self):
        base = self.skill.parents[1]
        for n in range(295):
            save(
                base / str(n) / "SKILL.md", f"---\nname: {n}\ndescription: n{n}\n---\n"
            )
        (base / "missing").mkdir()
        (base / "invalid" / "SKILL.md").mkdir(parents=True)
        expected = [d.name for d in base.iterdir() if (d / "SKILL.md").is_file()]
        audit = health.Audit(self.root)
        audit._add_folder(base, "个人", "共享")
        self.assertEqual(audit.errors, 1)
        self.assertEqual([item["name"] for item in audit.files.values()], expected)

    def test_bad_shapes_do_not_crash_or_count_completed_answers(self):
        save(self.root / "runs/on/demo.json", "{")
        save(self.root / "trace/on/demo.jsonl", "")
        save(self.root / "report/results.json", '{"rows": [null], "summary": []}')
        result = web_report.progress(self.root)
        self.assertEqual(result["completed_answers"], 0)
        self.assertIn("on/demo", result["in_progress"])
        self.assertFalse(result["complete"])

    def test_safe_export_covers_descriptions_and_does_not_reimport_private_notes(self):
        private = "C:/Users/Private Name"
        audit = health.Audit(self.root).run()
        row = audit["rows"][0]
        row.update(description=f"See {private}/draft", intro=f"{private}/intro")
        audit["other"] = [dict(nested="See /home/private-user/inbox")]
        save(self.root / "audit.json", json.dumps(audit))
        save(self.root / "briefs.json", json.dumps({row["hash"]: private + "/notes"}))
        sidecar = save(self.root / "briefs-needed.json", "untouched")
        out = health.export_sanitized(self.root, home=private)
        for path in out.values():
            text = path.read_text("utf8")
            self.assertFalse("Private Name" in text or "private-user" in text)
        self.assertEqual(sidecar.read_text("utf8"), "untouched")
        self.assertIn("Private Name", (self.root / "audit.json").read_text("utf8"))

    def test_invalid_manifest_paths_rejected_even_in_sparse_mode(self):
        for name in ("../outside", "source/../../outside", "research/../escape"):
            save(self.root / "manifest.json", json.dumps({name: "0" * 64}))
            with (
                patch.object(doctor, "BASE", self.root),
                self.assertRaises(RuntimeError),
            ):
                doctor.verify()

    def test_stream_verification_detects_changes_even_with_same_size(self):
        path = save(self.root / "data", "test" * 2**18)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        save(self.root / "manifest.json", json.dumps({"data": digest}))
        with patch.object(doctor, "BASE", self.root):
            doctor.verify()
            with path.open("r+b") as f:
                f.seek(-1, 2)
                f.write(b"1")
            with self.assertRaisesRegex(RuntimeError, "Changed release file"):
                doctor.verify()

    def test_malformed_cached_grade_is_preserved_before_a_fresh_check(self):
        task = "synthetic"
        original = save(self.root / "verify/on/checks" / task / "score.json", "{")
        save(self.root / "on" / task / "answer.txt", "original")
        with patch.object(run30.grade30.o, "verify") as verify:
            run30.grade30.grade(self.root, "on", task)
        verify.assert_called_once()
        self.assertFalse(original.exists())
        [copy] = original.parent.parent.glob(task + ".partial-*/score.json")
        self.assertEqual(copy.read_text("utf8"), "{")

    def test_cached_grade_requires_a_matching_verifier_and_xml(self):
        task = "synthetic"
        source = save(
            self.root / "source" / task / "verifier/test_outputs.py", "# fixture"
        )
        folder = self.root / "verify/on/checks" / task
        save(folder / "tests.xml", '<testsuite><testcase name="item"/></testsuite>')
        save(
            folder / "score.json",
            json.dumps(
                dict(
                    tests=1,
                    passed=1,
                    score=1,
                    end=1,
                    verifier=run30.sha(source),
                )
            ),
        )
        with patch.object(run30.grade30.o, "verify") as verify:
            run30.grade30.grade(self.root, "on", task)
            verify.assert_not_called()
            save(source, "# changed")
            with self.assertRaisesRegex(ValueError, "verifier"):
                run30.grade30.grade(self.root, "on", task)
            verify.assert_not_called()

    def test_failed_private_review_removes_only_its_own_directory(self):
        import review

        prior = save(self.root / "report/review-existing/q1.html", "older")
        with self.assertRaises(ValueError):
            review.build(self.root, [{"task": "../invalid"}], {})
        self.assertEqual(list(prior.parent.parent.iterdir()), [prior.parent])
        self.assertEqual(prior.read_text("utf8"), "older")

    def test_context_only_uses_unique_trial_in_configured_home(self):
        thread = "a" * 36
        home = self.root / "alternate"
        path = home / "sessions/1/2/3" / (thread + ".jsonl")
        payload = dict(type="turn_context", payload=dict(model="demo", effort="low"))
        with (
            patch.dict("os.environ", {"CODEX_HOME": str(home)}),
            patch.object(run30.a, "MODEL", "default"),
            patch.object(run30.a, "EFFORT", "default"),
        ):
            with self.assertRaises(ValueError):
                run30.codex_context(dict(thread="*"))
            save(path, json.dumps(payload))
            self.assertEqual(run30.codex_context(dict(thread=thread))["effort"], "low")
            save(path.with_name("duplicate-" + path.name), json.dumps(payload))
            with self.assertRaisesRegex(ValueError, "ambiguous"):
                run30.codex_context(dict(thread=thread))

    def test_streamed_trace_keeps_accounting_without_command_outputs(self):
        log = save(
            self.root / "trace.jsonl",
            "\n".join(
                map(
                    json.dumps,
                    [
                        dict(type="thread.started", thread_id="thread"),
                        dict(
                            type="item.completed",
                            item=dict(
                                type="command_execution",
                                command="cat /example/SKILL.md",
                                exit_code=0,
                                aggregated_output="message" * 25000,
                            ),
                        ),
                        dict(
                            type="turn.completed",
                            usage=dict(input_tokens=55, output_tokens=71),
                        ),
                    ],
                )
            ),
        )
        events = run30.a.trial_events(log)
        self.assertEqual(events[0]["thread_id"], "thread")
        self.assertNotIn("aggregated_output", events[1]["item"])
        self.assertEqual(events[-1]["usage"]["input_tokens"], 55)
        self.assertGreater(log.stat().st_size, 150000)

    def test_streamed_inspection_rejects_corrupt_lines_even_when_not_messages(self):
        import skill_evidence

        log = save(self.root / "messages.jsonl", '{"type":"session_meta"}\n{"broken":')
        with self.assertRaises(ValueError):
            skill_evidence._context(log)

    def test_csv_and_report_evidence_keep_numeric_values_and_reject_bad_shapes(self):
        from report_values import csv_value, skill_records, verified_cases

        for value in ("=test", " +test", "-test", "\t@a"):
            self.assertEqual(csv_value(value), "'" + value)
        self.assertEqual(csv_value(-1.5), -1.5)
        self.assertEqual(
            skill_records(dict(reads="a,b", injected="['a', 'c']")), ["a", "b", "c"]
        )
        for value in ("'name'", "[1]", "[", {"fake": "x"}):
            with self.assertRaises(ValueError):
                skill_records(dict(reads="", injected=value))
        with self.assertRaisesRegex(ValueError, "timestamp"):
            verified_cases(
                self.root, dict(tests=1, passed=1, end=float("inf"), verifier="v")
            )

    def test_incomplete_grade_is_not_silently_accepted(self):
        (self.root / "verify/on/locks/item").mkdir(parents=True)
        with self.assertRaisesRegex(RuntimeError, "grading|Grade|lock"):
            run30.grade30.grade(self.root, "on", "item")

    def test_symlinked_skills_are_deduplicated_but_release_escape_rejected(self):
        folder = self.root / ".codex/skills"
        folder.mkdir(parents=True)
        link = folder / "demo"
        release = self.root / "release"
        release.mkdir()
        try:
            link.symlink_to(self.skill.parent, target_is_directory=True)
            (release / "source").symlink_to(self.skill.parent, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(str(exc))
        data = health.Audit(self.root).run()
        self.assertEqual(len(data["rows"]), 1)
        self.assertEqual(set(data["rows"][0]["clients"]), {"共享", "Codex"})
        save(
            release / "manifest.json",
            json.dumps(
                {
                    "source/SKILL.md": hashlib.sha256(
                        self.skill.read_bytes()
                    ).hexdigest(),
                }
            ),
        )
        with self.assertRaisesRegex(RuntimeError, "Changed release file"):
            doctor.verify(base=release)

    def test_oversized_file_and_skill_directory_do_not_hide_other_entries(self):
        first = self.skill.parent.parent / "not-a-file/SKILL.md"
        first.mkdir(parents=True)
        with (self.skill.parent / "oversized").open("wb") as stream:
            stream.truncate(local_profile.MAX_BYTES + 1)
        with self.assertRaisesRegex(ValueError, "Oversized"):
            local_profile.profile(self.skill.parent / "oversized")
        report = health.Audit(self.root).run()
        self.assertEqual([r["name"] for r in report["rows"]], ["demo"])
        self.assertEqual(report["history"]["errors"], 1)

    def test_stop_requests_are_idempotent_under_contention(self):
        root = self.root / "runs" / "example"
        root.mkdir(parents=True)
        flag = root.parent / ".stop-example"
        original = Path.open

        def concurrent_open(path, *args, **kwargs):
            if path == flag and not flag.exists():
                with original(flag, "x"):
                    pass
            return original(path, *args, **kwargs)

        with (
            patch.object(doctor, "BASE", self.root),
            patch.object(doctor, "verify"),
            patch.object(Path, "open", concurrent_open),
            redirect_stdout(io.StringIO()),
        ):
            doctor.main(["stop", "--id", "example"])
        self.assertTrue(flag.exists())

    def test_failed_writer_does_not_publish_partial_file_or_leak_temp(self):
        import local_io

        path = save(self.root / "target/report.json", "previous")
        with self.assertRaises(TypeError):
            local_io.write_json(path, dict(unserializable=object()))
        self.assertEqual(path.read_text("utf8"), "previous")
        self.assertEqual(list(path.parent.iterdir()), [path])

    def test_resource_lock_released_on_exception_and_not_stolen(self):
        from local_io import exclusive

        path = self.root / "run.lock"
        with self.assertRaisesRegex(RuntimeError, "simulated"):
            with exclusive(path):
                with self.assertRaisesRegex(RuntimeError, "lock"):
                    with exclusive(path):
                        self.fail("concurrent writer entered")
                raise RuntimeError("simulated")
        with exclusive(path):
            self.assertTrue(path.is_file())

    def test_dashboard_protects_script_boundary_and_excludes_commands(self):
        import dashboard

        audit = health.Audit(self.root).run()
        row = audit["rows"][0]
        row["description"] = "</script><img src=external>"
        row["disable_guide"] = {
            "disable_path": "/disabled",
            "command": "private_command",
        }
        dashboard.build(self.root, audit)
        text = (self.root / "index.html").read_text("utf8")
        self.assertNotIn("private_command", text)
        self.assertNotIn("<img src=external>", text)
        data = json.loads(
            text.partition('id="audit-data">')[2].partition("</script>")[0]
        )
        self.assertEqual(data["rows"][0]["intro"], row["description"])
        self.assertEqual(data["rows"][0]["disable_path"], "/disabled")

    @unittest.skipUnless(
        (doctor.BASE / "research/integrated.csv").is_file(), "full checkout only"
    )
    def test_generated_libraries_are_current_and_compaction_is_lossless(self):
        from method import domain_page as library

        for name, topics in (
            ("domains", library.integrated_topics()),
            ("index", library.initial_topics()),
        ):
            html = (library.d / (name + ".html")).read_text("utf8")
            self.assertEqual(html, library.page(topics, initial=name == "index"))
            payload = json.loads(
                html.partition('id="topics-data">')[2].partition("</script>")[0]
            )
            compact = payload["topics"]
            for topic in compact:
                defaults = topic.pop("defaults", {})
                for row in topic["items"]:
                    for key, value in row.items():
                        if type(value) is int:
                            row[key] = payload["strings"][value]
                    for key, value in defaults.items():
                        row.setdefault(key, value)
            self.assertEqual(topics, compact)
            self.assertEqual(len(topics), 68)
            self.assertEqual(
                sum(len(topic["items"]) for topic in topics),
                2740 if name == "domains" else 2043,
            )


class OverlapTests(unittest.TestCase):
    def test_bitmap_and_prefix_indexes_return_the_same_evidence(self):
        from overlap import find_overlap_groups

        rng = random.Random(72904)
        rows = [
            dict(
                name=f"member{i}",
                hash=str(i % 17),
                group="个人",
                plugin="",
                reads=i % 2,
                recent=0,
                est_tokens=10,
                description=" ".join(
                    rng.sample([f"item{j}" for j in range(38)], rng.randrange(5, 16))
                ),
            )
            for i in range(350)
        ]
        # One extra row with a long vocabulary forces the sparse strategy.
        # It cannot match any of the other rows at these thresholds.
        long = dict(
            rows[0], name="long", description=" ".join(f"item{j}" for j in range(130))
        )
        for threshold in (0.25, 0.35, 0.45, 0.55, 0.7):
            self.assertEqual(
                find_overlap_groups(rows, threshold),
                find_overlap_groups(rows + [long], threshold),
            )

    def test_connected_equivalent_neighborhoods_keep_evidence_and_hash_exclusion(self):
        # Within a family only the ID token changes. Cross-family edges must
        # survive even when both representatives happen to have the same hash.
        def family(start, words, hashes):
            return [
                dict(
                    name=f"member{start + i}",
                    description=words,
                    hash=h,
                    group="个人",
                    plugin="",
                    reads=0,
                    recent=0,
                    est_tokens=1,
                )
                for i, h in enumerate(hashes)
            ]

        first = family(0, "aaa bbb ccc ddd eee", ["x", "x", "y"])
        second = family(3, "aaa bbb ccc ddd fff", ["x", "x", "z"])
        duplicate = family(6, "lll mmm nnn ooo ppp", ["x", "x", "x"])
        result = health.find_overlap_groups(first + second + duplicate, 0.5)
        self.assertEqual(len(result), 1)
        self.assertEqual(len(result[0]["members"]), 6)
        self.assertEqual(result[0]["max_similarity"], 0.71)
        self.assertEqual(result[0]["shared_terms"], ["aaa", "bbb", "ccc", "ddd", "eee"])
        self.assertEqual(health.find_overlap_groups(duplicate), [])
        result = health.find_overlap_groups(first + second, 0.51)
        self.assertEqual([len(g["members"]) for g in result], [3, 3])
        self.assertEqual(health.find_overlap_groups(first + second, 0.72), [])

    def test_matches_exhaustive_components_including_bridges_and_duplicates(self):
        from overlap import tokens

        rng = random.Random(718)
        for threshold in (0, 0.3, 0.45, 0.5, 2 / 3, 1):
            rows = [
                dict(
                    name=f"n{i}",
                    hash=str(i % 37),
                    group="个人",
                    plugin="",
                    reads=i % 3,
                    recent=i % 2,
                    est_tokens=10,
                    description=" ".join(
                        rng.sample(
                            [f"token{j}" for j in range(20)], rng.randrange(1, 10)
                        )
                    ),
                )
                for i in range(90)
            ]
            words = list(map(tokens, rows))
            edges = []
            parts = [{i} for i in range(len(rows))]
            for i, left in enumerate(words):
                for j, right in enumerate(words[:i]):
                    if (
                        min(len(left), len(right)) < 3
                        or rows[i]["hash"] == rows[j]["hash"]
                    ):
                        continue
                    shared = left & right
                    score = len(shared) / len(left | right)
                    if len(shared) >= 2 and score >= threshold:
                        edges.append((i, j, score, shared))
                        group = parts[i] | parts[j]
                        for k in group:
                            parts[k] = group
            clusters = [p for i, p in enumerate(parts) if len(p) > 1 and min(p) == i]
            expected = []
            for group in clusters:
                links = [(s, w) for i, j, s, w in edges if i in group and j in group]
                expected.append(
                    (
                        [rows[k]["name"] for k in sorted(group)],
                        round(max(s for s, _ in links), 2),
                        sorted(set().union(*(w for _, w in links)))[:5],
                    )
                )
            expected.sort(key=lambda g: (-len(g[0]), -g[1]))
            actual = health.find_overlap_groups(rows, threshold)
            self.assertEqual(
                [
                    (
                        [m["name"] for m in g["members"]],
                        g["max_similarity"],
                        g["shared_terms"],
                    )
                    for g in actual
                ],
                expected[:15],
            )


if __name__ == "__main__":
    unittest.main()
