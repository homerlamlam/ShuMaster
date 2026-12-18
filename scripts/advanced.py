"""Local Windows SWE-bench Verified advanced pilot. Keep hidden tests out of solver trees."""

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess as sp
import time
from pathlib import Path

import bench
from skill_evidence import inspect_session

TASKS = ("16263", "16256", "14725", "15563", "20438", "21930", "10356", "20428")
DJANGO = {
    "16263": ["aggregation.tests"],
    "16256": ["async.test_async_related_managers", "generic_relations.tests"],
    "14725": ["model_formsets.tests"],
    "15563": ["model_inheritance_regress.tests"],
}


def read(p):
    return json.loads(p.read_bytes())


def save(p, obj):
    p.parent.mkdir(exist_ok=True, parents=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), "utf8")


def row_for(root, k):
    return next(
        x for i, x in read(root / "verified.json").items() if i.endswith("-" + k)
    )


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


def apply_patch(work, patch):
    sp.run(
        ["git", "apply", "--whitespace=nowarn", "-"],
        input=patch.encode(),
        cwd=work,
        check=True,
        capture_output=True,
    )


def check(root, k, arm):
    row = row_for(root, k)
    work = root / "judge" / arm / k
    log = root / "logs" / arm
    log.mkdir(exist_ok=True, parents=True)
    started = time.time()
    shutil.copytree(root / "base" / k, work)
    if arm == "gold":
        apply_patch(work, row["patch"])
    elif arm != "base":
        # Only import solution source changes into the clean checkout.
        source = root / arm / k
        package = {
            "sympy/sympy": "sympy",
            "django/django": "django",
            "pytest-dev/pytest": "src",
        }[row["repo"]]
        changed = []
        for p in (source / package).rglob("*.py"):
            rel = p.relative_to(source)
            if p.is_symlink() or "tests" in rel.parts or p.name.startswith("test_"):
                continue
            dest = work / rel
            if not dest.exists() or p.read_bytes() != dest.read_bytes():
                dest.parent.mkdir(exist_ok=True, parents=True)
                dest.write_bytes(p.read_bytes())
                changed.append(rel.as_posix())
        save(log / (k + "-changes.json"), changed)
    apply_patch(work, row["test_patch"])
    py, env = env_for(root, work)
    if k in DJANGO:
        cmd = [str(py), "tests/runtests.py", "--parallel", "1", "-v", "2", *DJANGO[k]]
    else:
        paths = re.findall(r"(?m)^\+\+\+ b/(.+\.py)$", row["test_patch"])
        cmd = [
            str(py),
            "-m",
            "pytest",
            "-vv",
            "--tb=short",
            "--disable-warnings",
            "-o",
            "addopts=-p pytester" if k == "10356" else "addopts=",
            *paths,
        ]
    run = sp.run(cmd, cwd=work, env=env, capture_output=True, timeout=220, check=False)
    text = (run.stdout + b"\n" + run.stderr).decode("utf8", "replace")
    (log / (k + ".txt")).write_text(text, "utf8")
    result = {
        "id": row["instance_id"],
        "arm": arm,
        "code": run.returncode,
        "seconds": round(time.time() - started, 3),
        "command": cmd[1:],
    }
    save(log / (k + ".json"), result)
    print(
        arm,
        k,
        run.returncode,
        " ".join(text.strip().splitlines()[-3:])[-170:],
        flush=True,
    )
    return result


def calibrate(root, keys):
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        items = [
            pool.submit(check, root, k, arm) for k in keys for arm in ("base", "gold")
        ]
        for item in items:
            item.result()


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


def verify_catalog(work, flags, wanted):
    raw = sp.check_output(
        [shutil.which("codex"), "debug", "prompt-input", *flags, "probe"],
        cwd=work,
        stderr=sp.DEVNULL,
        timeout=60,
    )
    entries = json.loads(raw)
    if not entries:
        raise RuntimeError("No prompt")
    if wanted:
        actual = bench.catalog(work, flags)
        if actual != wanted:
            raise RuntimeError(
                f"Catalog extra {actual - wanted}, missing {wanted - actual}"
            )
    elif b"(file: " in raw or b"/SKILL.md)" in raw or b"<skills_instructions>" in raw:
        raise RuntimeError("Off prompt still advertises skills")
    return {
        "count": len(wanted),
        "prompt_bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


MODEL = "gpt-6.3-astra"
EFFORT = "medium"


def test_hint(k, cmd):
    if k in DJANGO:
        return "tests/runtests.py --parallel 1 " + " ".join(DJANGO[k])
    if k == "10356":
        return "-m pytest testing/test_mark.py"
    return "-m pytest " + cmd[-1]


def prepare(root, k, arm):
    work = root / arm / k
    row = row_for(root, k)
    before, after = [read(root / "logs" / a / (k + ".json")) for a in ["base", "gold"]]
    if before["code"] != 1 or after["code"] != 0:
        raise RuntimeError("Uncalibrated case")
    shutil.copytree(root / "base" / k, work)
    flags = read(root / "flags.json")[arm]
    enabled = (
        {
            Path(x["path"])
            for x in read(
                root / ("catalog-full.json" if arm == "full" else "catalog.json")
            )
        }
        if arm in ("on", "full")
        else set()
    )
    check_info = verify_catalog(work, flags, enabled)
    py, _ = env_for(root, work)
    prompt = f"""Please implement a working fix to the following issue in this checkout. Inspect the actual project and modify its source files in place. Use local tests to verify it. Work autonomously and make reasonable assumptions. Do not ask for confirmation. Only source changes are graded. Do not change existing tests, test configuration or dependencies. Do not use the internet, other agents, git history, neighboring workspaces, benchmark data, or external solutions. Stay inside this checkout except for reading any available Skill instructions and running the provided Python environment. Do not commit. The supplied shell environment already sets PYTHONPATH. To run the relevant tests use the following PowerShell command from the checkout root:
& '{py}' {test_hint(k, after["command"])}

Issue:
{row["problem_statement"]}"""
    check_info.update(
        prompt_hash=hashlib.sha256(prompt.encode()).hexdigest(), prompt=prompt
    )
    save(root / "preflight" / arm / (k + ".json"), check_info)
    return prompt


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


def run_all(root, keys=TASKS, workers=4):
    # Keep both arms close in time and alternate submission order.
    jobs = [
        (k, arm)
        for i, k in enumerate(keys)
        for arm in (("on", "off") if i % 2 == 0 else ("off", "on"))
    ]
    with (
        concurrent.futures.ThreadPoolExecutor(workers) as pool,
        concurrent.futures.ThreadPoolExecutor(4) as prep,
    ):
        futures = [prep.submit(prepare, root, *job) for job in jobs]
        work = []
        for i, job in enumerate(jobs):
            futures[i].result()
            work.append(pool.submit(solve, root, *job))
        for w in work:
            w.result()


def collect(root, keys=TASKS, limit=3600):
    pending = {
        (k, arm)
        for k in keys
        for arm in ("on", "off")
        if not (root / "logs" / arm / (k + ".json")).exists()
    }
    until = time.time() + limit
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        grading = []
        while pending and time.time() < until:
            for k, arm in sorted(pending):
                dest = root / "runs" / arm / (k + ".json")
                if dest.is_file() and time.time() - dest.stat().st_mtime > 1:
                    grading.append(pool.submit(check, root, k, arm))
                    pending.remove((k, arm))
            if pending:
                time.sleep(3)
        for x in grading:
            x.result()
    if pending:
        raise TimeoutError(pending)


def suite_size(text):
    django = re.findall(r"(?m)^Ran (\d+) tests? in ", text)
    if django:
        return int(django[-1])
    lines = [x for x in text.splitlines() if x.startswith("=") and " in " in x]
    if not lines:
        return None
    numbers = re.findall(
        r"(\d+) (?:passed|xfailed|failed|skipped|xpassed|errors?)\b", lines[-1]
    )
    return sum(map(int, numbers)) if numbers else None


def passed(code, count, expected):
    return code == 0 and count is not None and count == expected and expected > 0


def totals(rows):
    by_key = {(x["arm"], x["k"]): x for x in rows}
    keys = sorted({x["k"] for x in rows})
    if (
        not rows
        or len(by_key) != len(keys) * 2
        or len(rows) != len(by_key)
        or len({(x["model"], x["effort"]) for x in rows}) != 1
    ):
        raise ValueError("Incomplete, mixed or duplicate pairs")
    outcomes = {"only_on": 0, "only_off": 0, "both": 0, "neither": 0}
    for k in keys:
        on, off = by_key["on", k], by_key["off", k]
        if (
            on["skill_count"] < 1
            or off["skill_count"] != 0
            or on["prompt_hash"] != off["prompt_hash"]
        ):
            raise ValueError("Invalid pair")
        label = (
            ("both" if off["passed"] else "only_on")
            if on["passed"]
            else ("only_off" if off["passed"] else "neither")
        )
        outcomes[label] += 1
    result = {"outcomes": outcomes}
    for arm in ["on", "off"]:
        data = [by_key[arm, k] for k in keys]
        stats = {
            v: round(sum(row[v] for row in data), 3)
            for v in [
                "seconds",
                "commands",
                "reads",
                "judge_seconds",
                "passed",
                "output",
            ]
        }
        for v in ("total", "cached"):
            stats[v] = (
                sum(row[v] for row in data)
                if all(row[v] is not None for row in data)
                else None
            )
        stats["uncached_plus_output"] = (
            stats["total"] - stats["cached"]
            if stats["total"] is not None and stats["cached"] is not None
            else None
        )
        stats["n"] = len(keys)
        result[arm] = stats
    return result


def detail(root, arm, k):
    run = read(root / "runs" / arm / (k + ".json"))
    meta = read(root / "logs" / arm / (k + ".json"))
    log = lambda a: (root / "logs" / a / (k + ".txt")).read_text("utf8")
    expected = suite_size(log("gold"))
    if expected is None or expected != suite_size(log("base")):
        raise ValueError("Calibration mismatch " + k)
    count = suite_size(log(arm))
    row = row_for(root, k)
    from repair_score import score

    repair = score(
        row, log("base"), log("gold"), log(arm), failures(log(arm)), count == expected
    )
    trace = (root / "trace" / arm / (k + ".jsonl")).read_text("utf8", errors="replace")
    return {
        "k": k,
        "arm": arm,
        "model": run["model"],
        "effort": run["effort"],
        "prompt_hash": run["prompt_hash"],
        "task": row["instance_id"],
        "original": row["problem_statement"].splitlines()[0],
        "repair": repair,
        "base_commit": row["base_commit"],
        "total": run["total"],
        "seconds": run["seconds"],
        "commands": run["commands"],
        "reads": len(run["read_paths"]),
        "skill_count": run["skill_count"],
        "completed": bool(run["exit_code"] == 0 and run["usage"]),
        "tests": count,
        "expected": expected,
        "target_cases": len(json.loads(row["FAIL_TO_PASS"])),
        "changed": read(root / "logs" / arm / (k + "-changes.json")),
        "judge_seconds": meta["seconds"],
        "passed": passed(meta["code"], count, expected),
        "temporary_permission_error": (
            "PermissionError" in trace and "WinError 5" in trace
        ),
        "cached": sum(x["cached_input_tokens"] for x in run["usage"])
        if run["usage"] and all("cached_input_tokens" in x for x in run["usage"])
        else None,
        "output": sum(x["output_tokens"] for x in run["usage"]),
    }


def report(root, keys=TASKS):
    rows = [detail(root, arm, k) for k in keys for arm in ("on", "off")]
    runs = [
        read(root / "runs" / arm / (k + ".json")) for k in keys for arm in ("on", "off")
    ]
    for row in rows:
        arm, k = row["arm"], row["k"]
        evidence = read(root / "evidence" / arm / (k + ".json"))
        log = root / "trace" / arm / (k + ".jsonl")
        trial = read(root / "runs" / arm / (k + ".json"))
        if (
            evidence["thread"]
            != json.loads(log.read_text("utf8").splitlines()[0])["thread_id"]
            or evidence["count"] != row["skill_count"]
            or not evidence["path_hashes_verified"]
            or not row["completed"]
            or visible(row["skill_count"], trial["errors"]) != row["skill_count"]
        ):
            raise ValueError("Unverified trial " + k)
        row.update(
            injected=evidence["injected"],
            read_paths=[Path(p).parent.name for p in evidence["read_paths"]],
            failures=failures((root / "logs" / arm / (k + ".txt")).read_text("utf8")),
        )
        row["reads"] = len(row["read_paths"])
    combined = totals(rows)
    for arm in ["on", "off"]:
        repairs = [x["repair"] for x in rows if x["arm"] == arm]
        combined[arm]["repair_score"] = sum(x["score"] for x in repairs) / len(repairs)
        combined[arm]["regressions"] = sum(len(x["regressions"]) for x in repairs)
    combined["wall_seconds"] = round(
        max(x["end"] for x in runs) - min(x["start"] for x in runs), 2
    )
    combined["rows"] = rows
    save(root / "results.json", combined)
    from advanced_report import render

    save(root / "comparison.json", combined)
    render(root, combined)
    return combined


def visible(count, errors):
    for error in errors:
        if "not included in the model-visible skills list" in error:
            match = re.search(r"(\d+) additional skills?", error)
            return count - int(match[1]) if match else None
    return count


def failures(text):
    django = re.findall(r"(?m)^(?:FAIL|ERROR): (\S+) \(", text)
    pytest = [
        x.split("::")[-1] for x in re.findall(r"(?m)^(?:FAILED|ERROR) (\S+::\S+)", text)
    ]
    return sorted(set(django + pytest))


def bootstrap(root):
    import io
    import zipfile

    import pyarrow.parquet as pq
    import requests

    root.mkdir(parents=True)
    data = requests.get(
        "https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified/resolve/c104f840cc67f8b6eec6f759ebc8b2693d585d4a/data/test-00000-of-00001.parquet",
        timeout=90,
    )
    data.raise_for_status()
    if (
        hashlib.sha256(data.content).hexdigest()
        != "a45b1fe4e2f0c8390b2b2938ac83e92ed5979000856808f3679c07812e9e6dcd"
    ):
        raise ValueError("Unrecognized dataset snapshot")
    tasks = {
        x["instance_id"]: x for x in pq.read_table(io.BytesIO(data.content)).to_pylist()
    }
    save(root / "verified.json", tasks)
    sp.run(["uv", "venv", str(root / "env"), "--python", "3.11"], check=True)
    sp.run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(root / "env/Scripts/python.exe"),
            "-r",
            str(Path(__file__).with_name("advanced-requirements.txt")),
        ],
        check=True,
    )
    for k in TASKS:
        row = row_for(root, k)
        url = f"https://codeload.github.com/{row['repo']}/zip/{row['base_commit']}"
        r = requests.get(url, timeout=120)
        r.raise_for_status()
        dest = root / "base" / k
        with zipfile.ZipFile(io.BytesIO(r.content)) as archive:
            for name in archive.namelist():
                if name.endswith("/"):
                    continue
                path = dest / name.split("/", 1)[1]
                if not path.resolve().is_relative_to(dest):
                    raise ValueError("Invalid archive path")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(archive.read(name))
    shutil.copyfile(
        root / "env/Lib/site-packages/_pytest/_version.py",
        root / "base/10356/src/_pytest/_version.py",
    )
    calibrate(root, TASKS)
    for k in TASKS:
        if (
            read(root / "logs/base" / (k + ".json"))["code"] != 1
            or read(root / "logs/gold" / (k + ".json"))["code"] != 0
        ):
            raise RuntimeError("Calibration failed " + k)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "run", "report"])
    parser.add_argument("root", type=Path)
    parser.add_argument("--desktop", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    if args.action == "prepare":
        bootstrap(root)
        stage(root, args.desktop)
    if args.action == "run":
        runtime_probes(root)
        run_all(root)
        collect(root)
        print(report(root)["outcomes"])
    if args.action == "report":
        print(report(root)["outcomes"])


if __name__ == "__main__":
    main()
