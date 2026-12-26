"""Codex CLI native runner, per-arm inventory isolation, and session evidence."""

import json
import os
import subprocess as sp
import time
from collections import Counter
from pathlib import Path

import bench
from local_io import read_json as read, write_json as save
import platform_utils
from skill_evidence import PluginFallback, command_failed, file_hash, frozen_paths, inspect_session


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


def stage(root):
    """Freeze the prompt-visible inventory before either model probe."""
    for arm in ("on", "off"):
        (root / arm).mkdir(exist_ok=True)
        sp.run(["git", "init", "-q"], cwd=root / arm, check=True)
    common = ["-c", "skills.max_context_tokens=10000"]
    # Never accept a smaller shared fallback after seeing a fuller inventory.
    seen = Counter()
    reason = ""
    for delay in (0, 1, 3):
        if delay:
            print(f"Codex preflight: {reason}. Retrying both groups in {delay}s", flush=True)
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
        if expected == actual == seen and not enabled and skills:
            wanted = bench.visible_paths(skills)
            break
        reason = ("Codex control still has enabled skills" if enabled
                  else "Codex plugin inventory changed or empty")
        reason += f" (on={len(skills)}, off={len(control)}, enabled={enabled}, seen={seen.total()})"
    else:
        raise ValueError(f"{reason} after 3 attempts")
    save(root / "flags.json", flags)
    save(
        root / "catalog.json",
        [
            {"path": str(f), "sha256": file_hash(f)}
            for f in sorted(wanted)
        ],
    )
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
        *([] if resolved_effort == "default" else ["-c", 'model_reasoning_effort="' + resolved_effort + '"']),
        *flags,
        "-",
    ]


def confirm_plugins(root, flags):
    """Wait for the frozen inventory to return, without starting a model turn."""
    expected = frozen_paths(root)
    for delay in (1, 3, 6):
        time.sleep(delay)
        try:
            skills = bench.list_skills(root / "on", flags)
        except bench.InventoryPending:
            continue
        if bench.visible_paths(skills) == expected:
            return
    raise ValueError("Skill inventory mismatch: remote plugins did not recover")


def runtime_probes(root, model=None, effort=None):
    # Verify the actual CLI sessions, not only debug prompt-input.
    for arm, flags in read(root / "flags.json").items():
        for attempt in range(2):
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
        save(root / "evidence" / ("probe" + arm + ".json"), evidence)


def solve(root, k, arm, model=None, effort=None):
    rejected = root / "rejected" / arm / k
    if rejected.exists():
        raise ValueError("Incomplete previous retry. Preserve it and use a new id.")
    return _attempt(root, k, arm, rejected, model=model, effort=effort)


def trial_events(path):
    """Keep accounting and command evidence. Full outputs remain in the original trace."""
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
                fields = {key: item[key] for key in ("type", "command", "exit_code") if key in item}
                if item.get("type") == "command_execution" and command_failed(item):
                    fields["failed"] = True
                if item.get("message"):
                    fields["message"] = item["message"][:250]
                events.append({"type": kind, "item": fields})
    return events


def _attempt(root, k, arm, rejected, model=None, effort=None):
    resolved_model = MODEL if model is None else model
    resolved_effort = EFFORT if effort is None else effort
    work = root / arm / k
    flags = read(root / "flags.json")[arm]
    pre = read(root / "preflight" / arm / (k + ".json"))
    cmd = command(flags, model=resolved_model, effort=resolved_effort)
    _py, env = env_for(root, work)
    log = root / "trace" / arm
    log.mkdir(exist_ok=True, parents=True)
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
    end = time.time()
    events = trial_events(log / (k + ".jsonl"))
    usages = [
        x["usage"] for x in events if x["type"] == "turn.completed" and x.get("usage")
    ]
    items = [x["item"] for x in events if x["type"] == "item.completed"]
    try:
        evidence = inspect_session(root, arm, events)
    except PluginFallback as exc:
        if rejected is None or arm != "on" or code or not usages:
            raise
        from pilot30 import prepare_work

        rejected.mkdir(parents=True)
        wasted = sum(u["input_tokens"] + u["output_tokens"] for u in usages)
        save(rejected / "attempt.json", dict(
            thread=events[0]["thread_id"], reason=str(exc), usage=usages,
            total=wasted, seconds=round(end - started, 2),
        ))
        print(f"Plugin fallback {k} {arm}, excluded {wasted} tokens", flush=True)
        confirm_plugins(root, flags)
        work.rename(rejected / "work")
        for suffix in (".stderr", ".jsonl"):
            (log / (k + suffix)).rename(rejected / (k + suffix))
        prepare_work(root, arm, k)
        return _attempt(root, k, arm, None, model=resolved_model, effort=resolved_effort)
    save(root / "evidence" / arm / (k + ".json"), evidence)
    steps = [x for x in items if x["type"] == "command_execution"]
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
        "commands": len(steps),
        "errors": [x.get("message", "")[:250] for x in items if x["type"] == "error"],
        "total": sum(u["input_tokens"] + u["output_tokens"] for u in usages)
        if usages
        else None,
    }
    save(root / "runs" / arm / (k + ".json"), result)
    print(
        f"done {k} {arm} {result['seconds']} {result['total']} {len(steps)} {len(reads)}\n",
        end="",
        flush=True,
    )
    return result
