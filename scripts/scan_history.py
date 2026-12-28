"""Resolve completed local scans and compare inventory snapshots without rescanning."""

import re
import stat
from pathlib import Path

if __package__:
    from .health_common import norm
    from .local_io import read_json
else:
    from health_common import norm
    from local_io import read_json

BASE = Path(__file__).resolve().parents[1]


def _row_diff_key(row):
    if row.get("path"):
        return norm(row["path"])
    return (row.get("name", "").casefold(), row.get("group", ""), row.get("plugin", ""))


def _identity(row):
    return dict(
        name=row.get("name", ""),
        group=row.get("group", ""),
        plugin=row.get("plugin", ""),
    )


def _incompatible(old_audit, new_audit):
    incomplete = any(
        a.get("history", {}).get("discovery_errors") for a in (old_audit, new_audit)
    )
    if (
        incomplete
        or old_audit.get("scope") != new_audit.get("scope")
        or old_audit.get("schema") != new_audit.get("schema")
    ):
        return dict(
            available=True,
            comparable=False,
            added=[],
            removed=[],
            delta={},
            newly_used=[],
            became_disable_candidates=[],
            visibility_change={},
            reason=(
                "扫描目录存在异常，不能推断安装或移除。"
                if incomplete
                else "扫描根目录、工作区、时区或统计版本不同，不能推断安装或移除。"
            ),
        )
    return None


def _exclusive_rows(source, other):
    return [
        dict(**_identity(source[k]), est_tokens=source[k].get("est_tokens", 0))
        for k in sorted(source.keys() - other.keys(), key=str)
    ]


def _row_changes(old_map, new_map, old_audit):
    old_date = old_audit.get("date")
    newly_used, newly_observed = [], []
    became_disable = []
    for k in sorted(old_map.keys() & new_map.keys(), key=str):
        o_row, n_row = old_map[k], new_map[k]
        if o_row.get("reads", 0) == 0 and n_row.get("reads", 0) > 0:
            # Undated or previously recorded activity can surface during a backfill.
            backfill = old_audit.get("scope") and (
                not old_date or (n_row.get("last") or "") <= old_date
            )
            (newly_observed if backfill else newly_used).append(
                dict(
                    **_identity(n_row),
                    reads=n_row.get("reads", 0),
                    old_suggestion=o_row.get("suggestion", o_row.get("action", "")),
                )
            )
        if (
            o_row.get("suggestion") != "可停用观察"
            and n_row.get("suggestion") == "可停用观察"
        ):
            became_disable.append(_identity(n_row))
    return newly_used, newly_observed, became_disable


def _inventory_tokens(audit):
    legacy = audit.get("visibility", {}).get("codex", {})
    return audit.get("budget", {}).get(
        "estimated_full_tokens", legacy.get("estimated_full_tokens", 0)
    )


def _summary_delta(old, new):
    a, b = old.get("summary", {}), new.get("summary", {})
    keys = ("entries", "used", "recent", "no_trace", "truncated", "no_desc")
    delta = {k: b.get(k, 0) - a.get(k, 0) for k in keys}
    delta["est_tokens"] = _inventory_tokens(new) - _inventory_tokens(old)
    return delta


def _visibility_change(old, new):
    a = old.get("visibility", {}).get("codex", {})
    b = new.get("visibility", {}).get("codex", {})
    previous, current = a.get("omit_descriptions"), b.get("omit_descriptions")
    return dict(
        old_omit_descriptions=previous,
        new_omit_descriptions=current,
        restored_descriptions=previous is True and current is False,
        old_used_tokens=a.get("used_tokens"),
        new_used_tokens=b.get("used_tokens"),
    )


def diff_audits(old_audit, new_audit):
    incompatible = _incompatible(old_audit, new_audit)
    if incompatible is not None:
        return incompatible
    old_map = {_row_diff_key(r): r for r in old_audit.get("rows", [])}
    new_map = {_row_diff_key(r): r for r in new_audit.get("rows", [])}
    used, observed, candidates = _row_changes(old_map, new_map, old_audit)
    return dict(
        available=True,
        comparable=True,
        old_date=old_audit.get("date", ""),
        new_date=new_audit.get("date", ""),
        added=_exclusive_rows(new_map, old_map),
        removed=_exclusive_rows(old_map, new_map),
        delta=_summary_delta(old_audit, new_audit),
        visibility_change=_visibility_change(old_audit, new_audit),
        newly_used=used,
        newly_observed=observed,
        became_disable_candidates=candidates,
    )


def _entry(path, kind):
    try:
        info = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return None
    if (
        not kind(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        return None
    return info


def _marker(folder):
    # A junction or link is not an independently published scan.
    if _entry(folder, stat.S_ISDIR) is None:
        return None
    return _entry(folder / "audit.json", stat.S_ISREG)


def _published(base):
    if base.is_dir():
        for folder in base.iterdir():
            marker = _marker(folder)
            if marker is not None:
                yield folder, marker


def completed_scans(base: Path) -> list[Path]:
    """Order published scans by scan timestamp, then by completion within a second."""

    def order(item):
        folder, marker = item
        match = re.fullmatch(r"(\d{8}-\d{6})-[0-9a-f]{5}", folder.name)
        stamp = match[1] if match else folder.name
        return stamp, marker.st_mtime_ns, folder.name

    return [folder for folder, _ in sorted(_published(base), key=order)]


def recent_report(base: Path, now: float):
    """Require a regular marker from the last five minutes and a local page."""
    candidates = (
        (marker.st_mtime_ns, folder)
        for folder, marker in _published(base)
        if 0 <= now - marker.st_mtime <= 300
        and _entry(folder / "index.html", stat.S_ISREG)
    )
    latest = max(candidates, default=None)
    return latest[1] / "index.html" if latest else None


def resolve_scan(base: Path, scan_id=None):
    if scan_id is None:
        scans = completed_scans(base)
        if not scans:
            raise ValueError("No completed health scans found")
        return scans[-1]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", scan_id):
        raise ValueError("Invalid scan ID")
    target = base / scan_id
    if _marker(target) is None:
        raise ValueError("Unknown scan ID")
    return target


def compare_scans(health_dir=None, old_id=None, new_id=None):
    base = Path(health_dir or (BASE / "health"))
    if old_id is not None or new_id is not None:
        if not (old_id and new_id):
            raise ValueError("Specify both --old and --new scan IDs")
        old_dir = resolve_scan(base, old_id)
        new_dir = resolve_scan(base, new_id)
    else:
        scans = completed_scans(base)
        if len(scans) < 2:
            return dict(
                available=False,
                reason="至少需要两次体检记录才能对比",
                scans=[p.name for p in scans],
            )
        old_dir, new_dir = scans[-2], scans[-1]

    old_audit = read_json(old_dir / "audit.json")
    new_audit = read_json(new_dir / "audit.json")
    result = diff_audits(old_audit, new_audit)
    result.update(old_id=old_dir.name, new_id=new_dir.name)
    return result
