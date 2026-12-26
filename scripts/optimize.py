"""Read-only optimization planning and strictly reversible local disable/restore."""

import datetime as dt
import hashlib
import os
import shutil
import uuid
from collections import defaultdict
from pathlib import Path

if __package__:
    from .local_io import read_json, write_json
    from .local_profile import MAX_BYTES
else:
    from local_io import read_json, write_json
    from local_profile import MAX_BYTES

BASE = Path(__file__).resolve().parents[1]
UNDO_FILE = "undo-log.json"


def _is_long_desc(row: dict) -> bool:
    codes = row.get("issue_codes")
    if codes is not None and "long_description" in codes:
        return True
    return any(str(i).startswith("简介偏长") for i in (row.get("issues") or ())) or int(
        row.get("desc_chars") or 0
    ) > 300


def _has_file_issue(row: dict) -> bool:
    codes = row.get("issue_codes")
    if codes is not None:
        return any(c != "long_description" for c in codes)
    return any(not str(i).startswith("简介偏长") for i in (row.get("issues") or ()))


def _is_bloated_body(row: dict) -> bool:
    return int(row.get("body_tokens") or 0) > 4500 or int(row.get("lines") or 0) > 500


def _canonical_rank(row: dict):
    # Prefer shared ~/.agents/skills, then more reads, then Codex visibility, then newer mtime.
    path = str(row.get("path") or "").replace("\\", "/").casefold()
    is_shared = 1 if "/.agents/skills/" in path else 0
    return (
        is_shared,
        int(row.get("reads") or 0),
        int(bool(row.get("desktop"))),
        str(row.get("mtime") or ""),
    )


def find_removable_duplicates(rows: list[dict]) -> list[tuple[dict, dict]]:
    """Only plain, same-scope standalone folders can enter a duplicate preview."""
    by_hash = defaultdict(list)
    for row in rows:
        if (row.get("group") != "个人" or not row.get("hash") or row.get("plugin")
                or row.get("single_file") or row.get("links") or row.get("managed")
                or row.get("configured_enabled") is False
                or not row.get("clients") or len(row["clients"]) != 1):
            continue
        path = Path(row["path"])
        # Roo Code mode directories are independent invocation scopes.
        if path.parent.parent.name.casefold().startswith("skills-"):
            continue
        try:
            if (path.name != "SKILL.md" or path.resolve(strict=True) != path.absolute()
                    or not path.is_file() or list(path.parent.iterdir()) != [path]):
                continue
            # Saved scans may outlive either copy. Only group unchanged files.
            with path.open("rb") as stream:
                raw = stream.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != row["hash"]:
                continue
        except (OSError, RuntimeError):
            continue
        by_hash[row["hash"], row["name"], tuple(row["clients"])].append(row)
    pairs = []
    for group in by_hash.values():
        if len(group) < 2:
            continue
        ordered = sorted(group, key=_canonical_rank, reverse=True)
        keeper = ordered[0]
        for candidate in ordered[1:]:
            if candidate.get("group") == "个人":
                pairs.append((candidate, keeper))
    return pairs


def build_optimization_plan(audit: dict) -> dict:
    """Build prioritized, quantified, strictly read-only optimization actions."""
    if audit.get("schema", 1) != 2 and ("history" in audit or "optimization" in audit):
        return dict(
            read_only=True, value_summary="旧版统计口径，请重新体检后再评估。",
            token_savings=dict(known=False, total=0), actions=[],
        )
    rows = audit.get("rows") or []
    cleanup = audit.get("cleanup_plan") or {}
    unused_plugins = cleanup.get("unused_plugins") or []
    stale_moves = cleanup.get("personal_moves") or []
    vis = (audit.get("visibility") or {}).get("codex") or {}
    budget = audit.get("budget") or {}
    overflow = budget.get("overflow_confirmed") is True

    dup_pairs = find_removable_duplicates(rows)
    dup_paths = {r["path"] for r, _ in dup_pairs}

    long_rows = [
        r for r in rows
        if r.get("group") in ("个人", "项目")
        and _is_long_desc(r)
        and r.get("path") not in dup_paths
    ]
    bloated_rows = [
        r for r in rows
        if r.get("group") in ("个人", "项目")
        and _is_bloated_body(r)
        and r.get("path") not in dup_paths
    ]
    file_issue_rows = [
        r for r in rows
        if r.get("group") in ("个人", "项目")
        and _has_file_issue(r)
    ]

    # Changing one entry can re-render every other entry. Only estimate the
    # hypothetical full-text difference, never add it to observed host usage.
    removed = {m["source"] for m in stale_moves}
    long_rows = [r for r in long_rows if str(Path(r["path"]).parent) not in removed]
    full_text_delta = sum(min(r.get("est_tokens", 0), r.get("savable_tokens", 0))
                          for r in long_rows if r.get("desktop"))

    actions = []
    if unused_plugins:
        names = [p["plugin"] for p in unused_plugins]
        actions.append({
            "priority": "P0" if overflow else "P1",
            "kind": "unused_plugins",
            "title": f"核对 {len(unused_plugins)} 个观察期内无记录的插件",
            "impact": "核对作用域、日志覆盖与使用需求",
            "count": len(unused_plugins),
            "savable_tokens": None,
            "items": names[:8],
            "cli_preview": "",
            "ai_prompt": (
                "请先核对以下暂无使用记录插件的用途与启用客户端，先列方案等我确认后再整体停用（不要单删内部文件）：\n"
                + "、".join(names)
            ),
        })

    if dup_pairs:
        names = [f"{r['name']}（保留 {k['path']}）" for r, k in dup_pairs]
        actions.append({
            "priority": "P0" if overflow else "P1",
            "kind": "duplicates",
            "title": f"核对 {len(dup_pairs)} 份同来源同文档候选",
            "impact": "先核对路径、策略和调用关系",
            "count": len(dup_pairs),
            "savable_tokens": None,
            "items": names[:8],
            "cli_preview": "python -B -X utf8 doctor.py disable --duplicates",
            "ai_prompt": (
                "请先核对以下重复个人 Skill 的来源与附属脚本差异，确认无独有脚本后用 doctor.py disable --duplicates 演练并等我确认后执行（可随时 restore 还原）：\n"
                + "\n".join(f"- 停用副本: {r['path']}（保留: {k['path']}）" for r, k in dup_pairs[:12])
            ),
        })

    if stale_moves:
        names = [m["name"] for m in stale_moves]
        actions.append({
            "priority": "P1",
            "kind": "stale_skills",
            "title": f"核对 {len(stale_moves)} 个超 90 天无记录的个人 Skill",
            "impact": "仅供人工核对，可逆移出",
            "count": len(stale_moves),
            "savable_tokens": None,
            "items": names[:8],
            "cli_preview": "python -B -X utf8 doctor.py disable " + " ".join(f"--name {n}" for n in names[:5]),
            "ai_prompt": (
                "请先核对以下超 90 天无记录的个人 Skill，先运行 doctor.py disable 演练确认影响范围，等我确认后再加 --apply 可逆移出观察两周：\n"
                + "、".join(names)
            ),
        })

    if long_rows:
        top_long = sorted(long_rows, key=lambda r: -int(r.get("savable_tokens") or r.get("desc_chars") or 0))
        actions.append({
            "priority": "P1" if overflow else "P2",
            "kind": "long_descriptions",
            "title": f"精简 {len(long_rows)} 个个人/项目 Skill 的超长说明",
            "impact": "仅影响展示简介的客户端，实际收益未测量",
            "count": len(long_rows),
            "savable_tokens": None,
            "items": [f"{r['name']}（{r.get('desc_chars', 0)} 字）" for r in top_long[:8]],
            "cli_preview": "",
            "ai_prompt": (
                "请帮我把以下个人 Skill 的 YAML description 精简到 160 字以内，保留核心用途与触发场景词，改前先逐条给我看 diff，确认后再保存：\n"
                + "\n".join(
                    f"- {r['name']}（{r.get('desc_chars', 0)} 字）：{r.get('path')}"
                    for r in top_long[:12]
                )
            ),
        })

    if file_issue_rows:
        actions.append({
            "priority": "P2",
            "kind": "file_issues",
            "title": f"修复 {len(file_issue_rows)} 个个人/项目 Skill 的文件异常",
            "impact": "修复缺失 frontmatter 或断链，确保模型正常识别与执行",
            "count": len(file_issue_rows),
            "savable_tokens": 0,
            "items": [r["name"] for r in file_issue_rows[:8]],
            "cli_preview": "",
            "ai_prompt": (
                "请检查并列出以下 Skill 的格式缺失或引用断链修复方案，确认后再修改：\n"
                + "\n".join(f"- {r['name']}：{r.get('path')}" for r in file_issue_rows[:12])
            ),
        })

    if bloated_rows:
        top_bloated = sorted(bloated_rows, key=lambda r: -int(r.get("body_tokens") or 0))
        actions.append({
            "priority": "P3",
            "kind": "bloated_bodies",
            "title": f"拆分 {len(bloated_rows)} 个正文过长的 Skill",
            "impact": "将详细参考移至 references/，降低触发时的上下文膨胀",
            "count": len(bloated_rows),
            "savable_tokens": 0,
            "items": [f"{r['name']}（约 {r.get('body_tokens', 0):,} Tokens）" for r in top_bloated[:8]],
            "cli_preview": "",
            "ai_prompt": (
                "请评估以下正文偏长的 Skill，建议将细枝末节拆到同级 references/ 目录并在 SKILL.md 保留索引，先给拆分方案等我确认后再改：\n"
                + "\n".join(
                    f"- {r['name']}（{r.get('lines', 0)} 行，约 {r.get('body_tokens', 0):,} Tokens）：{r.get('path')}"
                    for r in top_bloated[:10]
                )
            ),
        })

    parts = []
    if overflow:
        parts.append("最近一次 Codex 记录有目录预算告警")
    if dup_pairs:
        parts.append(f"{len(dup_pairs)} 份同文档候选需核对")
    if file_issue_rows:
        parts.append(f"{len(file_issue_rows)} 个个人或项目条目有待核对的格式或引用")
    parts.append("实际可回收量未知，不能由未显示简介或无记录推断")
    return {
        "read_only": True,
        "value_summary": "。".join(parts) + "。",
        "token_savings": {
            "known": False, "total": 0,
            "hypothetical_description_delta": full_text_delta,
        },
        "current_codex_tokens": vis.get("used_tokens"),
        "budget_tokens": budget.get("budget_tokens"),
        "actions": actions,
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


def plan_disable(audit: dict, *, paths=None, names=None, duplicates: bool = False) -> dict:
    """Resolve requested Skill disables strictly against audit rows (never modifies disk)."""
    rows = audit.get("rows") or []
    wanted_paths = {_norm_cmp(p) for p in (paths or ()) if p}
    wanted_names = {n.casefold() for n in (names or ()) if n}

    selected = []
    skipped = []
    seen_sources = set()

    def consider(row, reason):
        src_file = Path(row["path"])
        src_dir = src_file.parent
        key = _norm_cmp(src_dir)
        if key in seen_sources:
            return
        seen_sources.add(key)
        group = row.get("group", "")
        if row.get("single_file") or row.get("managed") or src_file.name != "SKILL.md":
            skipped.append(dict(name=row["name"], path=str(src_file), group=group,
                                reason="非独立 Skill 目录，请通过对应客户端管理。"))
            return
        if group != "个人":
            skipped.append({
                "name": row.get("name", ""),
                "path": str(src_dir),
                "group": group,
                "reason": f"仅支持可逆停用「个人」Skill；{group} Skill 请按所属客户端/插件/仓库管理。",
            })
            return
        if not src_dir.exists() and not src_dir.is_symlink():
            skipped.append({
                "name": row.get("name", ""),
                "path": str(src_dir),
                "group": group,
                "reason": "源目录不存在或已移动。",
            })
            return
        dest = _safe_disable_dest(src_dir)
        selected.append({
            "name": row.get("name", ""),
            "source": str(src_dir),
            "destination": str(dest),
            "est_tokens": int(row.get("est_tokens") or 0),
            "reason": reason,
        })

    if duplicates and audit.get("schema", 1) != 2:
        skipped.append(dict(name="", path="", group="", reason="请重新体检后再判断副本。"))
    elif duplicates:
        for row, keeper in find_removable_duplicates(rows):
            consider(row, f"与 {keeper['path']} 入口文档相同，请核对路径和策略")

    for name in sorted(wanted_names):
        matches = [r for r in rows if name in {r["name"].casefold(),
                                              (r.get("declared_name") or "").casefold()}]
        if len(matches) != 1:
            skipped.append(dict(name=name, path="", group="",
                                reason="同名条目较多，请按路径指定。" if matches else "没有找到名称。"))
        else:
            consider(matches[0], "按名称指定停用")
    for row in rows:
        f = Path(row["path"])
        if wanted_paths & {_norm_cmp(f), _norm_cmp(f.parent)}:
            consider(row, "按路径指定停用")

    return {
        "dry_run": True,
        "moves": selected,
        "skipped": skipped,
        "recoverable_tokens": None,
    }


def _undo_path(health_dir: Path) -> Path:
    return Path(health_dir) / UNDO_FILE


def _load_undo(health_dir: Path) -> list[dict]:
    p = _undo_path(health_dir)
    if not p.is_file():
        return []
    try:
        data = read_json(p)
        return data if isinstance(data, list) else []
    except (OSError, ValueError, TypeError):
        return []


def apply_disable(plan: dict, health_dir: Path) -> dict:
    """Move planned personal Skill folders to *-disabled and record undo entries."""
    moves = plan.get("moves") or []
    if not moves:
        return {"applied": [], "errors": [], "dry_run": False, "undo_log": str(_undo_path(health_dir))}
    health_dir = Path(health_dir)
    health_dir.mkdir(parents=True, exist_ok=True)
    log = _load_undo(health_dir)
    applied = []
    errors = []
    stamp = dt.datetime.now().isoformat(timespec="seconds")
    for item in moves:
        src = Path(item["source"])
        dst = Path(item["destination"])
        try:
            if not src.exists() and not src.is_symlink():
                raise FileNotFoundError(f"源目录不存在：{src}")
            if dst.exists() or dst.is_symlink():
                raise FileExistsError(f"目标已存在：{dst}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            op = {
                "id": uuid.uuid4().hex[:10],
                "timestamp": stamp,
                "name": item["name"],
                "source": str(src),
                "destination": str(dst),
                "reason": item.get("reason", ""),
                "restored": False,
            }
            log.append(op)
            applied.append(op)
        except OSError as exc:
            errors.append({"name": item["name"], "source": str(src), "error": str(exc)})
    write_json(_undo_path(health_dir), log)
    return {
        "dry_run": False,
        "applied": applied,
        "errors": errors,
        "skipped": plan.get("skipped") or [],
        "undo_log": str(_undo_path(health_dir)),
    }


def plan_restore(health_dir: Path, *, op_id: str | None = None, last: bool = False, restore_all: bool = False) -> dict:
    log = _load_undo(health_dir)
    pending = [op for op in log if isinstance(op, dict) and not op.get("restored")]
    if op_id:
        targets = [op for op in pending if op.get("id") == op_id]
    elif last:
        targets = [pending[-1]] if pending else []
    elif restore_all:
        targets = pending
    else:
        targets = pending
    moves = []
    skipped = []
    for op in targets:
        src = Path(op["destination"])
        dst = Path(op["source"])
        if not src.exists() and not src.is_symlink():
            skipped.append({"id": op["id"], "name": op["name"], "reason": f"停用目录已不存在：{src}"})
            continue
        if dst.exists() or dst.is_symlink():
            skipped.append({"id": op["id"], "name": op["name"], "reason": f"原位置已有同名目录：{dst}"})
            continue
        moves.append(op)
    return {
        "dry_run": True,
        "pending_count": len(pending),
        "moves": moves,
        "skipped": skipped,
    }


def apply_restore(plan: dict, health_dir: Path) -> dict:
    health_dir = Path(health_dir)
    log = _load_undo(health_dir)
    by_id = {op.get("id"): op for op in log if isinstance(op, dict)}
    restored = []
    errors = []
    stamp = dt.datetime.now().isoformat(timespec="seconds")
    for op in plan.get("moves") or []:
        src = Path(op["destination"])
        dst = Path(op["source"])
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            if op["id"] in by_id:
                by_id[op["id"]]["restored"] = True
                by_id[op["id"]]["restored_at"] = stamp
            restored.append({"id": op["id"], "name": op["name"], "source": str(dst)})
        except OSError as exc:
            errors.append({"id": op["id"], "name": op["name"], "error": str(exc)})
    write_json(_undo_path(health_dir), log)
    return {
        "dry_run": False,
        "restored": restored,
        "errors": errors,
        "skipped": plan.get("skipped") or [],
        "undo_log": str(_undo_path(health_dir)),
    }
