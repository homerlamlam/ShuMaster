"""Offline Claude Code and Gemini CLI sessions. Cache only skill event metadata."""

import hashlib
import json
import os
from pathlib import Path

if __package__:
    from .health_common import LOG_ERRORS, bench, norm, stamp
else:
    from health_common import LOG_ERRORS, bench, norm, stamp


def log_files(folder, pattern, stats):
    stats.setdefault("unsupported", 0)
    for path in folder.glob(pattern):
        if path.suffix.lower() in (".gz", ".zst", ".xz", ".zip", ".bz2", ".zstd"):
            stats["unsupported"] += 1
        elif path.suffix in (".jsonl", ".json", ".db"):
            yield path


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
        if isinstance(target, str) and norm(target).rsplit("/", 1)[-1].lower() == "skill.md":
            if cwd and Path(cwd).is_absolute() and not Path(target).anchor:
                target = os.path.normpath(Path(cwd) / target)
            return norm(target), "读取成功"
    return None


def _records(stream, result, legacy=False):
    for line in ([stream.read()] if legacy else stream):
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
    if date and (not result["first"] or date < result["first"]):
        result["first"] = date
    return date


def _identifier(value):
    return isinstance(value, (int, str)) and not isinstance(value, bool) and bool(value)


def claude_session(stream, path):
    result = dict(errors=0, first="", events=[], unsupported=True)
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
                if call and not part.get("is_error"):
                    result["events"].append([sid, cid, *call])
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


def gemini_session(stream, path):
    """Reduce the append-only transcript, including replacements and rewind records."""
    result = dict(errors=0, first="", events=[], unsupported=True)
    messages = {}
    sid, cwd = path.stem, ""
    legacy = path.suffix == ".json"

    def put(msg, fallback=None):
        if not isinstance(msg, dict) or not isinstance(msg.get("toolCalls", []), list):
            result["errors"] += 1
            return
        mid = msg.get("id", fallback)
        if not _identifier(mid):
            result["errors"] += 1
            return
        calls = msg.get("toolCalls", []) if msg.get("type", "gemini") == "gemini" else []
        messages[mid] = dict(timestamp=msg.get("timestamp"), toolCalls=calls)
        result["unsupported"] = False

    for record in _records(stream, result, legacy):
        try:
            if "$rewindTo" in record:
                target = record["$rewindTo"]
                if not isinstance(target, str):
                    raise ValueError("Bad rewind")
                if target not in messages:
                    messages.clear()
                else:
                    while messages.popitem()[0] != target:
                        pass
            elif "$patch" in record:
                _apply_patch(messages, record["$patch"])
            elif "id" in record and "type" in record:
                put(record)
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
                    if not isinstance(meta["messages"], list):
                        raise ValueError("Malformed messages")
                    if "$set" in record:
                        messages.clear()
                    result["unsupported"] = False
                    for i, msg in enumerate(meta["messages"]):
                        put(msg, str(i))
        except LOG_ERRORS:
            result["errors"] += 1
    if not _identifier(sid):
        raise ValueError("Invalid Gemini session ID")
    result["sid"] = sid
    for mid, message in messages.items():
        day = _remember(result, message["timestamp"])
        for i, call in enumerate(message["toolCalls"]):
            if not isinstance(call, dict):
                result["errors"] += 1
                continue
            if call.get("status") not in ("success", "completed"):
                continue
            output = call.get("result")
            if isinstance(output, dict) and (output.get("error") or output.get("is_error")):
                continue
            pair = _tool(call.get("name"), call.get("args"), cwd)
            if pair:
                cid = call.get("id")
                if not _identifier(cid):
                    cid = f"message:{mid}:{i}"
                result["events"].append([sid, cid, day, *pair, cwd])
    return result
