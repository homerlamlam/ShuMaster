"""Synthetic Antigravity SQLite and JSONL cross-checks. Never use real logs."""

import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import run30  # noqa: F401  Register the local scripts directory.

# isort: split
import health
from health_agy import _parse_agy_db_file
from scan_cache import ScanCache


def varint(n):
    buf = bytearray()
    while n >= 128:
        buf.append(128 | (n & 127))
        n >>= 7
    buf.append(n)
    return bytes(buf)


def wire(key, value):
    if isinstance(value, int):
        return varint(key << 3) + varint(value)
    if isinstance(value, str):
        value = value.encode()
    return varint((key << 3) | 2) + varint(len(value)) + value


def step(path, when, tool="read_file", extra=b""):
    metadata = wire(1, wire(1, when)) + wire(4, wire(2, tool))
    arg = wire(1, "Path") + wire(2, json.dumps(str(path), ensure_ascii=False))
    return wire(5, metadata) + wire(140, wire(1, arg)) + extra


def request(path, idx=1):
    return dict(
        step_index=idx,
        type="PLANNER_RESPONSE",
        tool_calls=[dict(name="read_file", args={"Path": json.dumps(str(path))})],
    )


def receipt(idx=2, **kwargs):
    return dict(
        dict(
            step_index=idx,
            type="GENERIC",
            status="DONE",
            content="synthetic result not for cache",
            truncated_fields=["content"],
        ),
        **kwargs,
    )


class AntigravityHistoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.now = dt.datetime.now().astimezone().replace(microsecond=0)
        self.when = int(self.now.timestamp())
        self.day = self.now.date().isoformat()
        self.f = self.skill("example")
        self.cli = self.home / ".gemini/antigravity-cli"
        self.app = self.home / ".gemini/antigravity"

    def skill(self, name, root=None):
        path = (root or self.home / ".agents/skills") / name / "SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\nname: {name}\ndescription: {name} sample\n---", "utf8")
        return path

    def database(self, steps=(), *, data=None, root=None, sid="session", when=None):
        db = (root or self.app) / "conversations" / (sid + ".db")
        db.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(db)) as con:
            con.execute("create table steps(idx, step_type, status, step_payload)")
            con.execute("create table gen_metadata(idx, data)")
            con.executemany("insert into steps values (?,?,?,?)", steps)
            ts = self.when if when is None else when
            con.execute(
                "insert into steps values (1,15,3,?)", (wire(5, wire(1, wire(1, ts))),)
            )
            if data is not None:
                con.execute("insert into gen_metadata values (1,?)", (data,))
            con.commit()
        return db

    def transcript(self, *records, root=None, sid="session"):
        p = (
            (root or self.app)
            / "brain"
            / sid
            / ".system_generated/logs/transcript.jsonl"
        )
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(map(json.dumps, records)), encoding="utf8")
        return p

    def scan(self, cache=None):
        audit = health.Audit(self.home)
        if cache:
            audit._cache = ScanCache(path=cache)
        return audit.run()

    def test_paired_reads_deduplicate_steps_and_keep_distinct_calls(self):
        raw = step(self.f, self.when)
        self.database([(2, 132, 3, raw), (4, 132, 3, raw)])
        first = receipt(created_at=self.now.isoformat())
        self.transcript(
            request(self.f),
            first,
            request(self.f),
            first,
            request(self.f, 3),
            receipt(4, created_at=self.now.isoformat()),
        )
        result = self.scan()
        row = result["rows"][0]
        self.assertEqual((row["reads"], row["sessions"], row["signals"]), (2, 1, 0))
        self.assertEqual((row["recent"], row["last"]), (1, self.day))
        self.assertEqual(result["clients"]["Antigravity"]["scanned"], 1)

    def test_both_surfaces_have_independent_sessions_and_catalogs(self):
        a = self.skill("first", self.app / "builtin/skills")
        b = self.skill("second", self.cli / "builtin/skills")
        chars = {}
        for base, skill in [(self.app, a), (self.cli, b)]:
            block = f"- demo ({skill}): Sample\n- other ({self.f}): 文本"
            meta = wire(1, wire(1, f"<skills>\n{block}\n</skills>"))
            self.database([(2, 132, 3, step(self.f, self.when))], data=meta, root=base)
            self.transcript(
                request(self.f), receipt(created_at=self.now.isoformat()), root=base
            )
            chars["cli" if base == self.cli else "desktop"] = len(block)
        audit = health.Audit(self.home)
        result = audit.run()
        self.assertEqual(audit.agy_surface_sessions, {"desktop": 1, "cli": 1})
        shared = next(i for i in result["rows"] if i["name"] == "example")
        self.assertEqual((shared["reads"], shared["sessions"]), (2, 2))
        self.assertEqual(set(shared["agy_sources"]), {"desktop", "cli"})
        self.assertEqual(result["summary"]["listed"], 3)
        sources = result["visibility"]["antigravity"]["sources"]
        self.assertEqual({k: v["catalog_chars"] for k, v in sources.items()}, chars)
        self.assertEqual(result["clients"]["Antigravity"]["scanned"], 2)

    def test_latest_planner_date_beats_file_touch_and_forged_metadata(self):
        old = self.skill("old")
        for sid, p, age in [("new", self.f, 0), ("old", old, 86400)]:
            title = f"<skills>\n- foo ({p}): real\n</skills>"
            decoy = f"<skills>\n- example ({old}): arbitrary text\n</skills>"
            data = wire(9, decoy) + wire(1, wire(1, title))
            f = self.database(data=data, sid=sid, when=self.when - age, root=self.cli)
            os.utime(f, (self.when + age,) * 2)
        result = self.scan()
        matches = [row["name"] for row in result["rows"] if row["agy_visible"]]
        self.assertEqual(matches, ["example"])

    def test_catalog_in_unrelated_protobuf_field_is_not_a_snapshot(self):
        fake = f"<skills>\n- foo ({self.f}): example\n</skills>"
        self.database(data=wire(9, fake), root=self.cli)
        self.assertFalse(self.scan()["visibility"]["antigravity"]["has_snapshot"])

    def test_failure_missing_mismatched_or_empty_receipt_never_confirms(self):
        for i, (status, part) in enumerate(
            [
                (3, receipt(status="ERROR")),
                (7, receipt()),
                (3, receipt(error="bad")),
                (3, receipt(content="")),
                (3, receipt(5)),
                (3, receipt(0)),
                (3, receipt(status="QUEUED")),
                (3, receipt(success=False)),
            ]
        ):
            self.database([(2, 132, status, step(self.f, self.when))], sid=str(i))
            self.transcript(request(self.f), part, sid=str(i))
        self.database([(2, 132, 3, step(self.f, self.when))])
        self.transcript(request(self.skill("peer")), receipt())
        for row in self.scan()["rows"]:
            self.assertEqual(row["reads"], 0)

    def test_failure_consumes_its_request_and_revised_receipt_wins(self):
        raw = step(self.f, self.when)
        self.database([(2, 132, 7, raw), (3, 132, 3, raw), (5, 132, 3, raw)])
        self.transcript(
            request(self.f),
            receipt(status="ERROR"),
            receipt(3),
            request(self.f, 4),
            receipt(5),
            receipt(5, status="ERROR"),
        )
        self.assertEqual(self.scan()["rows"][0]["reads"], 0)

    def test_benchmark_marker_in_tool_output_does_not_exclude_normal_history(self):
        marker = wire(6, "/repo/runs/synthetic-1/off/input")
        raw = step(self.f, self.when, extra=marker)
        self.database([(2, 132, 3, raw)], root=self.cli)
        self.transcript(request(self.f), receipt(), root=self.cli)
        self.database([(0, 14, 3, marker), (2, 132, 3, raw)])
        self.transcript(request(self.f), receipt())
        result = self.scan()
        self.assertEqual(result["clients"]["Antigravity"]["excluded"], 1)
        self.assertEqual(result["rows"][0]["reads"], 1)

    def test_cross_file_cache_refresh_and_no_cached_output(self):
        cache = self.home / "cache.json"
        db = self.database([(2, 132, 3, step(self.f, self.when))])
        self.transcript(request(self.f), receipt())
        for _ in range(2):
            self.assertEqual(self.scan(cache)["rows"][0]["reads"], 1)
        self.assertNotIn("synthetic result", cache.read_text("utf8"))
        self.transcript(request(self.f), receipt(status="ERROR"))
        self.assertEqual(self.scan(cache)["rows"][0]["reads"], 0)
        self.transcript(request(self.f), receipt())
        db.with_name(db.name + "-wal").write_bytes(b"active")
        result = self.scan(cache)
        self.assertEqual(result["rows"][0]["reads"], 0)
        self.assertGreater(result["clients"]["Antigravity"]["unsupported"], 0)

    def test_legacy_explicit_identifiers_keep_created_at_results(self):
        item = request(self.f)
        item["tool_calls"][0]["id"] = "a"
        self.transcript(
            item,
            dict(
                type="TOOL_RESULT",
                tool_call_id="a",
                success=True,
                created_at=self.now.astimezone(dt.timezone.utc).isoformat(),
            ),
        )
        self.assertEqual(self.scan()["rows"][0]["last"], self.day)

    def test_revised_legacy_success_is_revoked_on_error(self):
        plan = request(self.f)
        plan["tool_calls"][0]["id"] = "a"
        response = dict(type="TOOL_RESULT", step_index=2, tool_call_id="a")
        self.transcript(
            plan,
            dict(response, success=True, created_at=self.now.isoformat()),
            dict(response, success=False, status="ERROR"),
        )
        row = self.scan()["rows"][0]
        self.assertEqual((row["reads"], row["signals"], row["last"]), (0, 0, ""))

    def test_replayed_inline_success_uses_step_not_line_number(self):
        plan = request(self.f)
        plan["tool_calls"][0]["success"] = True
        self.transcript(plan, plan, dict(plan, step_index=3))
        self.assertEqual(self.scan()["rows"][0]["reads"], 2)

    def test_revised_inline_failure_cancels_anonymous_success(self):
        plan = request(self.f)
        plan["tool_calls"][0]["success"] = True
        revised = request(self.f)
        revised["tool_calls"][0]["success"] = False
        self.transcript(plan, revised)
        self.assertEqual(self.scan()["rows"][0]["reads"], 0)

    def test_revised_inline_request_can_change_target(self):
        plan = request(self.f)
        revised = request(self.skill("other"))
        for item in (plan, revised):
            item["tool_calls"][0]["status"] = "success"
        self.transcript(plan, revised)
        rows = self.scan()["rows"]
        self.assertEqual([r["name"] for r in rows if r["reads"]], ["other"])

    def test_named_response_can_correct_inline_status_in_both_directions(self):
        for success in (True, False):
            with self.subTest(success=success):
                plan = request(self.f)
                plan["tool_calls"][0].update(id="a", success=not success)
                self.transcript(
                    plan,
                    dict(
                        type="TOOL_RESULT",
                        step_index=2,
                        tool_call_id="a",
                        success=success,
                        created_at=self.now.isoformat(),
                    ),
                )
                row = self.scan()["rows"][0]
                self.assertEqual(
                    (row["reads"], row["last"]),
                    (int(success), self.day if success else ""),
                )

    def test_revised_legacy_failure_becomes_one_dated_success(self):
        plan = request(self.f)
        plan["tool_calls"][0]["id"] = 0
        response = dict(type="TOOL_RESPONSE", step_index=2, call_id=0)
        revised = dict(response, success=True, created_at=self.now.isoformat())
        self.transcript(plan, dict(response, status="ERROR"), revised, revised)
        row = self.scan()["rows"][0]
        self.assertEqual((row["reads"], row["signals"], row["last"]), (1, 0, self.day))

    def test_revised_response_replaces_the_step_even_if_its_id_changes(self):
        plan = request(self.f)
        plan["tool_calls"][0]["id"] = "a"
        response = dict(type="TOOL_RESULT", step_index=2, success=True)
        self.transcript(
            plan, dict(response, tool_call_id="a"), dict(response, tool_call_id="b")
        )
        row = self.scan()["rows"][0]
        self.assertEqual((row["reads"], row["signals"]), (0, 1))

    def test_revised_legacy_result_without_steps_matches_only_its_call_id(self):
        plan = request(self.f)
        call = plan["tool_calls"][0]
        plan["tool_calls"] = [dict(call, id="a"), dict(call, id="b")]
        response = dict(type="TOOL_RESULT", success=True)
        self.transcript(
            plan,
            dict(response, tool_call_id="a"),
            dict(response, tool_call_id="b"),
            dict(response, tool_call_id="a", is_error=True),
        )
        self.assertEqual(self.scan()["rows"][0]["reads"], 1)

    def test_revised_planner_target_cannot_inherit_an_earlier_receipt(self):
        first = request(self.f)
        revised = request(self.skill("other"))
        for plan in (first, revised):
            plan["tool_calls"][0]["id"] = "a"
        self.transcript(
            first, dict(type="TOOL_RESULT", tool_call_id="a", success=True), revised
        )
        self.assertEqual(self.scan()["summary"]["used"], 0)

    def test_return_to_a_replaced_target_requires_a_fresh_receipt(self):
        original = request(self.f)
        replacement = request(self.skill("other"))
        for plan in (original, replacement):
            plan["tool_calls"][0]["id"] = "a"
        success = dict(type="TOOL_RESULT", tool_call_id="a", success=True)
        cache = self.home / "scan.json"
        for steps, expected in (
            ([original, success, original], 1),
            ([original, success, replacement, original], 0),
            ([original, success, replacement, original, success], 1),
        ):
            with self.subTest(steps=len(steps)):
                self.transcript(*steps)
                for _ in range(2):
                    data = self.scan(cache)
                    self.assertEqual(data["summary"]["used"], expected)
                    self.assertEqual(sum(r["reads"] for r in data["rows"]), expected)

    def test_unknown_storage_never_promotes_printed_document_paths(self):
        unrelated = step(self.f, self.when, tool="echo", extra=wire(2, "read_file"))
        db = self.database([(2, 132, 3, unrelated)], root=self.cli)
        self.assertFalse(_parse_agy_db_file(db).get("candidate_paths"))
        self.assertEqual(self.scan()["rows"][0]["signals"], 0)

    def test_bad_wire_length_does_not_abort_other_sessions(self):
        self.database([(2, 132, 3, b"\x0a\x7fread_file /some/SKILL.md")])
        self.transcript(request(self.f), receipt())
        self.database([(2, 132, 3, step(self.f, self.when))], sid="next")
        self.transcript(request(self.f), receipt(), sid="next")
        result = self.scan()
        self.assertEqual(result["rows"][0]["reads"], 1)
        self.assertGreater(result["clients"]["Antigravity"]["errors"], 0)

    def check_legacy_hint(self, *, bad_path=False, catalog=None):
        root = self.cli / "conversations"
        root.mkdir(parents=True)
        db = root / "legacy.db"
        with closing(sqlite3.connect(db)) as con:
            con.execute("create table steps(step_type, status, step_payload)")
            if bad_path:
                con.execute(
                    "insert into steps values (132,3,?)",
                    (b"read_file /broken/\xff/SKILL.md",),
                )
            if catalog is not None:
                con.execute("create table gen_metadata(idx, data)")
                con.execute("insert into gen_metadata values (1,?)", (catalog,))
            valid = f"view_file {self.f}".encode()
            con.execute("insert into steps values (132,3,?)", (valid,))
            con.commit()
        parsed = _parse_agy_db_file(db)
        self.assertTrue(parsed["ok"])
        self.assertEqual(parsed["errors"], 1)
        self.assertEqual(len(parsed["candidate_paths"]), 1)
        self.assertEqual(parsed["read_steps"], [])
        cache = self.home / "scan.json"
        for _ in range(2):
            data = self.scan(cache)
            row = data["rows"][0]
            self.assertEqual((row["signals"], row["reads"]), (1, 0))
            self.assertEqual(data["clients"]["Antigravity"]["errors"], 1)

    def test_bad_legacy_path_keeps_other_hints_but_never_proves_a_read(self):
        self.check_legacy_hint(bad_path=True)

    def test_bad_legacy_catalog_keeps_other_hints_but_never_proves_a_read(self):
        self.check_legacy_hint(catalog=b"<skills>\xff</skills>")

    def test_bad_sql_status_and_receipt_times_remain_unconfirmed(self):
        raw = step(self.f, self.when)
        self.database([(2, 132, b"changed", raw), (4, 132, 3, raw)])
        earlier = self.now - dt.timedelta(days=2)
        self.transcript(
            request(self.f),
            receipt(),
            request(self.f, 3),
            receipt(4, created_at=earlier.isoformat()),
        )
        result = self.scan(self.home / "cache.json")
        self.assertEqual(result["rows"][0]["reads"], 0)
        self.assertGreater(result["clients"]["Antigravity"]["errors"], 0)

    def test_cross_platform_catalog_and_failed_database(self):
        raw = step(self.f, self.when)
        self.database([(2, 132, 3, raw)], sid="a")
        self.transcript(request(self.f), receipt(), sid="a")
        db = self.database(sid="b")
        db.write_bytes(b"not a valid database")
        self.transcript(
            dict(
                type="SYSTEM",
                content=f"<skills>\n- Hello World ({self.f}): 中文\n</skills>",
            ),
            sid="b",
        )
        result = self.scan()
        self.assertEqual(result["rows"][0]["reads"], 1)
        self.assertEqual(result["summary"]["listed"], 1)
        self.assertEqual(result["clients"]["Antigravity"]["errors"], 1)

    def test_no_success_from_db_with_different_transcript(self):
        self.database([(2, 132, 3, step(self.f, self.when))], sid="a")
        self.transcript(request(self.f), receipt(), sid="b")
        result = self.scan()
        self.assertEqual(result["rows"][0]["reads"], 0)
        self.assertEqual(result["clients"]["Antigravity"]["scanned"], 2)

    def test_catalog_utc_offset_uses_local_day(self):
        instant = "2025-01-20T00:10:00+14:00"
        self.transcript(
            dict(
                type="SYSTEM",
                created_at=instant,
                content=f"<skills>\n- demo ({self.f}): desc\n</skills>",
            )
        )
        local = dt.datetime.fromisoformat(instant).astimezone().date().isoformat()
        result = self.scan()
        info = result["visibility"]["antigravity"]["sources"]["desktop"]
        self.assertEqual(info["file_date"], local)
        self.assertEqual(info["timestamp_source"], "event")

    def test_sqlite_uri_supports_spaces_hash_and_windows_extended_paths(self):
        db = self.database(sid="记录 # 2")
        if os.name == "nt" and not str(db).startswith("\\\\"):
            db = Path("\\\\?\\" + str(db))
        self.assertTrue(_parse_agy_db_file(db)["ok"])

    def test_broken_catalog_does_not_erase_verified_steps(self):
        blob = b"\x0a\x7f<skills>malformed</skills>"
        self.database([(2, 132, 3, step(self.f, self.when))], data=blob)
        self.transcript(request(self.f), receipt())
        result = self.scan()
        self.assertEqual(result["rows"][0]["reads"], 1)
        self.assertEqual(result["clients"]["Antigravity"]["errors"], 1)

    def test_known_plan_date_outranks_an_undated_touched_catalog(self):
        real = wire(1, wire(1, f"<skills>\n- A ({self.f}): example\n</skills>"))
        self.database(data=real)
        other = self.skill("other")
        log = self.transcript(
            dict(type="SYSTEM", content=f"<skills>\n- A ({other}): example\n</skills>"),
            sid="other",
        )
        os.utime(log, (self.when + 3600,) * 2)
        result = self.scan()
        self.assertEqual(
            [r["name"] for r in result["rows"] if r["agy_visible"]], ["example"]
        )
