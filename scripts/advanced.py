"""Codex CLI native runner, per-arm inventory isolation, and session evidence."""

import json
import os
import subprocess as sp
import time
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import bench
import platform_utils
import skill_choice
from local_io import read_json as read
from local_io import write_json as save
from skill_evidence import (
    PluginFallback,
    command_failed,
    file_hash,
    frozen_catalog,
    inspect_session,
)
from trial_work import check_inputs, check_stop, install_work, prepare_work


def env_for(root, work):
    py = platform_utils.venv_python(
        platform_utils.resolve_venv(root, Path(__file__).resolve().parents[1], "env")
    )
    env = {
        **os.environ,
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": str(work / "src" if (work / "src/_pytest").exists() else work),
        "PATH": str(py.parent) + os.pathsep + os.environ["PATH"],
    }
    return py, env


def stage(root, skill="", *, resume=False):
    """Freeze the prompt-visible inventory before either model probe."""
    if not resume:
        for arm in ("on", "off"):
            (root / arm).mkdir(exist_ok=True)
            sp.run(["git", "init", "-q"], cwd=root / arm, check=True)
    common = ["-c", "skills.max_context_tokens=10000"]
    # Never accept a smaller shared fallback after seeing a fuller inventory.
    seen = Counter()
    reason = ""
    targets = {}
    for delay in (0, 1, 3):
        if delay:
            print(
                f"Codex preflight: {reason}. Retrying both groups in {delay}s",
                flush=True,
            )
            time.sleep(delay)
        try:
            skills = bench.list_skills(root / "on", common)
            expected = Counter((s["path"], s["name"]) for s in skills)
            seen |= expected
            flags = {"on": common, "off": common + bench.override(skills)}
            control = bench.list_skills(root / "off", flags["off"])
        except bench.InventoryPending as exc:
            reason = str(exc)
            continue
        actual = Counter((s["path"], s["name"]) for s in control)
        seen |= actual
        enabled = sum(s["enabled"] for s in control)
        if expected != actual or expected != seen or enabled or not skills:
            reason = ("Codex control still has enabled skills" if enabled
                      else "Codex plugin inventory changed or empty")
            reason += (
                f" (on={len(skills)}, off={len(control)}, "
                f"enabled={enabled}, seen={seen.total()})"
            )
            continue
        if skill:
            requested = skill_choice.group(skill)
            chosen = [bench.select_skill(skills, n) for n in requested]
            targets = {Path(t["path"]): t for t in chosen}
            if len(targets) != len(requested):
                raise ValueError("Repeated Codex Skill through different aliases")
            flags["on"] = common + bench.override(
                s for s in skills if Path(s["path"]) not in targets
            )
            try:
                skills = bench.list_skills(root / "on", flags["on"])
            except bench.InventoryPending as exc:
                reason = str(exc)
                continue
            filtered = Counter((s["path"], s["name"]) for s in skills)
            seen |= filtered
            if filtered != expected or not bench.only_target(skills, chosen):
                reason = "Codex did not isolate the selected skill"
                continue
        wanted = bench.visible_paths(skills)
        break
    else:
        raise ValueError(f"{reason} after 3 attempts")
    catalog = [{"path": str(f), "sha256": file_hash(f)} for f in sorted(wanted)]
    for row in catalog:
        row.update(targets.get(Path(row["path"]), {}))
    if resume:
        if read(root / "flags.json") != flags or read(root / "catalog.json") != catalog:
            raise ValueError("Codex skills or flags changed. Use a new id.")
        return wanted
    save(root / "flags.json", flags)
    save(root / "catalog.json", catalog)
    return wanted


MODEL = "gpt-6.3-astra"
EFFORT = "medium"


def command(flags, model=None, effort=None):
    resolved_model = MODEL if model is None else model
    resolved_effort = EFFORT if effort is None else effort
    return [
        platform_utils.client_path("codex"),
        "exec",
        "--skip-git-repo-check",
        "--sandbox",
        "workspace-write",
        "--json",
        *([] if resolved_model == "default" else ["-m", resolved_model]),
        *(
            []
            if resolved_effort == "default"
            else ["-c", 'model_reasoning_effort="' + resolved_effort + '"']
        ),
        *flags,
        "-",
    ]


def confirm_plugins(root, flags):
    """Wait for the frozen inventory to return, without starting a model turn."""
    expected, target = frozen_catalog(root)
    for delay in (1, 3, 6):
        time.sleep(delay)
        try:
            skills = bench.list_skills(root / "on", flags)
        except bench.InventoryPending:
            continue
        if target and not bench.only_target(skills, target):
            continue
        if bench.visible_paths(skills) == expected:
            return
    raise ValueError("Skill inventory mismatch: remote plugins did not recover")


def runtime_probes(root, model=None, effort=None):
    """Return both inventories. The caller publishes only after checking the pair."""
    groups = read(root / "flags.json")
    if not isinstance(groups, dict) or groups.keys() != {"on", "off"} or not all(
        isinstance(flags, list) and all(isinstance(flag, str) for flag in flags)
        for flags in groups.values()
    ):
        raise ValueError("Incomplete Codex probe flags")
    inventories = {}
    for arm, flags in groups.items():
        for attempt in range(2):
            check_stop(root)
            run = sp.run(
                command(flags, model=model, effort=effort),
                cwd=root / arm,
                input=b"Reply only OK without tools.",
                capture_output=True,
                timeout=100,
                check=True,
            )
            events = [json.loads(line) for line in run.stdout.splitlines()]
            if events[-1]["type"] != "turn.completed":
                raise ValueError("Probe failed")
            try:
                evidence = inspect_session(root, arm, events)
                break
            except PluginFallback:
                if attempt or arm != "on":
                    raise
                save(root / "rejected" / (events[0]["thread_id"] + ".json"), events)
                confirm_plugins(root, flags)
        inventories[arm] = evidence
    return inventories


def solve(root, k, arm, model=None, effort=None):
    rejected = root / "rejected" / arm / k
    if rejected.exists():
        raise ValueError("Incomplete previous retry. Preserve it and use a new id.")
    return _attempt(root, k, arm, rejected, model=model, effort=effort)


def trial_events(path):
    """Keep accounting and command evidence. Full outputs remain in the original
    trace."""
    events = []
    with path.open(encoding="utf-8-sig", errors="replace") as stream:
        for line in stream:
            if not line.startswith("{") or not line.rstrip().endswith("}"):
                continue
            event = json.loads(line)
            kind = event["type"]
            if not events:
                events.append({"type": kind, "thread_id": event.get("thread_id")})
            elif kind == "turn.completed":
                events.append({"type": kind, "usage": event.get("usage")})
            elif kind == "item.completed":
                item = event["item"]
                fields = {
                    key: item[key]
                    for key in ("type", "command", "exit_code")
                    if key in item
                }
                if item.get("type") == "command_execution" and command_failed(item):
                    fields["failed"] = True
                if item.get("message"):
                    fields["message"] = item["message"][:250]
                events.append({"type": kind, "item": fields})
    return events


def _run_trial(root, arm, k, cmd, pre, log):
    work = root / arm / k
    _py, env = env_for(root, work)
    log.mkdir(exist_ok=True, parents=True)
    check_stop(root)
    started = time.time()
    print(f"start {k} {arm}\n", end="", flush=True)
    with (
        (log / (k + ".jsonl")).open("xb") as out,
        (log / (k + ".stderr")).open("xb") as err,
    ):
        try:
            code = sp.run(
                cmd,
                cwd=work,
                env=env,
                input=pre["prompt"].encode(),
                stdout=out,
                stderr=err,
                timeout=pre.get("limit",600),
                check=False,
            ).returncode
        except sp.TimeoutExpired:
            code = -1
    return code, started, time.time()


def _prepare_retry(root, arm, k, flags, expected, log, rejected):
    """Keep the first attempt intact until both plugins and inputs match."""
    check_stop(root)
    confirm_plugins(root, flags)
    check_stop(root)
    with TemporaryDirectory(dir=root) as tmp, ExitStack() as rollback:
        stage = Path(tmp) / "work"
        prepare_work(root, arm, k, destination=stage)
        check_inputs(stage, expected, arm, k)
        files = {
            "work": root / arm / k,
            k + ".stderr": log / (k + ".stderr"),
            k + ".jsonl": log / (k + ".jsonl"),
        }
        install_work(stage, files, rejected, rollback)
        check_stop(root)
        rollback.pop_all()


def _attempt(root, k, arm, rejected, model=None, effort=None):
    resolved_model = MODEL if model is None else model
    resolved_effort = EFFORT if effort is None else effort
    flags = read(root / "flags.json")[arm]
    pre = read(root / "preflight" / arm / (k + ".json"))
    cmd = command(flags, model=resolved_model, effort=resolved_effort)
    log = root / "trace" / arm
    code, started, end = _run_trial(root, arm, k, cmd, pre, log)
    events = trial_events(log / (k + ".jsonl"))
    usages = [
        x["usage"] for x in events if x["type"] == "turn.completed" and x.get("usage")
    ]
    total = (
        sum(u["input_tokens"] + u["output_tokens"] for u in usages) if usages else None
    )
    try:
        evidence = inspect_session(root, arm, events)
    except PluginFallback as exc:
        if rejected is None or arm != "on" or code or not usages:
            raise
        rejected.mkdir(parents=True)
        save(
            rejected / "attempt.json",
            dict(
                thread=events[0]["thread_id"],
                reason=str(exc),
                usage=usages,
                total=total,
                seconds=round(end - started, 2),
            ),
        )
        print(f"Plugin fallback {k} {arm}, excluded {total} tokens", flush=True)
        _prepare_retry(root, arm, k, flags, pre.get("inputs"), log, rejected)
        return _attempt(
            root, k, arm, None, model=resolved_model, effort=resolved_effort
        )
    save(root / "evidence" / arm / (k + ".json"), evidence)
    items = [x["item"] for x in events if x["type"] == "item.completed"]
    commands = sum(x["type"] == "command_execution" for x in items)
    reads = evidence["read_paths"]
    result = {
        "k": k,
        "arm": arm,
        "model": resolved_model,
        "effort": resolved_effort,
        "skill_count": pre["count"],
        "injected": evidence["injected"],
        "read_paths": evidence["read_paths"],
        "prompt_hash": pre["prompt_hash"],
        "start": started,
        "end": end,
        "seconds": round(end - started, 2),
        "exit_code": code,
        "usage": usages,
        "commands": commands,
        "errors": [x.get("message", "")[:250] for x in items if x["type"] == "error"],
        "total": total,
    }
    save(root / "runs" / arm / (k + ".json"), result)
    print(
        f"done {k} {arm} {result['seconds']} {result['total']} "
        f"{commands} {len(reads)}\n",
        end="",
        flush=True,
    )
    return result
