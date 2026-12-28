"""Compressed rollouts may move across roots. All transcripts here are synthetic."""

import datetime as dt
import json
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import run30  # noqa: F401

# isort: split
import health
import scan_cache


class RolloutTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.live = self.home / ".codex/sessions"
        self.archive = self.home / ".codex/archived_sessions"
        self.skill = self.home / ".codex/skills/demo/SKILL.md"
        self.skill.parent.mkdir(parents=True)
        self.skill.write_text(
            "---\nname: demo\ndescription: Test skill\n---\n", encoding="utf8"
        )
        self.today = dt.date.today().isoformat()

    def test_continuation_merges_hints_and_prefers_a_success_receipt(self):
        import rollout_io

        def record(page, signal, paths):
            events = [
                [
                    "Codex",
                    "s",
                    self.today,
                    str(self.skill),
                    signal,
                    str(self.home),
                    paths,
                ]
            ]
            return dict(
                ok=True, thread="a", page=[page], sid="s", day=self.today,
                events=events, event_ids=[0], cwd=str(self.home),
            )

        records = [
            record(1, "读取线索", ["a"]),
            record(2, "读取线索", ["b"]),
            record(3, "读取成功", ["c"]),
            record(4, "读取线索", ["d"]),
        ]
        for count, signal, hints in (
            (2, "读取线索", ["a", "b"]),
            (3, "读取成功", ["c"]),
            (4, "读取成功", ["c"]),
        ):
            audit = health.Audit(self.home, use_cache=False)
            pages = [(self.live / "page.jsonl", r) for r in records[:count]]
            with self.subTest(count=count), patch.object(
                rollout_io, "iter_records", return_value=pages
            ):
                audit.codex()
                self.assertEqual(len(audit.events), 1)
                self.assertEqual(audit.events[0][4], signal)
                self.assertEqual(audit.events[0][6], hints)
                self.assertEqual(audit.stats["Codex"]["duplicate_calls"], count - 1)

    def test_workspace_catalog_wins_over_warning_and_unrelated_session(self):
        import rollout_io

        def record(thread, cwd, timestamp, paths):
            return dict(
                ok=True, thread=thread, sid=thread, day=self.today, cwd=str(cwd),
                paths=paths, visibility={"timestamp": timestamp}, has_signal=True,
            )

        records = [
            record("a", self.home, 1, [str(self.skill)]),
            record("b", self.home, 2, []),
            record("c", self.home / "other", 3, ["other/SKILL.md"]),
        ]
        for batch in (records, records[::-1]):
            audit = health.Audit(self.home, workspace=self.home, use_cache=False)
            pages = [(self.live / "page.jsonl", row) for row in batch]
            with patch.object(rollout_io, "iter_records", return_value=pages):
                audit.codex()
            self.assertEqual(audit.desktop, (1, [self.skill]))
            self.assertEqual(audit.codex_vis["timestamp"], 1)

    def rollout(self, thread="thread", call="one", cwd=None):
        def line(kind, **values):
            return (
                json.dumps(
                    dict(type=kind, timestamp=self.today, payload=values)
                ).encode()
                + b"\n"
            )

        return (
            line(
                "session_meta",
                id=thread,
                session_id="session",
                cwd=str(cwd or self.home),
            )
            + line(
                "response_item",
                type="function_call",
                call_id=call,
                name="exec_command",
                arguments=json.dumps({"cmd": f"cat '{self.skill.as_posix()}'"}),
            )
            + line(
                "response_item",
                type="function_call_output",
                call_id=call,
                output="Exit code: 0\nOutput:\nPrivate synthetic contents",
            )
        )

    def scan(self):
        a = health.Audit(self.home)
        a._cache = scan_cache.ScanCache(path=self.home / "test-cache.json")
        return a.run()

    def save(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def decoder(self):
        # Exercise the real codec where installed. The fallback simulates only the
        # stream interface in the stdlib-only 3.11–3.13 CI stage.
        import rollout_io

        if rollout_io.zstd is not None:
            return nullcontext(rollout_io.zstd)
        import gzip

        return patch.object(rollout_io, "zstd", gzip)

    def test_compressed_cold_and_warm_do_not_cache_bodies(self):
        with self.decoder() as z:
            self.save(self.live / "one.jsonl.zst", z.compress(self.rollout()))
            self.save(
                self.archive / "two.jsonl.zstd", z.compress(self.rollout("t2", "two"))
            )
            cold = self.scan()
            self.assertEqual(cold["summary"]["recent"], 1)
            self.assertEqual(cold["rows"][0]["reads"], 2)
            self.assertEqual(cold["rows"][0]["sessions"], 1)
            self.assertEqual(cold["clients"]["Codex"]["compressed_scanned"], 2)
            self.assertNotIn(
                "Private synthetic contents",
                (self.home / "test-cache.json").read_text("utf8"),
            )
            with patch.object(
                z, "open", side_effect=AssertionError("reopened compressed file")
            ):
                self.assertEqual(self.scan()["summary"], cold["summary"])

    def test_plain_live_copy_wins_and_same_call_in_another_thread_is_not_recounted(
        self,
    ):
        with self.decoder() as z:
            self.save(self.live / "z.jsonl", self.rollout())
            self.save(self.live / "a.jsonl.zst", z.compress(self.rollout(call="stale")))
            self.save(self.archive / "b.jsonl.zst", z.compress(self.rollout("other")))
            self.save(self.archive / "c.jsonl", self.rollout(call="old"))
            result = self.scan()
            self.assertEqual(result["rows"][0]["reads"], 1)
            stats = result["clients"]["Codex"]
            self.assertEqual(stats["duplicates"], 2)
            self.assertEqual(stats["duplicate_calls"], 1)

    def test_archive_precedence_survives_device_or_alias_path_rewriting(self):
        import rollout_io

        # Enumeration may return an extended Windows path or a resolved alias
        # whose spelling is no longer relative to the discovery root.
        live = self.home / "z-live/a.jsonl"
        archived = self.home / "a-archive/a.jsonl"
        with patch.object(rollout_io, "log_files", side_effect=[[live], [archived]]):
            self.assertEqual(rollout_io.sources(self.home, {}), [live, archived])

    def test_corruption_and_excluded_files_do_not_supply_evidence(self):
        with self.decoder() as z:
            self.save(
                self.live / "test.jsonl.zst",
                z.compress(self.rollout(cwd=self.home / "ShuMaster/runs/one")),
            )
            self.save(self.live / "bad.jsonl.zst", b"not a frame")
            self.save(self.live / "short.jsonl.zst", z.compress(self.rollout())[:-3])
            self.save(self.live / "empty.jsonl.zst", z.compress(b""))
            self.save(
                self.live / "unknown.jsonl.zst", z.compress(b'{"type":"other"}\n')
            )
            self.save(self.live / "old.jsonl.gz", b"unrelated")
            self.save(self.live / "good.jsonl", self.rollout("plain"))
            result = self.scan()
            stats = result["clients"]["Codex"]
            self.assertEqual(stats["excluded"], 1)
            self.assertEqual(stats["unsupported"], 5)
            self.assertEqual(stats["compressed_unreadable"], 4)
            self.assertEqual(stats["scanned"], 1)
            self.assertEqual(result["history"]["coverage"]["Codex"]["state"], "partial")
            self.assertEqual(result["rows"][0]["reads"], 1)

    @patch("rollout_runtime.find_python", return_value=None)
    def test_decoder_availability_controls_uncached_and_cached_files(self, _probe):
        import rollout_io

        with self.decoder() as z:
            self.save(self.live / "x.jsonl.zst", z.compress(self.rollout()))
            with patch.object(rollout_io, "zstd", None):
                missing = self.scan()
            present = self.scan()
            with patch.object(rollout_io, "zstd", None):
                missing_again = self.scan()
        for report in (missing, missing_again):
            self.assertEqual(report["clients"]["Codex"]["compressed_unavailable"], 1)
            self.assertEqual(report["summary"]["usage_unknown"], 1)
            self.assertEqual(report["summary"]["used"], 0)
            self.assertEqual(report["history"]["unsupported"], 1)
        self.assertEqual(present["summary"]["used"], 1)
        self.assertFalse(health.diff_audits(missing, present)["comparable"])

    def test_only_recognized_codex_suffix_is_decoded(self):
        with self.decoder() as z:
            self.save(self.live / "old.jsonl.bak.zst", z.compress(self.rollout()))
            self.save(
                self.home / ".claude/projects/chat.jsonl.zst",
                z.compress(self.rollout()),
            )
            result = self.scan()
        self.assertEqual(result["summary"]["used"], 0)
        self.assertEqual(result["history"]["unsupported"], 2)

    def test_mixed_case_rollouts_are_distinct_from_sidecar_files(self):
        with self.decoder() as z:
            self.save(self.live / "a.JSONL", self.rollout("a", "a"))
            self.save(self.live / "b.JsOnL.ZST", z.compress(self.rollout("b", "b")))
            self.save(self.live / "side.jsonl.metadata.json", self.rollout("c", "c"))
            stats = self.scan()["clients"]["Codex"]
        self.assertEqual(stats["scanned"], 2)
        self.assertEqual(stats["compressed_scanned"], 1)

    def test_log_removed_between_discovery_and_stat_counts_one_error(self):
        with patch("rollout_io.sources", return_value=[self.live / "gone.jsonl"]):
            self.assertEqual(self.scan()["clients"]["Codex"]["errors"], 1)

    def test_continuation_pages_share_thread_and_session_but_not_all_calls(self):
        def page(offset, call):
            header, events = self.rollout(call=call).split(b"\n", 1)
            data = json.loads(header)
            data["payload"]["history_mode"] = "paginated"
            if offset:
                data["payload"]["history_base"] = dict(
                    thread_id="previous-page",
                    end_ordinal_exclusive=offset,
                    end_byte_offset=100 * offset,
                )
            return json.dumps(data).encode() + b"\n" + events

        with self.decoder() as z:
            self.save(self.live / "base.jsonl", page(0, "one"))
            self.save(self.live / "second.jsonl.zst", z.compress(page(4, "two")))
            self.save(self.live / "third.jsonl.zst", z.compress(page(7, "two")))
            self.save(self.archive / "second.jsonl", page(4, "old-copy"))
            for _ in range(2):
                result = self.scan()
                stats = result["clients"]["Codex"]
                self.assertEqual(result["rows"][0]["reads"], 2)
                self.assertEqual(result["rows"][0]["sessions"], 1)
                self.assertEqual(stats["scanned"], 3)
                self.assertEqual(stats["duplicates"], 1)
                self.assertEqual(stats["duplicate_calls"], 1)
                self.assertEqual(result["history"]["codex_sessions"], 1)
