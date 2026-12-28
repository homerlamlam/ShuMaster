"""Read-only optimization planning and strictly reversible local disable/restore."""

import datetime as dt
import hashlib
import os
import stat
import uuid
from collections import defaultdict
from itertools import chain
from pathlib import Path

if __package__:
    from . import optimization_actions as actions
    from .local_io import exclusive, read_json, write_json
    from .local_profile import (
        MAX_BYTES,
        has_file_issue,
        has_long_description,
        large_body,
        referenced_skills,
    )
else:
    import optimization_actions as actions
    from local_io import exclusive, read_json, write_json
    from local_profile import (
        MAX_BYTES,
        has_file_issue,
        has_long_description,
        large_body,
        referenced_skills,
    )

BASE = Path(__file__).resolve().parents[1]
UNDO_FILE = "undo-log.json"


def _canonical_rank(row: dict):
    # Prefer shared ~/.agents/skills, then more reads, then Codex visibility, then
    # newer mtime.
    path = str(row.get("path") or "").replace("\\", "/").casefold()
    is_shared = 1 if "/.agents/skills/" in path else 0
    return (
        is_shared,
        int(row.get("reads") or 0),
        int(bool(row.get("desktop"))),
        str(row.get("mtime") or ""),
    )


def _unchanged(path: Path, digest: str, *, standalone=False) -> bool:
    """A saved scan (or a preview) can outlive a file or its directory."""
    try:
        if (
            path.name != "SKILL.md"
            or path.resolve(strict=True) != path.absolute()
            or not path.is_file()
            or (standalone and list(path.parent.iterdir()) != [path])
        ):
            return False
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        return len(raw) <= MAX_BYTES and hashlib.sha256(raw).hexdigest() == digest
    except (OSError, RuntimeError):
        return False


def find_removable_duplicates(rows: list[dict]) -> list[tuple[dict, dict]]:
    """Only plain, same-scope standalone folders can enter a duplicate preview."""
    by_hash = defaultdict(list)
    referenced = referenced_skills(rows)
    for row in rows:
        if (row.get("group") != "个人" or not row.get("hash") or row.get("plugin")
                or row.get("single_file") or row.get("links") or row.get("managed")
                or row.get("configured_enabled") is False
                or not row.get("clients") or len(row["clients"]) != 1):
            continue
        path = Path(row["path"])
        # Roo Code mode directories are independent invocation scopes.
        if path in referenced or path.parent.parent.name.casefold().startswith(
            "skills-"
        ):
            continue
        by_hash[row["hash"], row["name"], tuple(row["clients"])].append(row)
    pairs = []
    for group in by_hash.values():
        if len(group) < 2:
            continue
        # Reopen only plausible duplicates, including the copy to be kept.
        verified = [
            r for r in group if _unchanged(Path(r["path"]), r["hash"], standalone=True)
        ]
        ordered = sorted(verified, key=_canonical_rank, reverse=True)
        pairs.extend((candidate, ordered[0]) for candidate in ordered[1:])
    return pairs


def _quality_candidates(rows, duplicates, stale):
    """Keep file diagnostics even when an entry is already marked for review."""
    duplicate_files = {Path(row["path"]) for row, _ in duplicates}
    stale_folders = {Path(move["source"]) for move in stale}
    descriptions, issues, bodies = [], [], []
    for row in rows:
        if row.get("group") not in ("个人", "项目"):
            continue
        if has_file_issue(row):
            issues.append(row)
        path = Path(row.get("path") or "")
        if path in duplicate_files:
            continue
        if has_long_description(row) and path.parent not in stale_folders:
            descriptions.append(row)
        if large_body(int(row.get("lines") or 0), int(row.get("body_tokens") or 0)):
            bodies.append(row)
    descriptions.sort(
        key=lambda r: -int(r.get("savable_tokens") or r.get("desc_chars") or 0)
    )
    bodies.sort(key=lambda r: -int(r.get("body_tokens") or 0))
    return descriptions, issues, bodies


def _estimate_descriptions(rows):
    # Removing an entry can change how other descriptions are rendered. This
    # full-text estimate is never added to observed host usage.
    delta = sum(
        min(r.get("est_tokens", 0), r.get("savable_tokens", 0))
        for r in rows if r.get("desktop")
    )
    return dict(known=False, total=0, hypothetical_description_delta=delta)


def build_optimization_plan(audit: dict) -> dict:
    """Rank read-only suggestions. Never reuse actionable advice from old scans."""
    if audit.get("schema", 1) != 2 and ("history" in audit or "optimization" in audit):
        return dict(
            read_only=True, value_summary="旧版统计口径，请重新体检后再评估。",
            token_savings=dict(known=False, total=0), actions=[],
        )
    rows = audit.get("rows") or []
    cleanup = audit.get("cleanup_plan") or {}
    plugins = cleanup.get("unused_plugins") or []
    stale = cleanup.get("personal_moves") or []
    duplicates = find_removable_duplicates(rows)
    descriptions, issues, bodies = _quality_candidates(rows, duplicates, stale)
    budget = audit.get("budget") or {}
    overflow = budget.get("overflow_confirmed") is True
    vis = (audit.get("visibility") or {}).get("codex") or {}
    first = "P0" if overflow else "P1"
    ranked = (
        (plugins, first, actions.plugins),
        (duplicates, first, actions.duplicates),
        (stale, "P1", actions.stale),
        (descriptions, "P1" if overflow else "P2", actions.descriptions),
        (issues, "P2", actions.file_issues),
        (bodies, "P3", actions.bodies),
    )
    return {
        "read_only": True,
        "value_summary": actions.summary(overflow, len(duplicates), len(issues)),
        "token_savings": _estimate_descriptions(descriptions),
        "current_codex_tokens": vis.get("used_tokens"),
        "budget_tokens": budget.get("budget_tokens"),
        "actions": [render(group, rank) for group, rank, render in ranked if group],
    }


def _safe_disable_dest(source: Path) -> Path:
    parent_root = source.parent  # e.g. ~/.codex/skills
    disabled_root = parent_root.parent / (parent_root.name + "-disabled")
    candidate = disabled_root / source.name
    if candidate.exists() or candidate.is_symlink():
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        candidate = disabled_root / f"{source.name}-{stamp}"
    return candidate


def _norm_cmp(p: str) -> str:
    return os.path.normcase(str(p)).replace("\\", "/")


def _selected_rows(rows, names, paths, skipped):
    """Match each requested name once, including aliases, before explicit paths."""
    wanted = {n.casefold() for n in (names or ()) if n}
    if wanted:
        by_name = defaultdict(list)
        for row in rows:
            aliases = {
                row["name"].casefold(),
                (row.get("declared_name") or "").casefold(),
            }
            for name in wanted.intersection(aliases):
                by_name[name].append(row)
        for name in sorted(wanted):
            matches = by_name[name]
            if len(matches) != 1:
                reason = "同名条目较多，请按路径指定。" if matches else "没有找到名称。"
                skipped.append(dict(name=name, path="", group="", reason=reason))
            else:
                yield matches[0], "按名称指定停用", None

    wanted_paths = {_norm_cmp(p) for p in (paths or ()) if p}
    if wanted_paths:
        for row in rows:
            file = Path(row["path"])
            if (
                _norm_cmp(file) in wanted_paths
                or _norm_cmp(file.parent) in wanted_paths
            ):
                yield row, "按路径指定停用", None


def _duplicate_requests(pairs):
    for row, keep in pairs:
        keeper = keep["path"]
        yield row, f"与 {keeper} 入口文档相同，请核对路径和策略", keeper


def _preview_move(row, reason, keeper, protected, skipped):
    file = Path(row["path"])
    folder = file.parent
    group = row.get("group", "")
    name = row.get("name", "")

    def reject(message, path=folder):
        skipped.append(dict(name=name, path=str(path), group=group, reason=message))

    if _norm_cmp(folder) in protected:
        return reject("这是本次去重需要保留的副本，不能同时移出。")
    if row.get("single_file") or row.get("managed") or file.name != "SKILL.md":
        return reject("非独立 Skill 目录，请通过对应客户端管理。", file)
    if group != "个人":
        return reject(
            f"仅支持可逆停用「个人」Skill；{group} Skill 请按所属客户端/插件/仓库管理。"
        )
    if not _unchanged(file, row.get("hash")):
        return reject("入口文档已更改、缺失或指向其他位置，请重新体检。")
    paths = dict(source=str(folder), destination=str(_safe_disable_dest(folder)))
    try:
        _, _, identity = _check_move(paths, False)
    except (OSError, ValueError, RuntimeError) as exc:
        return reject(str(exc))
    return dict(
        name=name, **paths, hash=row["hash"], directory_id=identity, keeper=keeper,
        est_tokens=int(row.get("est_tokens") or 0), reason=reason,
    )


def plan_disable(
    audit: dict, *, paths=None, names=None, duplicates: bool = False
) -> dict:
    """Resolve requested Skill disables strictly against audit rows, without writes."""
    rows = audit.get("rows") or []
    skipped, selected = [], []
    pairs = []
    if duplicates and audit.get("schema", 1) != 2:
        skipped.append(
            dict(name="", path="", group="", reason="请重新体检后再判断副本。")
        )
    elif duplicates:
        pairs = find_removable_duplicates(rows)
    protected = {_norm_cmp(Path(keep["path"]).parent) for _, keep in pairs}
    requests = chain(
        _duplicate_requests(pairs), _selected_rows(rows, names, paths, skipped)
    )
    seen = set()
    for row, reason, keeper in requests:
        source = _norm_cmp(Path(row["path"]).parent)
        if source in seen:
            continue
        seen.add(source)
        move = _preview_move(row, reason, keeper, protected, skipped)
        if move is not None:
            selected.append(move)
    return dict(dry_run=True, moves=selected, skipped=skipped, recoverable_tokens=None)


def _undo_path(health_dir: Path) -> Path:
    return Path(health_dir) / UNDO_FILE


def _directory_id(path: Path) -> list[int]:
    info = path.stat()
    if not stat.S_ISDIR(info.st_mode) or path.resolve(strict=True) != path:
        raise ValueError(f"目录不独立或路径已重定向：{path}")
    return [info.st_dev, info.st_ino]


def _paths(op: dict) -> tuple[Path, Path]:
    original, backup = Path(op["source"]), Path(op["destination"])
    expected = original.parent.parent / (original.parent.name + "-disabled")
    if (
        not original.is_absolute()
        or not original.name
        or not original.parent.name
        or ".." in original.parts
        or backup.parent != expected
        or not (
            backup.name == original.name or backup.name.startswith(original.name + "-")
        )
    ):
        raise ValueError("停用记录的目录不匹配，请核对原始记录。")
    return original, backup


def _load_undo(health_dir: Path) -> list[dict]:
    """Never turn an unreadable recovery log into an empty one."""
    path = _undo_path(health_dir)
    if path.is_symlink():
        raise ValueError(f"还原记录不能是链接：{path}")
    try:
        log = read_json(path)
    except FileNotFoundError:
        return []
    except ValueError as exc:
        raise ValueError(f"还原记录损坏，已停止操作：{path}") from exc
    if not isinstance(log, list):
        raise ValueError(f"还原记录格式错误：{path}")
    seen = set()
    for op in log:
        if (not isinstance(op, dict)
                or not all(isinstance(op.get(k), str) and op[k]
                           for k in ("id", "name", "source", "destination"))
                or type(op.get("restored")) is not bool or op["id"] in seen):
            raise ValueError(f"还原记录不完整或编号重复：{path}")
        seen.add(op["id"])
        original, backup = _paths(op)
        if op.get("moving"):
            # An interruption can occur on either side of the atomic rename.
            # Reconcile in memory. A preview must never rewrite the journal.
            for folder in (original, backup):
                try:
                    if _directory_id(folder) == op.get("directory_id"):
                        op["restored"] = folder == original
                        op.pop("moving")
                        break
                except (FileNotFoundError, ValueError):
                    continue
    return log


def _check_move(op: dict, restore: bool) -> tuple[Path, Path, list[int]]:
    original, backup = _paths(op)
    src, dst = (backup, original) if restore else (original, backup)
    identity = _directory_id(src)
    if op.get("moving") or identity != op.get("directory_id", identity):
        raise ValueError(f"目录已变更，请人工核对：{src}")
    if dst.parent.resolve() != dst.parent:
        raise ValueError(f"目标目录已重定向：{dst.parent}")
    try:
        dst.lstat()
    except FileNotFoundError:
        return src, dst, identity
    raise FileExistsError(f"目标已存在：{dst}")


def _apply(plan: dict, health_dir: Path, *, restore: bool) -> dict:
    health_dir = Path(health_dir)
    journal = _undo_path(health_dir)
    done, errors = [], []
    result = {"dry_run": False, "errors": errors, "skipped": plan.get("skipped") or [],
              "undo_log": str(journal), "restored" if restore else "applied": done}
    moves = plan.get("moves") or []
    if not moves:
        return result
    with exclusive(journal.with_suffix(".lock")):
        log = _load_undo(health_dir)
        by_id = {op["id"]: op for op in log}
        for item in moves:
            stamp = dt.datetime.now().isoformat(timespec="seconds")
            try:
                if restore:
                    op = by_id.get(item["id"])
                    if not op or op["restored"]:
                        raise ValueError("还原记录已变更，请重新预览。")
                else:
                    op = dict(
                        id=uuid.uuid4().hex[:10],
                        timestamp=stamp,
                        name=item["name"],
                        source=item["source"],
                        destination=item["destination"],
                        directory_id=item.get("directory_id"),
                        reason=item.get("reason", ""),
                        restored=False,
                    )
                src, dst, identity = _check_move(op, restore)
                if restore and dict(op, directory_id=identity) != item:
                    raise ValueError("还原记录或备份目录已变更，请重新预览。")
                op["directory_id"] = identity
                dst.parent.mkdir(parents=True, exist_ok=True)
            except (OSError, RuntimeError, ValueError) as exc:
                errors.append(
                    dict(name=item["name"], source=item["source"], error=str(exc))
                )
                continue

            # Persist intent before touching the folder. Do not fall back to
            # copy/delete or move inside an existing directory.
            if not restore:
                log.append(op)
            op["moving"] = True
            write_json(journal, log)
            op.pop("moving")
            try:
                if not restore:
                    keeper = item.get("keeper")
                    if not _unchanged(
                        src / "SKILL.md", item.get("hash"), standalone=bool(keeper)
                    ) or (
                        keeper
                        and not _unchanged(Path(keeper), item["hash"], standalone=True)
                    ):
                        raise ValueError("入口文档或保留副本已变更，请重新体检。")
                _check_move(op, restore)
                src.rename(dst)
            except (OSError, RuntimeError, ValueError) as exc:
                if not restore:
                    log.pop()
                errors.append(dict(name=item["name"], source=str(src), error=str(exc)))
            else:
                if restore:
                    op.update(restored=True, restored_at=stamp)
                    done.append(dict(id=op["id"], name=op["name"], source=str(dst)))
                else:
                    done.append(op)
            write_json(journal, log)
    return result


def apply_disable(plan: dict, health_dir: Path) -> dict:
    return _apply(plan, health_dir, restore=False)


def plan_restore(
    health_dir: Path,
    *,
    op_id: str | None = None,
    last: bool = False,
    restore_all: bool = False,
) -> dict:
    if op_id is not None and (not isinstance(op_id, str) or not op_id.strip()):
        raise ValueError("请指定有效的操作编号。")
    if sum((op_id is not None, last, restore_all)) > 1:
        raise ValueError("--id、--last、--all 只能选择一个还原范围。")
    pending = [op for op in _load_undo(health_dir) if not op["restored"]]
    if op_id:
        targets = [op for op in pending if op["id"] == op_id]
    elif last:
        targets = pending[-1:]
    else:
        targets = pending
    moves, skipped = [], []
    for op in targets:
        try:
            _, _, identity = _check_move(op, restore=True)
        except (OSError, RuntimeError, ValueError) as exc:
            skipped.append(dict(id=op["id"], name=op["name"], reason=str(exc)))
        else:
            # Old journals have no ID. At least bind the preview to today's backup.
            moves.append(dict(op, directory_id=identity))
    return dict(dry_run=True, pending_count=len(pending), moves=moves, skipped=skipped)


def apply_restore(plan: dict, health_dir: Path) -> dict:
    return _apply(plan, health_dir, restore=True)
