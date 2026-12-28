"""Offline Claude Code and Gemini CLI sessions. Cache only skill event metadata."""

import hashlib
import json
import os
import stat
from fnmatch import fnmatchcase
from pathlib import Path

if __package__:
    from .health_common import LOG_ERRORS, bench, norm, stamp
    from .platform_utils import scan_path
else:
    from health_common import LOG_ERRORS, bench, norm, stamp
    from platform_utils import scan_path


def log_files(folder, pattern, stats, *, archive_filter=None):
    """Bound enumeration to a supported layout and report unreadable subtrees.

    Path.glob suppresses directory errors on some Python versions. Never follow
    links inside a log tree or try to read a socket/FIFO as a transcript.
    """
    stats.setdefault("unsupported", 0)
    segments = pattern.split("/")
    pending = [(folder, 0)]
    while pending:
        base, level = pending.pop()
        recursive = segments[level] == "**"
        try:
            with os.scandir(scan_path(base)) as entries:
                for entry in entries:
                    if not recursive and not fnmatchcase(entry.name, segments[level]):
                        continue
                    try:
                        if entry.is_symlink() or (
                            os.name == "nt"
                            and entry.stat(follow_symlinks=False).st_file_attributes
                            & stat.FILE_ATTRIBUTE_REPARSE_POINT
                        ):
                            continue
                        path = scan_path(base / entry.name)
                        if entry.is_dir(follow_symlinks=False):
                            if recursive:
                                pending.append((path, level))
                            elif level + 1 < len(segments):
                                pending.append((path, level + 1))
                            continue
                        # Codex can export upper-case suffixes. Normalize the
                        # filename for matching only, never the actual path.
                        name = entry.name.lower() if archive_filter else entry.name
                        if (
                            not recursive
                            and level + 1 != len(segments)
                            or not fnmatchcase(name, segments[-1])
                            or not entry.is_file(follow_symlinks=False)
                        ):
                            continue
                        if archive_filter and archive_filter(path):
                            yield path
                        elif path.suffix.lower() in (
                            ".gz",
                            ".zst",
                            ".xz",
                            ".zip",
                            ".bz2",
                            ".zstd",
                        ):
                            stats["unsupported"] += 1
                        elif archive_filter:
                            if name.endswith(".jsonl"):
                                yield path
                        elif path.suffix in (".jsonl", ".json", ".db"):
                            yield path
                    except OSError:
                        stats["errors"] += 1
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError:
            stats["errors"] += 1


def project_index(roots):
    # Gemini CLI utils/paths.ts getProjectHash hashes the unmodified project root.
    index = {}
    for p in roots:
        raw = str(p)
        variants = {raw}
        if raw.startswith("\\\\?\\UNC\\"):
            variants.add("\\\\" + raw[8:])
        elif raw.startswith("\\\\?\\"):
            variants.add(raw[4:])
        for variant in variants:
            key = hashlib.sha256(variant.encode("utf-8", errors="replace")).hexdigest()
            index[key] = str(p)
    return index


def scoped_events(rec, projects):
    """The same cached transcript can be examined with different --workspace values."""
    project = projects.get(rec.get("project_hash"))
    for sid, cid, day, target, kind, cwd in rec["events"]:
        if project and not cwd:
            cwd = project
            if kind == "读取成功" and not Path(target).anchor:
                target = norm(os.path.normpath(Path(cwd) / target))
        yield sid, cid, day, target, kind, cwd


def _tool(name, args, cwd):
    if not isinstance(args, dict):
        return None
    if name in ("Skill", "activate_skill", "use_skill"):
        target = args.get("skill") or args.get("name")
        if isinstance(target, str) and target.strip():
            return target.strip(), "显式调用"
    if name in ("Read", "read_file"):
        target = args.get("file_path") or args.get("path") or args.get("absolute_path")
        if (
            isinstance(target, str)
            and norm(target).rsplit("/", 1)[-1].lower() == "skill.md"
        ):
            if cwd and Path(cwd).is_absolute() and not Path(target).anchor:
                target = os.path.normpath(Path(cwd) / target)
            return norm(target), "读取成功"
    return None


def _records(stream, result, legacy=False):
    for line in [stream.read()] if legacy else stream:
        if not line.strip():
            continue
        try:
            item = json.loads(line)
            if isinstance(item, dict):
                yield item
            else:
                result["errors"] += 1
        except LOG_ERRORS:
            result["errors"] += 1


def _remember(result, timestamp):
    date = stamp(timestamp)
    if date:
        result["days"].add(date)
    return date


def _identifier(value):
    return isinstance(value, (int, str)) and not isinstance(value, bool) and bool(value)


def _failed(result):
    """Inspect structured tool errors only, never strings in the assistant's answer."""
    parts = result if isinstance(result, list) else [result]
    for part in parts:
        if not isinstance(part, dict):
            continue
        response = part.get("functionResponse")
        payload = response.get("response") if isinstance(response, dict) else None
        for value in (part, payload):
            if isinstance(value, dict) and (
                value.get("is_error")
                or value.get("isError")
                or value.get("error")
                or value.get("success") is False
                or value.get("status") in ("error", "failed", "denied")
            ):
                return True
    return False


def claude_session(stream, path):
    result = dict(errors=0, days=set(), cwds=set(), events=[], unsupported=True)
    pending = {}
    for record in _records(stream, result):
        cwd = record.get("cwd") if isinstance(record.get("cwd"), str) else ""
        if bench(cwd):
            return {"excluded": True}
        sid = record.get("sessionId", path.stem)
        msg = record.get("message", {})
        if not _identifier(sid) or not isinstance(msg, dict):
            result["errors"] += 1
            continue
        if "content" not in msg:
            continue
        if cwd:
            result["cwds"].add(cwd)
        result["unsupported"] = False
        day = _remember(result, record.get("timestamp"))
        if not isinstance(msg["content"], list):
            continue
        for part in msg["content"]:
            if not isinstance(part, dict):
                continue
            kind = part.get("type")
            if kind not in ("tool_use", "tool_result"):
                continue
            actor = msg.get("role") or record.get("type")
            expected = "assistant" if kind == "tool_use" else "user"
            if actor and actor != expected:
                continue
            cid = part.get("id" if kind == "tool_use" else "tool_use_id")
            if not isinstance(cid, str) or not cid:
                result["errors"] += 1
                continue
            key = sid, cid
            if kind == "tool_use":
                pair = _tool(part.get("name"), part.get("input"), cwd)
                if pair:
                    pending[key] = day, *pair, cwd
            else:
                call = pending.pop(key, None)
                if (
                    call
                    and not _failed(part)
                    and not _failed(record.get("toolUseResult"))
                ):
                    started, target, kind, origin = call
                    result["events"].append(
                        [sid, cid, day or started, target, kind, origin or cwd]
                    )
    result["days"] = sorted(result["days"])
    result["cwds"] = sorted(result["cwds"])
    return result


def _apply_patch(messages, patch):
    """Match the Gemini CLI patch stream before considering a call final."""
    updates = patch.get("updates", [])
    if not isinstance(updates, list):
        raise ValueError("Bad updates")
    for update in [patch, *updates]:
        if not isinstance(update, dict):
            raise ValueError("Bad update")
        message = messages.get(update.get("id"))
        if not message:
            continue
        for change in update.get("toolCalls", []):
            if not isinstance(change, dict) or not change.get("id"):
                continue
            for call in message["toolCalls"]:
                if isinstance(call, dict) and call.get("id") == change["id"]:
                    for field in ("status", "result"):
                        if field in change:
                            call[field] = change[field]
    for key in ("removeIds", "orderIds"):
        ids = patch.get(key, [])
        if not isinstance(ids, list):
            raise ValueError("Bad message order")
        for mid in ids:
            if mid in messages:
                msg = messages.pop(mid)
                if key == "orderIds":
                    messages[mid] = msg


def _put_message(messages, result, msg, fallback=None):
    if not isinstance(msg, dict) or not isinstance(msg.get("toolCalls", []), list):
        result["errors"] += 1
        return
    mid = msg.get("id", fallback)
    kind = msg.get("type", "gemini")
    if not _identifier(mid) or kind not in (
        "gemini", "user", "info", "error", "warning", "system"
    ):
        result["errors"] += 1
        return
    calls = msg.get("toolCalls", []) if kind == "gemini" else []
    messages[mid] = dict(timestamp=msg.get("timestamp"), toolCalls=calls)
    result["unsupported"] = False


def _rewind(messages, target):
    """A rewind removes the target itself and every subsequent message."""
    if not isinstance(target, str):
        raise ValueError("Bad rewind")
    if target not in messages:
        messages.clear()
    else:
        while messages.popitem()[0] != target:
            pass


def _update_messages(messages, result, batch, *, replace):
    if not isinstance(batch, list):
        raise ValueError("Malformed messages")
    if replace:
        messages.clear()
    result["unsupported"] = False
    for i, msg in enumerate(batch):
        _put_message(messages, result, msg, str(i))


def _gemini_events(messages, result, sid, cwd):
    """Resolve calls only after applying every patch, replacement and rewind."""
    for mid, message in messages.items():
        day = _remember(result, message["timestamp"])
        for i, call in enumerate(message["toolCalls"]):
            if not isinstance(call, dict):
                result["errors"] += 1
                continue
            if call.get("status") not in ("success", "completed"):
                continue
            if _failed(call) or _failed(call.get("result")):
                continue
            pair = _tool(call.get("name"), call.get("args"), cwd)
            if pair:
                cid = call.get("id")
                if not _identifier(cid):
                    cid = f"message:{mid}:{i}"
                yield [sid, cid, day, *pair, cwd]


def gemini_session(stream, path):
    """Reduce the append-only transcript, including replacements and rewind records."""
    result = dict(errors=0, days=set(), unsupported=True)
    messages = {}
    sid, cwd = path.stem, ""
    for record in _records(stream, result, path.suffix == ".json"):
        try:
            if "$rewindTo" in record:
                _rewind(messages, record["$rewindTo"])
            elif "$patch" in record:
                _apply_patch(messages, record["$patch"])
            elif "id" in record and "type" in record:
                _put_message(messages, result, record)
            else:
                meta = record.get("$set", record)
                if not isinstance(meta, dict):
                    raise ValueError("Malformed metadata")
                sid = meta.get("sessionId", sid)
                if isinstance(meta.get("projectHash"), str):
                    result["project_hash"] = meta["projectHash"]
                if isinstance(meta.get("cwd"), str):
                    cwd = meta["cwd"]
                    if bench(cwd):
                        return {"excluded": True}
                if "messages" in meta:
                    _update_messages(
                        messages, result, meta["messages"], replace="$set" in record
                    )
        except LOG_ERRORS:
            result["errors"] += 1
    if not _identifier(sid):
        raise ValueError("Invalid Gemini session ID")
    # Gemini nests subagents in chats/<parent session>/<child id>. The child
    # identifier is scoped to its parent, including when migrating .json to .jsonl.
    if path.parent.parent.name == "chats":
        sid = f"{path.parent.name}/{sid}"
    result["sid"] = sid
    result["cwds"] = [cwd] if cwd else []
    result["events"] = list(_gemini_events(messages, result, sid, cwd))
    result["days"] = sorted(result["days"])
    return result


def collect_json_sessions(audit, projects):
    """Merge client transcripts after cache lookup so request scope stays current."""
    claude, gemini = "Claude Code", "Gemini CLI"
    cl = log_files(audit.claude_dir / "projects", "**/*.jsonl*", audit.stats[claude])
    # macOS sandbox-exec keeps runtime state in a separate cache.
    gem_files = []
    for root in (audit.gem / "tmp", audit.gem_home / ".cache/.gemini/tmp"):
        for pattern in ("*/chats/*.json*", "*/chats/*/*.json*"):
            gem_files.extend(log_files(root, pattern, audit.stats[gemini]))
    # A JSONL migration can leave its old JSON behind, even after a rewind.
    gem_files.sort(key=lambda p: (p.suffix != ".jsonl", str(p)))
    calls, jsonl_ids = set(), set()
    for client, paths, parser in (
        (claude, sorted(cl), claude_session),
        (gemini, gem_files, gemini_session),
    ):
        stats = audit.stats[client]
        for path in paths:
            rec = audit._record(path, stats, parser)
            if not rec:
                continue
            if client == gemini:
                if path.suffix == ".jsonl":
                    jsonl_ids.add(rec["sid"])
                elif rec["sid"] in jsonl_ids:
                    stats["duplicates"] = stats.get("duplicates", 0) + 1
                    continue
            stats["scanned"] += 1
            audit.client_dates[client].extend(rec["days"])
            audit.client_cwds[client].update(rec["cwds"])
            project = projects.get(rec.get("project_hash"))
            if project and not rec["cwds"]:
                audit.client_cwds[client].add(project)
            for sid, cid, day, target, kind, cwd in scoped_events(rec, projects):
                key = client, sid, cid
                if key in calls:
                    stats["duplicate_calls"] = stats.get("duplicate_calls", 0) + 1
                    continue
                calls.add(key)
                audit.events.append((client, sid, day, target, kind, cwd))
