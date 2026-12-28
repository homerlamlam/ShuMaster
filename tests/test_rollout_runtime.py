"""Only an isolated, verified, already installed decoder may parse archives."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import run30  # noqa: F401

# isort: split
import rollout_io
import rollout_runtime as runtime
from tests import test_rollout_compression as fixtures


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.RolloutTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.archive = self.fixture.archive / "中文 space.jsonl.zst"

    def scan(self):
        return self.fixture.scan()

    def test_environment_reports_codec_capability_without_a_log_scan(self):
        import web_report

        for helper, expected in (
            (("private-install", "3.14.7"), "helper"),
            (None, "unavailable"),
        ):
            with (
                patch.object(rollout_io, "zstd", None),
                patch.object(runtime, "find_python", return_value=helper),
                patch.object(web_report, "detect", return_value=[]),
            ):
                status = web_report.environment(self.fixture.home)["codex_compression"]
                self.assertEqual(status["mode"], expected)
                self.assertNotIn("private-install", str(status))

    def test_py313_with_separate_py314_installation(self):
        # The 3.13 CI jobs provision an independent 3.14, without adding it
        # to the active interpreter's PATH or installing a codec in 3.13.
        exe = os.environ.get("SHUMASTER_TEST_PYTHON314")
        if not exe:
            return
        self.assertEqual(sys.version_info[:2], (3, 13))
        self.assertIsNone(rollout_io.zstd)
        encoded = subprocess.check_output(
            [exe, "-I", "-S", "-B", "-c",
             "import sys; from compression import zstd; "
             "sys.stdout.buffer.write(zstd.compress(sys.stdin.buffer.read()))"],
            input=self.fixture.rollout(),
        )
        self.fixture.save(self.archive, encoded)
        with patch.object(runtime, "installations", return_value=[Path(exe)]):
            report = self.scan()
        self.assertEqual(report["summary"]["recent_reads"], 1)
        stats = report["history"]["codex_compression"]
        self.assertTrue(stats["compressed_python"].startswith("3.14."))
        print("PY313_TO_PY314_OK", stats["compressed_python"])

    def test_no_subprocess_when_plain_or_current_codec_works(self):
        f = self.fixture
        with patch.object(runtime, "find_python", side_effect=AssertionError):
            f.save(f.live / "plain.jsonl", f.rollout())
            with patch.object(rollout_io, "zstd", None):
                self.assertEqual(self.scan()["summary"]["recent_reads"], 1)
            with f.decoder() as codec:
                f.save(self.archive, codec.compress(f.rollout("side", "side")))
                self.assertEqual(self.scan()["summary"]["recent_reads"], 2)

    def test_automatic_fallback_handles_only_archives_and_reuses_cache(self):
        f = self.fixture
        f.save(f.live / "plain.jsonl", f.rollout())
        f.save(self.archive, b"placeholder")
        with f.decoder() as codec:
            import health_codex
            f.save(self.archive, codec.compress(f.rollout("side", "other")))
            rec = health_codex._parse_codex_file(self.archive, f.home)
        with (
            patch.object(rollout_io, "zstd", None),
            patch.object(runtime, "find_python", return_value=("exe", "3.14.7")),
            patch.object(runtime, "parse", return_value=[rec]) as worker,
        ):
            cold = self.scan()
            warm = self.scan()
        worker.assert_called_once_with("exe", [self.archive], f.home)
        self.assertEqual(cold["summary"], warm["summary"])
        self.assertEqual(cold["summary"]["recent_reads"], 2)
        self.assertTrue(cold["scope"]["compressed_history"])
        stats = cold["history"]["codex_compression"]
        self.assertEqual(stats["compressed_python"], "3.14.7")
        self.assertEqual(stats["compressed_scanned"], 1)

    def test_helper_failure_keeps_plain_history_and_flags_coverage(self):
        f = self.fixture
        f.save(f.live / "plain.jsonl", f.rollout())
        f.save(self.archive, b"placeholder")
        with (
            patch.object(rollout_io, "zstd", None),
            patch.object(runtime, "find_python", return_value=("exe", "3.14.7")),
            patch.object(runtime, "parse", return_value=None),
        ):
            report = self.scan()
        self.assertFalse(report["scope"]["compressed_history"])
        self.assertEqual(report["history"]["unsupported"], 1)
        self.assertEqual(report["summary"]["recent_reads"], 1)
        self.assertEqual(report["clients"]["Codex"]["compressed_unavailable"], 1)

    def test_reject_timeout_missing_executable_or_malformed_worker_reply(self):
        for failure in (OSError(), subprocess.TimeoutExpired("exe", 1),
                        subprocess.CompletedProcess([], 0, b"invalid"),
                        subprocess.CompletedProcess([], 0, b"[]"),
                        subprocess.CompletedProcess([], 0, b'[{"ok":true}]')):
            with self.subTest(failure=failure), patch.object(
                subprocess, "run", side_effect=[failure]
            ):
                self.assertIsNone(runtime.parse("exe", [self.archive], Path.home()))

    def test_malformed_decoded_record_does_not_abort_plain_history(self):
        f = self.fixture
        f.save(f.live / "plain.jsonl", f.rollout())
        for changes in (dict(thread=[]), dict(events=[[]]), dict(page=[{}]),
                        dict(day=None), dict(calls=[["bad", {}]]),
                        dict(has_signal=True, visibility=None)):
            f.save(self.archive, json.dumps(changes).encode())
            reply = dict(ok=True, thread="t", sid="s", cwd="", day="", events=[])
            reply.update(changes)
            with (
                self.subTest(changes=changes),
                patch.object(rollout_io, "zstd", None),
                patch.object(
                    runtime, "find_python", return_value=("fixture", "3.14.7")
                ),
                patch.object(
                    runtime, "_invoke", return_value=json.dumps([reply]).encode()
                ),
            ):
                report = self.scan()
                self.assertEqual(report["summary"]["recent_reads"], 1)
                self.assertEqual(
                    report["clients"]["Codex"]["compressed_unavailable"], 1
                )
                self.assertFalse(report["scope"]["compressed_history"])

    def test_one_bad_helper_record_preserves_valid_records_in_the_same_batch(self):
        f = self.fixture
        for name in ("a", "b"):
            f.save(f.archive / (name + ".jsonl.zst"), b"placeholder")
        reply = [{"ok": True, "excluded": True}, {"ok": True}]
        with (
            patch.object(rollout_io, "zstd", None),
            patch.object(runtime, "find_python", return_value=("fixture", "3.14.7")),
            patch.object(runtime, "_invoke", return_value=json.dumps(reply).encode()),
        ):
            stats = self.scan()["clients"]["Codex"]
        self.assertEqual((stats["excluded"], stats["compressed_unavailable"]), (1, 1))

    def test_multiple_batches_keep_good_results_when_one_worker_fails(self):
        f = self.fixture
        for i in range(513):
            self.fixture.save(f.archive / f"{i:04}.jsonl.zst", b"test")
        with (
            patch.object(rollout_io, "zstd", None),
            patch.object(runtime, "find_python", return_value=("exe", "3.14.7")),
            patch.object(runtime, "parse", side_effect=[
                [{"ok": True, "excluded": True}] * 512, None,
            ]),
        ):
            stats = self.scan()["clients"]["Codex"]
        self.assertEqual(stats["compressed_unavailable"], 1)
        self.assertEqual(stats["unsupported"], 1)
        self.assertEqual(stats["excluded"], 512)

    def test_capability_probe_skips_broken_candidates(self):
        with (
            patch.object(runtime, "candidates", return_value=["a", "b", "c", "d"]),
            patch.object(subprocess, "run", side_effect=[
                OSError(), subprocess.TimeoutExpired("b", 1),
                subprocess.CompletedProcess([], 0, b"random"),
                subprocess.CompletedProcess([], 0, b"3.14.7\n"),
            ]) as run,
        ):
            self.assertEqual(runtime.find_python(), ("d", "3.14.7"))
        for args, kwargs in run.call_args_list:
            self.assertIn("-I", args[0])
            self.assertIn("-S", args[0])
            self.assertFalse(kwargs.get("shell"))
            self.assertLessEqual(kwargs["timeout"], 5)

    def test_windows_macos_and_linux_installer_layouts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for platform, folder in (
                ("win32", "AppData/Roaming/uv/python/"
                 "cpython-3.14-windows-x86_64-none/python.exe"),
                ("win32", "AppData/Local/Programs/Python/Python314/python.exe"),
                ("win32", "AppData/Local/Python/pythoncore-3.14-64/python.exe"),
                ("darwin", ".local/share/uv/python/"
                 "cpython-3.15-macos-aarch64-none/bin/python3.15"),
                ("linux", ".pyenv/versions/3.14.3/bin/python3.14"),
            ):
                p = root / folder
                p.parent.mkdir(parents=True, exist_ok=True)
                p.touch()
                self.assertIn(p, list(runtime.installations(root, platform, {})))
            rogue = root / "repo/python3.14"
            rogue.parent.mkdir()
            rogue.touch()
            env = dict(PATH=str(rogue.parent), UV_PYTHON_INSTALL_DIR="relative")
            self.assertNotIn(rogue, list(runtime.installations(root, "linux", env)))

    def test_real_isolated_child_roundtrip_if_available(self):
        # CI 3.14 exercises the stdlib implementation on every OS.
        with patch.object(runtime, "candidates", return_value=[sys.executable]):
            candidate = runtime.find_python()
        if sys.version_info >= (3, 14) and rollout_io.zstd is not None:
            self.assertIsNotNone(candidate)
        if not candidate or not rollout_io.zstd:
            return
        f = self.fixture
        f.save(self.archive, rollout_io.zstd.compress(f.rollout()))
        with (
            patch.object(runtime, "find_python", return_value=candidate),
            patch.object(rollout_io, "zstd", None),
        ):
            report = self.scan()
        self.assertEqual(report["summary"]["recent_reads"], 1)
        self.assertNotIn("Private synthetic contents", json.dumps(report))
