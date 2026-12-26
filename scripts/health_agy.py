"""Offline Antigravity CLI SQLite and Desktop transcript parsers."""

import datetime as dt
import json
import re

if __package__:
    from .health_common import LOG_ERRORS, bench, norm, stamp
else:
    from health_common import LOG_ERRORS, bench, norm, stamp

AGY_SKILL_RE = re.compile(r"(?im)^- [^\s(\n]+[ \t]+\(([^\n]+?[\\/]SKILL\.md)\):")
_SKILL_PATH_EXTRACT_RE = re.compile(
    r"""(?i)(?:[a-z]:/|/|~/)[^'"\x00-\x1f\r\n;<>|]{1,380}?/skill\.md(?![\w./-])"""
)


def _catalog_paths(block):
    paths = {}
    for raw in AGY_SKILL_RE.findall(block):
        key = norm(raw)
        if re.match(r"^(?:[a-z]:/|/)", key) and ".." not in key.split("/") and "\0" not in key:
            paths.setdefault(key, raw)
    return sorted(paths.values())


def _parse_agy_db_file(path):
    import sqlite3

    try:
        conv_mtime = dt.datetime.fromtimestamp(path.stat().st_mtime).isoformat()
        conv_date = conv_mtime[:10]
        # Immutable SQLite opens ignore an outstanding WAL. Do not silently
        # present the older base database or open a client-owned writable sidecar.
        try:
            if path.with_name(path.name + "-wal").stat().st_size:
                return {"ok": True, "unsupported": True}
        except FileNotFoundError:
            pass
        # Read-only snapshot of local CLI SQLite tool payloads. The schema is not a public API.
        db = sqlite3.connect(
            path.absolute().as_uri() + "?mode=ro&immutable=1", uri=True
        )
        try:
            excluded = False
            candidate_paths = set()
            for tp, status, raw in db.execute(
                "select step_type,status,step_payload from steps where step_type in (14,132)"
            ):
                if not isinstance(raw, bytes):
                    continue
                if re.search(
                    rb"(?i)(?:[/\\]+runs[/\\]+[\w-]+[/\\]+(?:on|off)[/\\]+|[/\\]+\.cli-native[/\\]+|[/\\]+(?:on|off)[/\\]+probe-[\da-f]{8,})",
                    raw,
                ):
                    excluded = True
                    break
                if (
                    tp == 132
                    and status == 3
                    and b"read_file" in raw
                    and b"skill.md" in raw.lower()
                ):
                    text = raw.decode("utf8", "ignore").replace("\\", "/")
                    for match in _SKILL_PATH_EXTRACT_RE.findall(text):
                        candidate_paths.add(norm(match))
            if excluded:
                return {"ok": True, "excluded": True}
            agy_paths = []
            has_gm = bool(
                db.execute(
                    "select 1 from sqlite_master where type='table' and name='gen_metadata'"
                ).fetchone()
            )
            if has_gm:
                for (raw,) in db.execute(
                    "select data from gen_metadata order by idx desc limit 5"
                ):
                    if isinstance(raw, bytes) and b"<skills>" in raw:
                        txt = raw.decode("utf8", "ignore")
                        start_idx = txt.find("<skills>")
                        end_idx = txt.find("</skills>", start_idx)
                        if end_idx <= start_idx:
                            continue
                        block = txt[start_idx:end_idx]
                        agy_paths = _catalog_paths(block)
                        if agy_paths:
                            break
            return {
                "ok": True,
                "excluded": False,
                "conv_id": path.stem,
                "conv_mtime": conv_mtime,
                "conv_date": conv_date,
                "first_date": "",
                "candidate_paths": sorted(candidate_paths),
                "read_dates": {},
                "agy_paths": agy_paths,
            }
        finally:
            db.close()
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        return {"ok": False}


def _strip_json_str(val):
    if not isinstance(val, str):
        return ""
    s = val.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        try:
            decoded = json.loads(s)
            if isinstance(decoded, str):
                return decoded
        except ValueError:
            return s[1:-1]
    return s


def _outcome(event):
    """Unknown response formats stay unconfirmed, even if an output exists."""
    status = str(event.get("status") or "").casefold()
    if (event.get("error") or event.get("is_error") or event.get("isError")
            or event.get("success") is False):
        return False
    if status in ("failed", "error", "cancelled", "canceled", "denied", "aborted"):
        return False
    if status in ("success", "succeeded") or event.get("success") is True:
        return True
    return None


def _parse_agy_transcript(path):
    try:
        conv_id = path.parents[2].name
        conv_mtime = dt.datetime.fromtimestamp(path.stat().st_mtime).isoformat()
        conv_date = conv_mtime[:10]
        reads = {}
        read_events = []
        signals = set()
        pending = {}
        finished = set()
        agy_paths = []
        errors = 0
        first = ""
        recognized = False

        def finish(target, day, outcome):
            if outcome is True:
                reads[target] = max(day, reads.get(target, ""))
                read_events.append([target, day])
            elif outcome is None:
                signals.add(target)

        with path.open("rb", buffering=64 * 1024) as stream:
            for line in stream:
                if not line.strip():
                    continue
                try:
                    event = json.loads(line)
                except LOG_ERRORS:
                    errors += 1
                    continue
                if not isinstance(event, dict):
                    errors += 1
                    continue
                etype = event.get("type")
                if etype in ("SYSTEM", "SYSTEM_PROMPT", "SYSTEM_MESSAGE", "USER_INPUT",
                            "PLANNER_RESPONSE", "TOOL_RESULT", "TOOL_RESPONSE"):
                    recognized = True
                day = stamp(event.get("timestamp"))
                if day and (not first or day < first):
                    first = day
                if etype == "USER_INPUT":
                    content = str(event.get("content") or "")
                    if bench(content):
                        return {"ok": True, "excluded": True}
                    continue
                if etype == "PLANNER_RESPONSE":
                    calls = event.get("tool_calls") or []
                    if not isinstance(calls, list):
                        errors += 1
                        continue
                    for tc in calls:
                        if not isinstance(tc, dict):
                            continue
                        if tc.get("name") not in ("read_file", "view_file"):
                            continue
                        args = tc.get("args") or {}
                        if not isinstance(args, dict):
                            errors += 1
                            continue
                        target = _strip_json_str(
                            args.get("Path")
                            or args.get("AbsolutePath")
                            or args.get("file_path")
                            or args.get("path")
                        )
                        if not target:
                            errors += 1
                        elif norm(target).lower().endswith("/skill.md"):
                            key = norm(target)
                            cid = tc.get("id", tc.get("tool_call_id"))
                            if type(cid) not in (str, int) or cid == "":
                                cid = None
                            if cid in finished:
                                continue
                            result = _outcome(tc)
                            if result is None and cid is not None:
                                pending.setdefault(cid, (key, day))
                            else:
                                if cid is not None:
                                    pending.pop(cid, None)
                                    finished.add(cid)
                                finish(key, day, result)
                if etype in ("TOOL_RESPONSE", "TOOL_RESULT"):
                    cid = event.get("tool_call_id", event.get("call_id"))
                    result = _outcome(event)
                    if type(cid) in (str, int) and cid in pending and result is not None:
                        key, started = pending.pop(cid)
                        finished.add(cid)
                        finish(key, day or started, result)
                if etype not in ("SYSTEM_MESSAGE", "SYSTEM", "SYSTEM_PROMPT"):
                    continue
                content = event.get("content")
                if isinstance(content, str) and "<skills>" in content:
                    start_idx = content.find("<skills>")
                    end_idx = content.find("</skills>", start_idx)
                    if end_idx > start_idx:
                        agy_paths = _catalog_paths(content[start_idx:end_idx])
        signals.update(key for key, _ in pending.values())
        return {
            "ok": True,
            "excluded": False,
            "unsupported": not recognized,
            "conv_id": conv_id,
            "conv_mtime": conv_mtime,
            "conv_date": first or conv_date,
            "first_date": first,
            "reads": sorted(reads),
            "read_events": read_events,
            "read_dates": reads,
            "signals": sorted(signals),
            "agy_paths": agy_paths,
            "errors": errors,
        }
    except (OSError, ValueError, OverflowError, IndexError):
        return {"ok": False}
