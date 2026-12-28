"""Validate existing paired work and isolate only explicitly requested retries."""

import hashlib
import time
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import grade30
import pilot30
from local_io import file_hash, read_json
from trial_records import check_skill_arm, checked_session, require
from trial_work import check_inputs, check_stop, install_work


def _record(path):
    try:
        value = read_json(path)
    except (FileNotFoundError, ValueError) as exc:
        raise RuntimeError("Unreadable record: " + str(path)) from exc
    require(isinstance(value, dict), "Invalid record: " + path.name)
    return value


def _artifacts(root, arm, task):
    """The same files that block a normal resume must be kept on retry."""
    name = task + ".json"
    return {
        "run.json": root / "runs" / arm / name,
        "evidence.json": root / "evidence" / arm / name,
        "trace.jsonl": root / "trace" / arm / (task + ".jsonl"),
        "trace.stderr": root / "trace" / arm / (task + ".stderr"),
        "rejected": root / "rejected" / arm / task,
        "grading-work": root / "verify" / arm / "work" / task,
        "checks": root / "verify" / arm / "checks" / task,
        "work": root / arm / task,
    }


def _check_trial(root, cfg, arm, task, pre):
    files = _artifacts(root, arm, task)
    if files["run.json"].is_file():
        thread = checked_session(
            _record(files["run.json"]),
            _record(files["evidence.json"]),
            cfg,
            arm,
            task,
            pre["prompt_hash"],
            before_probes=True,
        )
        # A completed answer need not be regenerated if a checked grade survives.
        if files["checks"].exists() or not files["work"].is_dir():
            cached = grade30.has_cached_grade(root, arm, task)
            require(
                cached or files["work"].is_dir(),
                f"Missing answer and grade: {arm} {task}",
            )
        return thread
    work = files.pop("work")
    require(
        work.is_dir() and not any(path.exists() for path in files.values()),
        f"Incomplete previous trial: {arm} {task}. Preserve it and use a new id.",
    )
    # Only unstarted work must still equal the initial input snapshot.
    check_inputs(work, pre["inputs"], arm, task)
    return None


def check_resume(root, form, *, allow_partial=False):
    """Check the whole experiment before any probes. Return retryable arms only."""
    ready = root / "ready.json"
    require(
        ready.is_file() and read_json(ready) is True, "Incomplete setup. Use a new id."
    )
    require(file_hash(root / "frozen.json") == file_hash(form), "Form changed")
    cfg = _record(root / "config.json")
    for arm in ("off", "on"):
        check_skill_arm(cfg, arm, cfg["inventory"][arm], cfg["counts"][arm])
    sessions = set()
    failed = []
    for task in read_json(form)["chosen"]:
        prompts = set()
        inputs = None
        for arm in ("on", "off"):
            pre = _record(root / "preflight" / arm / (task + ".json"))
            require(
                isinstance(pre.get("inputs"), dict),
                f"Missing input snapshot: {arm} {task}. "
                "Use the original project version.",
            )
            if inputs is not None:
                require(inputs == pre["inputs"], "Unequal initial inputs: " + task)
            inputs = pre["inputs"]
            require(
                type(pre.get("count")) is int and pre["count"] == cfg["counts"][arm],
                f"Skill count changed: {arm} {task}",
            )
            require(isinstance(pre.get("prompt"), str), f"Missing prompt: {arm} {task}")
            digest = hashlib.sha256(pre["prompt"].encode()).hexdigest()
            require(digest == pre.get("prompt_hash"), f"Prompt changed: {arm} {task}")
            prompts.add(digest)
            try:
                thread = _check_trial(root, cfg, arm, task, pre)
            except RuntimeError:
                if not allow_partial:
                    raise
                failed.append((arm, task, inputs))
                continue
            if thread is not None:
                require(thread not in sessions, f"Repeated session: {arm} {task}")
                sessions.add(thread)
        require(len(prompts) == 1, "Unequal prompts: " + task)
    return failed


def isolate_failed_trials(root, form):
    """Prepare the entire retry batch before moving any previous work."""
    check_stop(root)
    failed = check_resume(root, form, allow_partial=True)
    if not failed:
        return []
    stamp = time.strftime("%Y%m%d-%H%M%S") + "-" + str(time.time_ns())
    archive = root / "rejected" / ("retry-" + stamp)
    with ExitStack() as locks, TemporaryDirectory(dir=root) as tmp:
        prepared = {}
        for arm, task, inputs in failed:
            check_stop(root)
            locks.enter_context(grade30.grade_lock(root, arm, task))
            stage = Path(tmp) / f"{arm}-{task}"
            pilot30.prepare_work(root, arm, task, destination=stage)
            check_inputs(stage, inputs, arm, task)
            prepared[arm, task] = stage
        # Only new inputs ever live under tmp. On a rename failure or stop,
        # undo installs and restore archived originals in reverse order.
        with ExitStack() as rollback:
            for (arm, task), stage in prepared.items():
                check_stop(root)
                install_work(
                    stage, _artifacts(root, arm, task), archive / arm / task, rollback
                )
            check_stop(root)
            rollback.pop_all()
    return list(prepared)
