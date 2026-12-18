"""Native Codex execution, per-arm configuration and session evidence."""

import hashlib
import json
import os
import shutil
import subprocess as sp
import time
from pathlib import Path

import bench
from skill_evidence import PluginFallback, frozen_paths, inspect_session

def read(p):
    return json.loads(p.read_bytes())


def save(p, obj):
    p.parent.mkdir(exist_ok=True, parents=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), "utf8")


def env_for(root, work):
    py = root / "env/Scripts/python.exe"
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
    skills = bench.list_skills(root / "on", common)
    wanted = bench.visible_paths(skills)
    flags = {"on": common, "off": common + bench.override(skills)}
    expected = sorted((s["path"], s["name"]) for s in skills)
    for delay in (0, 1, 3):
        if delay:
            time.sleep(delay)
        control = bench.list_skills(root / "off", flags["off"])
        if any(item["enabled"] for item in control):
            raise ValueError("Codex control still has enabled skills")
        if sorted((s["path"], s["name"]) for s in control) == expected:
            break
    else:
        raise ValueError("Codex plugin inventory changed between groups")
    save(root / "flags.json", flags)
    save(
        root / "catalog.json",
        [
            {"path": str(f), "sha256": hashlib.sha256(f.read_bytes()).hexdigest()}
            for f in sorted(wanted)
        ],
    )
    return wanted


MODEL = "gpt-6.3-astra"
EFFORT = "medium"


def command(flags):
    return [
        shutil.which("codex"),
        "exec",
        "--skip-git-repo-check",
        "--sandbox",
        "workspace-write",
        "--json",
        *([] if MODEL=="default" else ["-m",MODEL]),
        *([] if EFFORT=="default" else ["-c",'model_reasoning_effort="'+EFFORT+'"']),
        *flags,
        "-",
    ]


def confirm_plugins(root, flags):
    """Wait for the frozen inventory to return, without starting a model turn."""
    expected = frozen_paths(root)
    for delay in (1, 3, 6):
        time.sleep(delay)
        skills = bench.list_skills(root / "on", flags)
        if bench.visible_paths(skills) == expected:
            return
    raise ValueError("Skill inventory mismatch: remote plugins did not recover")


def runtime_probes(root):
    # Verify the actual CLI sessions, not only debug prompt-input.
    for arm, flags in read(root / "flags.json").items():
        for attempt in range(2):
            run = sp.run(
                command(flags),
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


def solve(root, k, arm):
    rejected = root / "rejected" / arm / k
    if rejected.exists():
        raise ValueError("Incomplete previous retry. Preserve it and use a new id.")
    return _attempt(root, k, arm, rejected)


def _attempt(root, k, arm, rejected):
    work = root / arm / k
    flags = read(root / "flags.json")[arm]
    pre = read(root / "preflight" / arm / (k + ".json"))
    cmd = command(flags)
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
    events = [
        json.loads(s)
        for s in (log / (k + ".jsonl")).read_text("utf8", errors="replace").splitlines()
        if s.startswith("{") and s.endswith("}")
    ]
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
        return _attempt(root, k, arm, None)
    save(root / "evidence" / arm / (k + ".json"), evidence)
    steps = [x for x in items if x["type"] == "command_execution"]
    reads = evidence["read_paths"]
    result = {
        "k": k,
        "arm": arm,
        "model": MODEL,
        "effort": EFFORT,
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
