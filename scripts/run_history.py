"""Discover local ShuMaster runs across registered and sibling workspaces."""
import hashlib
import os
import re
import time
from datetime import datetime
from pathlib import Path

if __package__:
    from . import papers, platform_utils
    from .local_io import read_json, write_text
    from .report_values import (
        ARMS,
        activations,
        consistent_scores,
        paired_rows,
        read_skills,
        task_list,
    )
    from .trial_records import successful_answer, token_metrics
else:
    import papers
    import platform_utils
    from local_io import read_json, write_text
    from report_values import (
        ARMS,
        activations,
        consistent_scores,
        paired_rows,
        read_skills,
        task_list,
    )
    from trial_records import successful_answer, token_metrics


FILES = (
    "index.html",
    "share.png",
    "return.zip",
    "pairs.csv",
    "selection.csv",
    "results.json",
)


def registry():
    return (
        Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local/share")
        / "ShuMaster/projects"
    )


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
        if (
            value
            and Path(value).is_absolute()
            and not platform_utils.is_network_or_unc_path(value)
        ):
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
            if (
                path.is_absolute()
                and not platform_utils.is_network_or_unc_path(str(path))
                and key(path) == marker.stem
            ):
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


def selection(root, result):
    """Use the original paper when available, including for a partial report."""
    paper = result.get("selection")
    return {**(paper if isinstance(paper, dict) else {}), **data(root / "frozen.json")}


def _paired_scores(result, rows, paper, cfg):
    embedded = result.get("selection", {})
    chosen = paper.get("chosen")
    if not isinstance(embedded, dict) or embedded.get("chosen", chosen) != chosen:
        return False
    if "chosen" in paper and not task_list(chosen):
        return False
    profiles = [x["profile"] for x in (paper, embedded, cfg) if "profile" in x]
    if any(
        not isinstance(p, str) or not p.strip() or p != profiles[0] for p in profiles
    ):
        return False
    return (paired_rows(rows, chosen)
            and consistent_scores(rows, result.get("summary"), allow_legacy=True))


def _job_date(root):
    stamp = re.match(r"web-(\d{8}-\d{6})-", root.name)
    if stamp:
        try:
            when = datetime.strptime(stamp[1], "%Y%m%d-%H%M%S")
            return when.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass  # Some user-defined identifiers resemble invalid timestamps.
    return datetime.fromtimestamp(root.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")


def _report_files(root, names):
    files = {}
    for name in names:
        if name == "return.zip":
            path = root / (root.name + "-return.zip")
        else:
            path = root / "report" / name
        if safe(path):
            files[name] = path
    return files


def _status(root, active, complete):
    if root == active:
        return "运行中"
    if complete:
        return "复判" if root.name.endswith("-regraded") else "已完成"
    if (root.parent / (".stop-" + root.name)).exists():
        return "已停止"
    if (root / "report/results.json").exists():
        return "报告不完整"
    return "未完成"


def _has_evidence(answer):
    # A serialized empty list or an unreadable legacy field proves no event.
    try:
        return bool(read_skills(answer) or activations(answer))
    except ValueError:
        return False


def _metadata(root, paper, cfg, result, rows, status, files):
    profile = paper.get("profile") or cfg.get("profile")
    if not isinstance(profile, str):
        profile = ""
    chosen = paper.get("chosen")
    on_rows = [r["on"] for r in rows]
    first = on_rows[0] if on_rows else {}
    return dict(
        id="history-" + key(root),
        job=root.name,
        date=_job_date(root),
        source=str(root.parent.parent),
        status=status,
        title=paper.get("title") or papers.title(profile, "") or "未记录卷型",
        agent=result.get("agent") or cfg.get("provider", ""),
        model=first.get("model") or cfg.get("model") or cfg.get("requested_model", ""),
        effort=first.get("effort") or cfg.get("effort", ""),
        skill=cfg.get("skill") or result.get("skill") or "",
        count=len(chosen) if task_list(chosen) else len(rows),
        evidence=sum(map(_has_evidence, on_rows)),
        files=list(files),
    )


def entry(root, active, names, current, *, result=None, cfg=None, paper=None):
    if cfg is None:
        cfg = data(root / "config.json")
    out = root / "report"
    if result is None:
        result = data(out / "results.json")
    if paper is None:
        paper = selection(root, result)
    rows = result.get("rows")
    paired = _paired_scores(result, rows, paper, cfg)
    if not paired:
        rows = []
    files = _report_files(root, names)
    status = _status(root, active, paired and "index.html" in files)
    item = _metadata(root, paper, cfg, result, rows, status, files)
    item["different"] = any(
        r.get("task") in current and r[arm].get("verifier") != current[r["task"]]
        for r in rows for arm in ARMS
    )
    complete = status in ("已完成", "复判")
    summary = result["summary"] if complete else {}
    for arm in ARMS:
        item[arm] = summary[arm]["continuous"] if complete else None
    totals = [summary.get(arm, {}).get("total") for arm in ARMS]
    item["tokens"] = (
        sum(totals) if all(type(v) is int and v >= 0 for v in totals) else None
    )
    return item, files


def scan(bases, active, names):
    items, routes, skipped = [], {}, 0
    current = {
        f.parent.parent.name: hashlib.sha256(f.read_bytes()).hexdigest()
        for f in (Path(__file__).resolve().parents[1] / "source").glob(
            "*/verifier/test_outputs.py"
        )
    }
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
                if (
                    not root.is_dir()
                    or root.resolve() != root
                    or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", root.name)
                ):
                    continue
                if not (root.name.startswith("web-") or (root / "config.json").is_file()
                        or (root / "report/results.json").is_file()):
                    continue
                item, files = entry(root, active, names, current)
                routes[item["id"]] = files
                items.append(item)
            except (
                OSError,
                ValueError,
                RuntimeError,
                KeyError,
                AttributeError,
                IndexError,
                TypeError,
            ):
                skipped += 1
    items.sort(key=lambda row: (row["date"], row["status"] == "复判"), reverse=True)
    return dict(items=items, skipped=skipped), routes

def _valid_time(value):
    return type(value) in (int, float) and 0 <= value < 2**63


def finished_progress(result, expected, tokens):
    """Completed reports can outlive task directories and parallel traces."""
    summary = result.get("summary", {})
    elapsed = next((summary[k] for k in ("with_grading", "wall")
                    if _valid_time(summary.get(k))), None)
    return dict(
        completed_answers=expected,
        spent_tokens=tokens,
        elapsed_seconds=round(elapsed, 1) if elapsed is not None else None,
        estimated_remaining_seconds=None,
        in_progress=[],
    )


def _answer(rec, arm, task, provider):
    if rec.get("arm", arm) != arm or rec.get("k", task) != task:
        return False
    if not successful_answer(rec, allow_missing_exit=True):
        return False
    # Legacy files can have a total without per-turn records.
    if "usage" in rec:
        try:
            token_metrics(rec, provider == "agy", gemini=provider == "gemini")
        except ValueError:
            return False
    return True


def answer_progress(root, cfg, paper, expected):
    chosen = paper.get("chosen")
    tasks = set(chosen) if task_list(chosen) else None
    invalid_selection = "chosen" in paper and tasks is None

    def selected(name):
        if tasks is not None:
            return name in tasks
        # Native clients create probe traces before the paper is staged.
        return not re.fullmatch(r"probe-[a-f0-9]{10}", name)

    done = spent = 0
    durations, starts, pending = [], [], []
    for arm in ("on", "off"):
        ended = set()
        for path in (root / "runs" / arm).glob("*.json"):
            if not selected(path.stem):
                continue
            rec = data(path)
            if not _answer(rec, arm, path.stem, cfg.get("provider")):
                if type(rec.get("exit_code")) is int and rec["exit_code"] != 0:
                    ended.add(path.stem)
                continue
            ended.add(path.stem)
            # Keep pending traces visible, but never count unidentifiable answers.
            if invalid_selection:
                continue
            done += 1
            spent += rec["total"]
            if _valid_time(rec.get("seconds")):
                durations.append(rec["seconds"])
            if _valid_time(rec.get("start")):
                starts.append(rec["start"])
        for path in sorted((root / "trace" / arm).glob("*.jsonl")):
            if selected(path.stem) and path.stem not in ended and path.is_file():
                pending.append(f"{arm}/{path.stem}")
    if not starts:
        try:
            starts.append((root / "config.json").stat().st_mtime)
        except OSError:
            pass
    workers = cfg.get("workers")
    if type(workers) is not int or workers <= 0:
        workers = 5
    remaining = None
    if expected and durations and done < expected:
        remaining = round(
            sum(durations) / len(durations) * (expected - done) / workers, 1
        )
    return dict(
        completed_answers=done,
        spent_tokens=spent,
        elapsed_seconds=round(max(0.0, time.time() - min(starts)), 1)
        if starts
        else None,
        estimated_remaining_seconds=remaining,
        in_progress=pending,
    )
