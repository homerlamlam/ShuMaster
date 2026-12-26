"""Offline Antigravity CLI and desktop SQLite / transcript parsers."""

import datetime as dt
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

if __package__:
    from .agy_storage import benchmark_request, read_snapshot
    from .health_common import LOG_ERRORS, norm, stamp, utc_key
    from .health_sessions import log_files
else:
    from agy_storage import benchmark_request, read_snapshot
    from health_common import LOG_ERRORS, norm, stamp, utc_key
    from health_sessions import log_files

AGY_SKILL_RE = re.compile(r"(?im)^- [^(\n\r]+?[ \t]+\(([^\n]+?[\\/]SKILL\.md)\):")
_SKILL_PATH_EXTRACT_RE = re.compile(
    r"""(?i)(?:[a-z]:/|/|~/)[^'"\x00-\x1f\r\n;<>|]{1,380}?/skill\.md(?![\w./-])"""
)


def _catalog_paths(block):
    paths = {}
    for raw in AGY_SKILL_RE.findall(block):
        key = norm(raw)
        if (
            re.match(r"^(?:[a-z]:/|/)", key)
            and ".." not in key.split("/")
            and "\0" not in key
        ):
            paths.setdefault(key, raw)
    return sorted(paths.values())


def _catalog(text):
    # Only call this on a system field. Never inspect a user or tool message.
    for match in re.finditer(r"<skills>(.*?)</skills>", text, re.DOTALL):
        paths = _catalog_paths(match[1])
        if paths:
            return dict(agy_paths=paths, catalog_chars=len(match[1].strip()))
    return {}


def _parse_agy_db_file(path):
    return read_snapshot(path, _catalog)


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
    if (
        event.get("error")
        or event.get("is_error")
        or event.get("isError")
        or event.get("success") is False
    ):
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
        # An appended correction can revoke a previously successful result.
        # Keep only call metadata until all revisions are known, never content.
        planner_calls = {}
        named_results = {}
        issued = defaultdict(dict)
        catalog = dict(agy_paths=[])
        requests = {}
        receipts = {}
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
            for number, line in enumerate(stream, 1):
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
                if etype in (
                    "SYSTEM",
                    "SYSTEM_PROMPT",
                    "SYSTEM_MESSAGE",
                    "USER_INPUT",
                    "PLANNER_RESPONSE",
                    "TOOL_RESULT",
                    "TOOL_RESPONSE",
                ):
                    recognized = True
                when = event.get("created_at") or event.get("timestamp")
                day = stamp(when)
                idx = event.get("step_index")
                if type(idx) is not int or idx < 0:
                    idx = None
                slot = idx if idx is not None else -number
                if idx is not None:
                    # Appended revisions replace the same step, including errors.
                    requests.pop(idx, None)
                    receipts.pop(idx, None)
                    planner_calls.pop(idx, None)
                    named_results.pop(idx, None)
                    if etype == "GENERIC":
                        state = _outcome(event)
                        if state is not False:
                            state = (
                                True
                                if event.get("status") == "DONE"
                                and isinstance(event.get("content"), str)
                                and event["content"].strip()
                                else None
                            )
                        receipts[idx] = [idx, state, day]
                        continue
                if day and (not first or day < first):
                    first = day
                if etype == "USER_INPUT":
                    content = str(event.get("content") or "")
                    if benchmark_request(content):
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
                            result = _outcome(tc)
                            if cid is None and result is None and idx is not None:
                                requests.setdefault(idx, []).append(key)
                            else:
                                if cid is not None:
                                    issued[cid].setdefault(key, number)
                                planner_calls.setdefault(slot, []).append(
                                    (cid, key, day, result, number)
                                )
                if etype in ("TOOL_RESPONSE", "TOOL_RESULT"):
                    cid = event.get("tool_call_id", event.get("call_id"))
                    if type(cid) in (str, int) and cid in issued:
                        named_results[slot] = (cid, number, day, _outcome(event))
                if etype not in ("SYSTEM_MESSAGE", "SYSTEM", "SYSTEM_PROMPT"):
                    continue
                content = event.get("content")
                if isinstance(content, str) and "<skills>" in content:
                    snapshot = _catalog(content)
                    if snapshot:
                        time = dt.datetime.fromisoformat(utc_key(when)) if day else None
                        catalog = dict(
                            snapshot,
                            plan_time=time.astimezone().isoformat() if time else "",
                        )
        results = {
            cid: (n, day, state) for cid, n, day, state in named_results.values()
        }
        planned = defaultdict(dict)
        for group in planner_calls.values():
            for cid, key, day, state, line_number in group:
                if cid is None:
                    # Inline outcomes can be replayed or corrected by step too.
                    finish(key, day, state)
                    continue
                if state is not None or key not in planned[cid]:
                    since = line_number if state is not None else issued[cid][key]
                    planned[cid][key] = (day, state, since)
        for cid, targets in planned.items():
            if len(targets) != 1:
                signals.update(targets)
                continue
            key, (started, state, since) = next(iter(targets.items()))
            n, day, outcome = results.get(cid, (0, "", None))
            if n > since:
                finish(key, day or started, outcome)
            else:
                finish(key, started, state)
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
            "requests": sorted(requests.items()),
            "receipts": list(receipts.values()),
            **catalog,
            "errors": errors,
        }
    except (OSError, ValueError, OverflowError, IndexError):
        return {"ok": False}


def _joined_reads(database, transcript):
    """Use SQLite's tool identity and arguments, not adjacent free-form output."""
    confirmed = list(transcript.get("read_events", ()))
    leads = set(transcript.get("signals", ()))
    leads.update(database.get("candidate_paths", ()))
    receipts = {idx: (state, day) for idx, state, day in transcript.get("receipts", ())}
    pending = Counter()
    requests = iter(transcript.get("requests", ()))
    request = next(requests, None)
    tools = database.get("read_steps", ())
    ids = Counter(step[0] for step in tools)
    for idx, target, status, when in sorted(tools, key=lambda row: row[0]):
        while request is not None and request[0] < idx:
            pending.update(request[1])
            request = next(requests, None)
        matched = pending[target] > 0
        if matched:
            pending[target] -= 1
        state, day = receipts.get(idx, (None, ""))
        if status == 7 or state is False:
            continue
        db_day = stamp(when)
        if (
            matched
            and ids[idx] == 1
            and state is True
            and status == 3
            and not (db_day and day and db_day != day)
        ):
            confirmed.append([target, day or db_day])
        else:
            leads.add(target)
    while request is not None:
        pending.update(request[1])
        request = next(requests, None)
    leads.update(p for p, count in pending.items() if count)
    return confirmed, leads


def _sessions(audit, root, stats):
    """Merge two cached observations by conversation id only inside one client."""
    paths = defaultdict(dict)
    for path in log_files(root / "conversations", "*.db*", stats):
        paths[Path(path.stem)]["db"] = path
    for path in log_files(
        root / "brain", "*/.system_generated/logs/transcript.jsonl*", stats
    ):
        paths[Path(path.parents[2].name)]["log"] = path
    for key, sources in sorted(paths.items()):
        previous = stats["excluded"]
        db, log = {}, {}
        if "db" in sources:
            db = audit._record(sources["db"], stats, _parse_agy_db_file) or {}
        if "log" in sources and stats["excluded"] == previous:
            log = audit._record(sources["log"], stats, _parse_agy_transcript) or {}
        if stats["excluded"] == previous and (db or log):
            yield str(key), db, log


def collect_antigravity(audit):
    client = "Antigravity"
    stats = audit.stats[client]
    audit.agy_snapshots = {}
    audit.agy_snapshot_metrics = {}
    audit.agy_surface_sessions = {}
    latest = {}
    for surface, root in (
        ("cli", audit.agy),
        ("desktop", audit.agy.parent / "antigravity"),
    ):
        for key, db, log in _sessions(audit, root, stats):
            stats["scanned"] += 1
            audit.agy_surface_sessions[surface] = (
                audit.agy_surface_sessions.get(surface, 0) + 1
            )
            sid = surface + ":" + key
            for record in (db, log):
                if record.get("first_date"):
                    audit.client_dates[client].append(record["first_date"])
                if not record.get("agy_paths"):
                    continue
                instant = record.get("plan_time") or record["conv_mtime"]
                rank = bool(record.get("plan_time")), utc_key(instant), key
                if surface not in latest or rank > latest[surface]:
                    latest[surface] = rank
                    paths = list(map(Path, record["agy_paths"]))
                    audit.agy_snapshots[surface] = instant, paths
                    audit.agy_snapshot_metrics[surface] = dict(
                        catalog_chars=record.get("catalog_chars"),
                        timestamp_source="event" if record.get("plan_time") else "file",
                    )
            confirmed, signals = _joined_reads(db, log)
            for target, day in confirmed:
                audit.events.append((client, sid, day, target, "读取成功"))
            for target in sorted(signals):
                audit.events.append((client, sid, "", target, "读取线索"))
    if latest:
        audit.agy_desktop = audit.agy_snapshots[max(latest, key=latest.get)]
