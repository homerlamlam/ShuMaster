"""Discover local ShuMaster runs across registered and sibling workspaces."""
import hashlib
import os
import re
from datetime import datetime
from pathlib import Path
if __package__:
    from . import papers, platform_utils
    from .local_io import read_json, write_text
else:
    import papers, platform_utils
    from local_io import read_json, write_text


FILES = ("index.html", "share.png", "return.zip", "pairs.csv", "selection.csv", "results.json")


def registry():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local/share") / "ShuMaster/projects"


def key(path):
    return hashlib.sha256(os.path.normcase(str(path)).encode()).hexdigest()[:24]


def register(base):
    # One marker per installation avoids races between simultaneous clients.
    try:
        folder = registry()
        folder.mkdir(parents=True, exist_ok=True)
        write_text(folder / (key(base) + ".txt"), str(base))
    except OSError:
        pass  # Discovery must never be a prerequisite for scoring.


def projects(base):
    home = Path.home()
    candidates = {base}
    for value in os.environ.get("SHUMASTER_PROJECTS", "").split(os.pathsep):
        if value and Path(value).is_absolute() and not platform_utils.is_network_or_unc_path(value):
            candidates.add(Path(value))
    for folder in (base.parent, home / "Documents", home / "Desktop",
                   home / "Downloads", home / "Documents/ChatGPT",
                   home / ".codex/worktrees"):
        for pattern in ("ShuMaster*", "*/ShuMaster*"):
            try:
                candidates.update(folder.glob(pattern))
            except OSError:
                continue
    for marker in registry().glob("*.txt"):
        try:
            if marker.is_symlink() or marker.stat().st_size > 4096:
                continue
            path = Path(marker.read_text("utf8"))
            if path.is_absolute() and not platform_utils.is_network_or_unc_path(str(path)) and key(path) == marker.stem:
                candidates.add(path)
        except (OSError, ValueError):
            continue
    for p in sorted(candidates):
        try:
            if (p.resolve() == p and (p / "run30.py").is_file()
                    and (p / "scripts/report30.py").is_file() and (p / "runs").is_dir()
                    and (p / "runs").resolve() == p / "runs"):
                yield p
        except (OSError, RuntimeError):
            continue


def safe(path):
    return path.is_file() and path.resolve() == path and path.stat().st_nlink == 1


def data(path):
    try:
        if safe(path) and path.stat().st_size <= 16_000_000:
            value = read_json(path)
            if isinstance(value, dict):
                return value
    except (OSError, ValueError, RuntimeError):
        pass
    return {}


def entry(root, active, names, current, *, result=None):
    job = root.name
    cfg = data(root / "config.json")
    out = root / "report"
    if result is None:
        result = data(out / "results.json")
    rows = result.get("rows")
    if not isinstance(rows, list) or not all(
        isinstance(row, dict) and isinstance(row.get("task"), str)
        and all(isinstance(row.get(a, {}), dict) for a in ("off", "on"))
        for row in rows
    ):
        rows = []
    summary = result.get("summary")
    if not isinstance(summary, dict) or not all(
        isinstance(summary.get(a, {}), dict) for a in ("off", "on")
    ):
        summary = {}
    paper = result.get("selection")
    if not isinstance(paper, dict) or not paper:
        paper = data(root / "frozen.json")
    profile = paper.get("profile") or cfg.get("profile")
    if not isinstance(profile, str):
        profile = ""
    on_rows = [r.get("on") or {} for r in rows]
    first = on_rows[0] if on_rows else {}
    arms = ("off", "on")
    scores = {arm: summary.get(arm, {}).get("continuous") for arm in arms}
    totals = [summary.get(arm, {}).get("total") for arm in arms]
    valid_scores = all(type(v) in (int, float) and 0 <= v <= 100 for v in scores.values())
    # Old summary-only reports may not list the original selection.
    chosen = paper.get("chosen")
    valid_selection = isinstance(chosen, list) and all(isinstance(t, str) for t in chosen)
    paired = chosen is None or (
        valid_selection and [r.get("task") for r in rows] == chosen
        and all(isinstance(r.get(arm), dict) and r[arm] for r in rows for arm in arms)
    )
    stamp = re.match(r"web-(\d{8}-\d{6})-", job)
    when = None
    if stamp:
        try:
            when = datetime.strptime(stamp[1], "%Y%m%d-%H%M%S")
        except ValueError:
            pass  # User-defined identifiers may coincidentally look like timestamps.
    if when is None:
        when = datetime.fromtimestamp(root.stat().st_mtime)
    files = {}
    for name in names:
        f = root / (job + "-return.zip") if name == "return.zip" else out / name
        if safe(f):
            files[name] = f
    status = "未完成"
    if root == active:
        status = "运行中"
    elif rows and "index.html" in files and paired and valid_scores:
        status = "复判" if job.endswith("-regraded") else "已完成"
    elif (root.parent / (".stop-" + job)).exists():
        status = "已停止"
    elif (out / "results.json").exists():
        status = "报告不完整"
    identifier = "history-" + key(root)
    item = dict(id=identifier, job=job, date=when.strftime("%Y-%m-%d %H:%M:%S"),
                source=str(root.parent.parent), status=status,
                title=paper.get("title") or papers.title(profile, "") or "未记录卷型",
                agent=result.get("agent") or cfg.get("provider", ""),
                model=first.get("model") or cfg.get("model") or cfg.get("requested_model", ""),
                effort=first.get("effort") or cfg.get("effort", ""),
                skill=cfg.get("skill") or result.get("skill") or "",
                count=len(chosen) if valid_selection else len(rows),
                evidence=sum(bool(r.get("reads") or r.get("injected")) for r in on_rows),
                files=list(files))
    item["different"] = any(
        r.get("task") in current and r[arm].get("verifier") != current[r["task"]]
        for r in rows for arm in arms if r.get(arm)
    )
    complete = status in ("已完成", "复判")
    for arm in arms:
        item[arm] = scores[arm] if complete else None
    item["tokens"] = sum(totals) if complete and all(type(v) is int and v >= 0 for v in totals) else None
    return item, files


def scan(bases, active, names):
    items, routes, skipped = [], {}, 0
    current = {f.parent.parent.name: hashlib.sha256(f.read_bytes()).hexdigest()
               for f in (Path(__file__).resolve().parents[1] / "source").glob("*/verifier/test_outputs.py")}
    if __package__:
        from . import domain_bridge
    else:
        import domain_bridge
    current.update({t: domain_bridge.fingerprint(t) for t in domain_bridge.TASKS})
    for base in bases:
        try:
            roots = list((base / "runs").iterdir())
        except OSError:
            skipped += 1
            continue
        for root in roots:
            try:
                if (not root.is_dir() or root.resolve() != root
                        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", root.name)):
                    continue
                if not (root.name.startswith("web-") or (root / "config.json").is_file()
                        or (root / "report/results.json").is_file()):
                    continue
                item, files = entry(root, active, names, current)
                routes[item["id"]] = files
                items.append(item)
            except (OSError, ValueError, RuntimeError, KeyError, AttributeError, IndexError, TypeError):
                skipped += 1
    items.sort(key=lambda row: (row["date"], row["status"] == "复判"), reverse=True)
    return dict(items=items, skipped=skipped), routes
