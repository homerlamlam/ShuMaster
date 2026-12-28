"""Read-only observations from Antigravity SQLite snapshots.

The protobuf layout is version-specific. Extract only planner time, initial
system text and read arguments, never infer any of them from tool output.
"""

import datetime as dt
import json
import re
from contextlib import closing

if __package__:
    from .health_common import bench, norm
    from .platform_utils import sqlite_snapshot_uri
else:
    from health_common import bench, norm
    from platform_utils import sqlite_snapshot_uri


def benchmark_request(text):
    return bench(text) or bool(re.search(r"/(?:on|off)/probe-[\da-f]{8}", norm(text)))


def _varint(data, pos):
    value = 0
    for shift in range(0, 70, 7):
        if pos >= len(data):
            break
        byte = data[pos]
        value |= (byte & 127) << shift
        pos += 1
        if byte < 128:
            return value, pos
    raise ValueError("malformed protobuf integer")


def _fields(data):
    """Iterate one message without copying unrelated blobs or recursing."""
    if not isinstance(data, (bytes, memoryview)):
        raise ValueError("expected length-delimited message")
    buf = memoryview(data)
    pos = 0
    while pos < len(buf):
        tag, pos = _varint(buf, pos)
        field, wire = tag >> 3, tag & 7
        if not field or wire not in (0, 1, 2, 5):
            raise ValueError("unexpected wire type")
        if wire == 0:
            value, pos = _varint(buf, pos)
        else:
            if wire == 2:
                size, pos = _varint(buf, pos)
            else:
                size = 8 if wire == 1 else 4
            if size > len(buf) - pos:
                raise ValueError("truncated protobuf field")
            value = buf[pos : pos + size] if wire == 2 else None
            pos += size
        yield field, value


def _get(data, *keys):
    for key in keys:
        found = False
        for k, value in _fields(data):
            if k != key:
                continue
            if found:
                raise ValueError("ambiguous scalar field")
            found = True
            data = value
        if not found:
            return None
    return data


def _text(value):
    if not isinstance(value, memoryview):
        raise ValueError("unexpected text field")
    return value.tobytes().decode("utf8")


def _timestamp(blob):
    seconds = _get(blob, 5, 1, 1)
    if isinstance(seconds, int) and seconds > 0:
        return dt.datetime.fromtimestamp(seconds).astimezone().isoformat()
    return ""


def _read_path(blob):
    if _get(blob, 5, 4, 2) not in (b"read_file", b"view_file"):
        return None
    targets = []
    for field, arg in _fields(_get(blob, 140)):
        if field == 1 and _get(arg, 1) in (
            b"Path",
            b"AbsolutePath",
            b"file_path",
            b"path",
        ):
            value = _text(_get(arg, 2)).strip()
            targets.append(json.loads(value) if value.startswith('"') else value)
    if len(targets) != 1 or not isinstance(targets[0], str):
        raise ValueError("ambiguous or missing read path")
    target = norm(targets[0])
    return target if target.lower().endswith("/skill.md") else None


def _legacy_hint(raw, status):
    """Without a step index, even an exact path is only a hint."""
    if status == 3:
        match = re.fullmatch(rb"(?:read_file|view_file)\s+(.+)", raw)
        if match and match[1].lower().endswith((b"/skill.md", b"\\skill.md")):
            return norm(match[1].decode("utf8"))
    return None


def _read_steps(db, record, indexed):
    index = "idx" if indexed else "NULL"
    query = f"select {index},status,step_payload from steps where step_type=132"
    for idx, status, raw in db.execute(query):
        if not isinstance(raw, bytes) or b"skill.md" not in raw.lower():
            continue
        try:
            if not indexed:
                hint = _legacy_hint(raw, status)
                if hint:
                    record["candidate_paths"].append(hint)
                continue
            path = _read_path(raw)
            if not path:
                continue
            if type(idx) is not int or idx < 0 or type(status) is not int:
                raise ValueError("invalid tool index or status")
            record["read_steps"].append([idx, path, status, _timestamp(raw)])
        except (ValueError, OverflowError, OSError):
            # A corrupt field must not discard the remaining conversation.
            record["errors"] += 1


def _system_catalog(db, indexed):
    if not db.execute(
        "select 1 from sqlite_master where type='table' and name='gen_metadata'"
    ).fetchone():
        return None
    last = db.execute(
        "select data from gen_metadata order by idx desc limit 1"
    ).fetchone()
    if not last or not isinstance(last[0], bytes) or b"<skills>" not in last[0]:
        return None
    raw = last[0]
    if not indexed and raw.lstrip().startswith(b"<skills>"):
        return raw.decode("utf8")
    system = _get(raw, 1, 1)
    return _text(system) if system is not None else None


def _read_database(db, record):
    """Exclude benchmark requests before reading tool steps or the system catalog."""
    indexed = any(r[1] == "idx" for r in db.execute("pragma table_info(steps)"))
    for (raw,) in db.execute("select step_payload from steps where step_type=14"):
        if isinstance(raw, bytes) and benchmark_request(raw.decode("utf8", "ignore")):
            record["excluded"] = True
            return None
    if indexed:
        plan = db.execute(
            "select step_payload from steps where step_type=15 "
            "order by idx desc limit 1"
        ).fetchone()
        if plan:
            try:
                record["plan_time"] = _timestamp(plan[0])
            except (ValueError, OverflowError, OSError):
                record["errors"] += 1

    _read_steps(db, record, indexed)
    try:
        return _system_catalog(db, indexed)
    except ValueError:
        record["errors"] += 1
        return None


def _snapshot(path):
    for suffix in ("-wal", "-journal"):
        try:
            if path.with_name(path.name + suffix).stat().st_size:
                return None
        except FileNotFoundError:
            pass
    info = path.stat()
    return info.st_size, info.st_mtime_ns, info.st_ino


def read_snapshot(path, catalog):
    """Avoid writing sidecars or caching an inconsistent active snapshot."""
    try:
        import sqlite3
    except ImportError:
        return {"ok": True, "unsupported": True}
    try:
        before = _snapshot(path)
        if before is None:
            return {"ok": True, "unsupported": True}
        result = dict(
            ok=True,
            excluded=False,
            conv_id=path.stem,
            errors=0,
            agy_paths=[],
            conv_mtime=dt.datetime.fromtimestamp(path.stat().st_mtime)
            .astimezone()
            .isoformat(),
            candidate_paths=[],
            read_steps=[],
            plan_time="",
        )
        uri = sqlite_snapshot_uri(path)
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.execute("pragma query_only=on")
            db.execute("pragma trusted_schema=off")
            system = _read_database(db, result)
        if _snapshot(path) != before:
            return {"ok": True, "unsupported": True}
        if system:
            result.update(catalog(system))
        result["first_date"] = result["plan_time"][:10]
        return result
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        return {"ok": False}
