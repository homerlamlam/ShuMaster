"""Native Codex execution, per-arm configuration and session evidence."""

import hashlib
import json
import os
import shutil
import subprocess as sp
import time
from pathlib import Path

import bench
from skill_evidence import inspect_session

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


def stage(root, desktop=None):
    """Project-scoped copies of Desktop-only skill directories; no auth/config changes."""
    for arm in ("on", "off"):
        (root / arm).mkdir(exist_ok=True)
        sp.run(["git", "init", "-q"], cwd=root / arm, check=True)
    personal = bench.catalog(root / "off")
    plugins = Path.home() / ".codex/plugins/cache/openai-curated-remote"
    extra = [(plugins / name).resolve() for name in read(desktop)] if desktop else []
    if any(
        not f.is_relative_to(plugins.resolve())
        or not f.is_file()
        or f.name != "SKILL.md"
        for f in extra
    ):
        raise ValueError("Desktop snapshot changed. Provide a matching manifest.")
    old = [
        f
        for f in personal
        if f.parent.name == "visualize"
        and any(x.parent.name == "visualize" for x in extra)
    ]
    wanted = set(personal) - set(old)
    for f in extra:
        dest = root / "on/.agents/skills" / (f.parents[3].name + "-" + f.parent.name)
        if not dest.exists():
            shutil.copytree(
                f.parent, dest, ignore=shutil.ignore_patterns("starter-plugin")
            )
        wanted.add(dest / "SKILL.md")
    flags = {
        arm: bench.override([*paths, *extra])
        + ["-c", "skills.max_context_tokens=10000"]
        for arm, paths in (("on", old), ("off", sorted(personal)))
    }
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


def runtime_probes(root):
    # Verify the actual CLI sessions, not only debug prompt-input.
    for arm, flags in read(root / "flags.json").items():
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
        evidence = inspect_session(root, arm, events)
        save(root / "evidence" / ("probe" + arm + ".json"), evidence)


def solve(root, k, arm):
    work = root / arm / k
    flags = read(root / "flags.json")[arm]
    pre = read(root / "preflight" / arm / (k + ".json"))
    cmd = command(flags)
    _py, env = env_for(root, work)
    log = root / "trace" / arm
    log.mkdir(exist_ok=True, parents=True)
    started = time.time()
    print("start", k, arm, flush=True)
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
    evidence = inspect_session(root, arm, events)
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
        "done",
        k,
        arm,
        result["seconds"],
        result["total"],
        len(steps),
        len(reads),
        flush=True,
    )
    return result
