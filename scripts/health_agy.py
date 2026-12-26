"""Offline Antigravity CLI SQLite and Desktop transcript parsers."""

import datetime as dt
import json
import re

if __package__:
    from .health_common import LOG_ERRORS, bench, norm
else:
    from health_common import LOG_ERRORS, bench, norm

AGY_SKILL_RE = re.compile(r"(?m)^- [^\s(\n]+\s+\(([^)\n]+?[\\/]SKILL\.md)\):")
_SKILL_PATH_EXTRACT_RE = re.compile(
    r"""(?i)(?:[a-z]:/|/|~/)[^'"\x00-\x1f\r\n;<>|]{1,380}?/skill\.md"""
)


def _parse_agy_db_file(path):
    import sqlite3

    try:
        conv_mtime = dt.datetime.fromtimestamp(path.stat().st_mtime).isoformat()
        conv_date = conv_mtime[:10]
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
                        block = txt[
                            start_idx : end_idx if end_idx > start_idx else len(txt)
                        ]
                        agy_paths = list(AGY_SKILL_RE.findall(block))
                        if agy_paths:
                            break
            return {
                "ok": True,
                "excluded": False,
                "conv_id": path.stem,
                "conv_mtime": conv_mtime,
                "conv_date": conv_date,
                "candidate_paths": sorted(candidate_paths),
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


def _parse_agy_transcript(path):
    try:
        conv_id = path.parents[2].name
        conv_mtime = dt.datetime.fromtimestamp(path.stat().st_mtime).isoformat()
        conv_date = conv_mtime[:10]
        reads = set()
        agy_paths = []
        errors = 0
        with path.open("rb", buffering=64 * 1024) as stream:
            for line in stream:
                if not line.strip():
                    continue
                if b"skill.md" not in line.lower() and b"<skills>" not in line:
                    continue
                try:
                    event = json.loads(line)
                except LOG_ERRORS:
                    errors += 1
                    continue
                if not isinstance(event, dict):
                    continue
                etype = event.get("type")
                if etype == "USER_INPUT":
                    content = str(event.get("content") or "")
                    if bench(content):
                        return {"ok": True, "excluded": True}
                if etype == "PLANNER_RESPONSE":
                    for tc in event.get("tool_calls") or ():
                        if not isinstance(tc, dict):
                            continue
                        if tc.get("name") not in ("read_file", "view_file"):
                            continue
                        args = tc.get("args") or {}
                        if not isinstance(args, dict):
                            continue
                        target = _strip_json_str(
                            args.get("Path")
                            or args.get("AbsolutePath")
                            or args.get("file_path")
                            or args.get("path")
                        )
                        if target and norm(target).endswith("/skill.md"):
                            reads.add(norm(target))
                content = event.get("content")
                if not agy_paths and isinstance(content, str) and "<skills>" in content:
                    start_idx = content.find("<skills>")
                    end_idx = content.find("</skills>", start_idx)
                    block = content[
                        start_idx : end_idx if end_idx > start_idx else len(content)
                    ]
                    agy_paths = list(AGY_SKILL_RE.findall(block))
        return {
            "ok": True,
            "excluded": False,
            "conv_id": conv_id,
            "conv_mtime": conv_mtime,
            "conv_date": conv_date,
            "reads": sorted(reads),
            "agy_paths": agy_paths,
            "errors": errors,
        }
    except (OSError, ValueError, OverflowError):
        return {"ok": False}
