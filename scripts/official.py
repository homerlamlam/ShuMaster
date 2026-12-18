"""Pinned SkillsBench v1.1 native Windows sample, not an official submission."""

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess as sp
import sys
import time
from pathlib import Path

import bench
import public_bank
from inventory import TOOLS
from retest import digest, load, save

REV = "55bfe693f2a19f6b2f29aca3f54fe98b9d994668"
HF = "f104580363a9642563593c475620196ecd36687d"
REPO = TOOLS / "sb-upstream"
BANK = TOOLS / "skillsbench-v1.1"
PY = TOOLS / "native/Scripts/python.exe"
TASKS = [
    "paratransit-routing",
    "exam-block-sequencing",
    "bike-rebalance",
    "sales-pivot-analysis",
    "invoice-fraud-detection",
    "earthquake-plate-calculation",
    "manufacturing-codebook-normalization",
    "econ-detrending-correlation",
    "dialogue-parser",
    "flood-risk-analysis",
    "lake-warming-attribution",
    "energy-market-pricing",
    "xlsx-recover-data",
]
MOD = "Windows native port. Both /app and /root in the task refer to your current working directory; use relative paths. Work only here, except reading installed skill instructions. Do not access tests, external solutions, network services, other workspaces or credentials. Do not call other agents. Save actual deliverables in this directory. Use the provided Python environment at "


def run(out, name, hydrology=False):
    dest = out / "runs" / (name + ".json")
    if dest.exists():
        return
    src = REPO / "tasks" / name / "environment"
    wd = out / "work" / name
    wd.mkdir(parents=True, exist_ok=False)
    for f in src.iterdir():
        if f.name in ("skills", "Dockerfile", "groundtruth"):
            continue
        if f.is_dir():
            shutil.copytree(f, wd / f.name)
        else:
            shutil.copy2(f, wd / f.name)
    meta, body = (BANK / (name + ".md")).read_text("utf8").split("---", 2)[1:]
    limit = int(float(re.search(r"(?m)^agent:\s*\n\s*timeout_sec: ([0-9.]+)", meta)[1]))
    prompt = MOD + PY.as_posix() + ".\n\n" + body.strip()
    files = sorted(bench.catalog(wd))
    cmd = [
        shutil.which("codex"),
        "exec",
        "--ephemeral",
        "--skip-git-repo-check",
        "--sandbox",
        "workspace-write",
        "--json",
        "-",
    ]
    if hydrology:
        if name != "flood-risk-analysis":
            raise ValueError(name)
        prompt = prompt.replace("network services, ", "").replace(
            "Save actual deliverables",
            "Only public read-only GET requests to USGS, NOAA and weather.gov websites for the requested hydrology data are allowed. Send no user information or files. Save actual deliverables",
        )
        cmd[-1:] = ["-c", "sandbox_workspace_write.network_access=true", "-"]
    print("start", name, len(files), flush=True)
    start = time.time()
    try:
        r = sp.run(
            cmd,
            check=False,
            input=prompt.encode(),
            cwd=wd,
            env={
                **os.environ,
                "PATH": str(PY.parent) + os.pathsep + os.environ["PATH"],
            },
            capture_output=True,
            timeout=limit,
        )
        raw = r.stdout
    except sp.TimeoutExpired as e:
        raw = e.stdout or b""
    end = time.time()
    events = [
        json.loads(l)
        for l in raw.decode("utf8", "replace").splitlines()
        if l.startswith("{") and l.endswith("}")
    ]
    usages = [
        e["usage"]
        for e in events
        if e.get("type") == "turn.completed" and e.get("usage")
    ]
    items = [e["item"] for e in events if e.get("type") == "item.completed"]
    commands = [x["command"] for x in items if x.get("type") == "command_execution"]
    reads = sorted(
        set(
            re.findall(
                r"([a-z0-9_.-]+)/skill\.md",
                " ".join(commands).lower().replace(chr(92), "/").replace("//", "/"),
            )
        )
    )
    if not usages:
        print("incomplete", name, str(events[-1:])[:220], flush=True)
    usage = {
        k: sum(u.get(k, 0) for u in usages)
        for k in ["input_tokens", "cached_input_tokens", "output_tokens"]
    }
    save(
        dest,
        {
            "name": name,
            "start": start,
            "end": end,
            "seconds": round(end - start, 2),
            "limit": limit,
            "completed": bool(usages),
            "catalog": len(files),
            "config": hashlib.sha256(
                "".join(digest(f) for f in files).encode()
            ).hexdigest(),
            "commands": len(commands),
            "reads": reads,
            "usage": usage,
            "task": digest(BANK / (name + ".md")),
            "answer": next(
                (
                    x["text"]
                    for x in reversed(items)
                    if x.get("type") == "agent_message"
                ),
                "",
            ),
        },
    )
    print("end", name, usage, len(commands), flush=True)


def execute(out, workers):
    (out / "runs").mkdir(parents=True, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        for f in concurrent.futures.as_completed(
            [pool.submit(run, out, n) for n in TASKS]
        ):
            f.result()


def verify(out, name, *, source=None, python=None):
    import xml.etree.ElementTree as ET

    src = source or REPO / "tasks" / name / "verifier"
    wd = out / "work" / name
    dest = out / "checks" / name
    dest.mkdir(exist_ok=True, parents=True)
    if (dest / "score.json").exists():
        cached = load(dest / "score.json")
        if digest(src / "test_outputs.py") != cached["verifier"]:
            raise ValueError("Changed verifier: " + name)
        return cached
    for f in src.iterdir():
        if f.suffix == ".py":
            code = f.read_text("utf8")
            for key, path in [("/app/", wd), ("/root/", wd), ("/verifier", dest)]:
                code = code.replace(
                    key, path.as_posix() + ("/" if key.endswith("/") else "")
                )
            code = code.replace('"/root"', '"'+wd.as_posix()+'"')
            (dest / f.name).write_text(code, encoding="utf8")
        if f.suffix in (".json",".csv"):
            shutil.copyfile(f, dest / f.name)
    start = time.time()
    log = dest / "tests.xml"
    env = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTHONUTF8": "1"}
    env.pop("PYTHONPATH", None)
    r = sp.run(
        [
            str(python or PY),
            "-I",
            "-X",
            "utf8",
            "-B",
            "-m",
            "pytest",
            "-c",
            "NUL",
            "--noconftest",
            "--disable-warnings",
            "-p",
            "no:cacheprovider",
            "--junitxml=" + str(log),
            str(dest / "test_outputs.py"),
            "-q",
        ],
        cwd=wd,
        env=env,
        capture_output=True,
        check=False,
        timeout=900,
    )
    (dest / "log.txt").write_bytes(r.stdout + r.stderr)
    if r.returncode not in (0, 1) or not log.exists():
        raise RuntimeError(
            name + ": " + (r.stdout + r.stderr).decode("utf8", "replace")[-440:]
        )
    cases = list(ET.parse(log).iter("testcase"))
    passed = sum(
        not any(c.find(x) is not None for x in ("failure", "error", "skipped"))
        for c in cases
    )
    if any(
        any(
            k in node.get("message", "")
            for k in ("ModuleNotFoundError", "ImportError", "PySCIPOpt is required")
        )
        for node in ET.parse(log).iter("error")
    ):
        raise RuntimeError("Missing verifier dependency " + name)
    if not cases or all(c.find("skipped") is not None for c in cases):
        raise ValueError("No active checks: " + name)
    score = (
        round(passed / len(cases), 3)
        if name in ("dialogue-parser","lab-unit-harmonization")
        else int(r.returncode == 0)
    )
    info = {
        "passed": passed,
        "tests": len(cases),
        "score": score,
        "start": start,
        "end": time.time(),
        "verifier": digest(src / "test_outputs.py"),
    }
    save(dest / "score.json", info)
    print(name, score, passed, len(cases), flush=True)
    return info


def checks(out):
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        fs = [
            pool.submit(verify, out, n)
            for n in TASKS
            if (out / "runs" / (n + ".json")).exists()
        ]
        for f in concurrent.futures.as_completed(fs):
            f.result()


BASE = (
    "https://huggingface.co/datasets/benchflow/skillsbench-leaderboard/resolve/"
    + HF
    + "/"
)
SOURCES = {
    "official.csv": (
        "leaderboard/skillsbench/v1.1/official.csv",
        "b57b0632243facd1c2f2b72be425596e87ca69ac6c28ae1636ac6f61f61ee13e",
    ),
    "selected_trials.csv": (
        "analysis/pr8_pr2_pr3_selected/selected_trials.csv",
        "ff3a879270d01d74a14d2fcbe021557b6639d5dd8f1f5b5d0edd7aaf783442ef",
    ),
}


def setup():
    if os.name != "nt":
        raise SystemExit("Native port requires Windows x64 and uv")
    BANK.mkdir(parents=True, exist_ok=True)
    cards = public_bank.bank(BANK)
    if len(cards) != 87 or any(c["revision"] != REV for c in cards):
        raise ValueError("task release changed")
    if not REPO.exists():
        sp.check_call(
            [
                "git",
                "clone",
                "--depth=1",
                "--no-checkout",
                "--filter=blob:none",
                "https://github.com/benchflow-ai/skillsbench.git",
                str(REPO),
            ]
        )
    git = ["git", "-C", str(REPO)]
    if sp.run(
        git + ["cat-file", "-e", REV], check=False, capture_output=True
    ).returncode:
        sp.check_call(git + ["fetch", "--depth=1", "--filter=blob:none", "origin", REV])
    patterns = [
        p
        for n in TASKS
        for p in (
            f"/tasks/{n}/environment/",
            f"/tasks/{n}/verifier/",
            f"!/tasks/{n}/environment/skills/",
            f"/tasks/{n}/task.md",
        )
    ]
    sp.run(
        git + ["sparse-checkout", "set", "--no-cone", "--stdin"],
        input=("\n".join(patterns) + "\n").encode(),
        check=True,
    )
    sp.check_call(git + ["checkout", "--detach", REV])
    if not PY.exists():
        sp.check_call(["uv", "venv", "--python", "3.12", str(PY.parents[1])])
    sp.check_call(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(PY),
            "-r",
            str(Path(__file__).with_name("native-requirements.txt")),
        ]
    )
    reference()


def integrity():
    git = ["git", "-C", str(REPO)]
    if sp.check_output(git + ["rev-parse", "HEAD"]).decode().strip() != REV:
        raise ValueError("unexpected commit")
    sp.check_call(git + ["diff", "--quiet", REV, "--", "tasks"])
    if sp.check_output(git + ["ls-files", "--others", "tasks"]):
        raise ValueError("unexpected task files")
    for n in TASKS:
        md = sp.check_output(git + ["show", REV + ":tasks/" + n + "/task.md"])
        if md.decode().replace("\r\n", "\n") != (BANK / (n + ".md")).read_text("utf8"):
            raise ValueError("modified task: " + n)


def reference():
    import csv

    for name, (url, expected) in SOURCES.items():
        p = BANK / name
        public_bank.fetch(BASE + url, p)
        if digest(p) != expected:
            raise ValueError("unexpected reference file: " + name)

    def read(name):
        return list(csv.DictReader((BANK / name).read_text("utf8").splitlines()))

    board = read("official.csv")
    full = next(r for r in board if r["agent"] == "codex" and r["model"] == "GPT-5.5")
    trials = [
        r
        for r in read("selected_trials.csv")
        if r["harness"] == "codex"
        and r["model"] == "gpt-5.5"
        and r["reward"] != ""
        and r["pass_fail_timeout"] != "timeout"
    ]
    return (
        board,
        full,
        {
            n: {
                mode: [
                    float(x["reward"])
                    for x in trials
                    if x["mode"] == mode and x["task"] == n
                ]
                for mode in ("without-skills", "with-skills")
            }
            for n in TASKS
        },
    )


def stats(rows, *, include_reference=True):
    from statistics import mean

    usage = {
        k: sum(r["usage"][k] for r in rows)
        for k in ["input_tokens", "cached_input_tokens", "output_tokens"]
    }
    start = min(r["start"] for r in rows)
    return dict(
        **usage,
        total=usage["input_tokens"] + usage["output_tokens"],
        uncached=usage["input_tokens"] - usage["cached_input_tokens"],
        wall=round(max(r["end"] for r in rows) - start, 2),
        through_check=round(max(r["verification"]["end"] for r in rows) - start, 2),
        serial=round(sum(r["seconds"] for r in rows), 2),
        score=round(100 * mean(r["verification"]["score"] for r in rows), 3),
        **{
            m: round(100 * mean(mean(r["reference"][m]) for r in rows), 3)
            for m in ["without-skills", "with-skills"]
            if include_reference
        },
    )


def comparison(rows):
    from statistics import mean

    result = {}
    for key in ["without-skills", "with-skills"]:
        pairs = [(r["verification"]["score"], mean(r["reference"][key])) for r in rows]
        result[key] = {
            "delta_points": round(100 * mean(a - b for a, b in pairs), 3),
            "higher": sum(a > b for a, b in pairs),
            "lower": sum(a < b for a, b in pairs),
            "equal": sum(a == b for a, b in pairs),
            "trials": sum(len(r["reference"][key]) for r in rows),
        }
    return result


def report(out):
    import dashboard

    board, full, refs = reference()
    rows = []
    for n in TASKS:
        r = load(out / "runs" / (n + ".json"))
        if not r["completed"]:
            raise ValueError("No usage for " + n)
        r.pop("answer")
        r["reference"] = refs[n]
        r["verification"] = load(out / "checks" / n / "score.json")
        import xml.etree.ElementTree as ET

        suite = ET.parse(out / "checks" / n / "tests.xml")
        r["failed_checks"] = [
            {
                "test": c.get("name"),
                "reason": node.get("message", "").split("\n")[0][:240],
            }
            for c in suite.iter("testcase")
            for node in c
            if node.tag in ("failure", "error")
        ]
        r["skipped"] = len(list(suite.iter("skipped")))
        rows.append(r)
    if len({r["config"] for r in rows}) != 1:
        raise ValueError("mixed skill configurations")
    meta = load(out / "settings.json")
    settings = dict(
        **meta,
        version="1.1",
        commit=REV,
        sources={k: BASE + v[0] for k, v in SOURCES.items()},
        snapshot=HF,
    )
    paired = [r for r in rows if all(r["reference"].values())]
    if not paired:
        raise ValueError("No matching reference trials")
    overall = stats(rows, include_reference=False)
    matched = stats(paired)
    overall.update({k: matched[k] for k in ("without-skills", "with-skills")})
    overall["paired_score"] = matched["score"]
    overall["paired_count"] = len(paired)
    payload = {
        "settings": settings,
        "rows": rows,
        "stats": overall,
        "full": full,
        "board": board,
    }
    retry = out / "hydrology"
    if (retry / "checks/flood-risk-analysis/score.json").exists():
        audit = load(retry / "runs/flood-risk-analysis.json")
        audit.pop("answer")
        audit["verification"] = load(retry / "checks/flood-risk-analysis/score.json")
        payload["supplement"] = audit
    payload["comparison"] = comparison(paired)
    save(out / "benchmark.json", payload)
    folder = out / "audit"
    data = load(folder / "audit.json")
    save(folder / "benchmark.json", payload)
    dashboard.build(folder, data)
    print(json.dumps(payload["stats"]), folder / "index.html")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=["setup", "run", "verify", "report", "hydrology"])
    p.add_argument("--out", type=Path)
    p.add_argument("--workers", type=int, choices=range(1, 7), default=5)
    a = p.parse_args()
    if a.stage == "setup":
        return setup()
    if not a.out:
        p.error("--out required")
    out = a.out.resolve()
    if a.stage == "hydrology":
        integrity()
        extra = out / "hydrology"
        (extra / "runs").mkdir(parents=True, exist_ok=True)
        run(extra, "flood-risk-analysis", True)
        verify(extra, "flood-risk-analysis")
        return report(out)
    if a.stage == "run":
        import tomllib

        from inventory import CODEX

        integrity()
        reference()
        cfg = tomllib.loads((CODEX / "config.toml").read_text("utf8"))
        out.mkdir(parents=True, exist_ok=False)
        save(
            out / "settings.json",
            {
                "model": cfg.get("model", "CLI default"),
                "effort": cfg.get("model_reasoning_effort", "CLI default"),
                "workers": a.workers,
                "cli": sp.check_output([shutil.which("codex"), "--version"])
                .decode()
                .strip(),
            },
        )
        sp.check_call(
            [
                sys.executable,
                "-B",
                str(Path(__file__).with_name("check.py")),
                "check",
                "--offline",
                "--no-history",
                "--out",
                str(out / "audit"),
            ]
        )
        execute(out, a.workers)
    if a.stage == "run":
        for name in TASKS:
            if not (out / "runs" / (name + ".json")).exists():
                raise RuntimeError("Missing task " + name)
    if a.stage != "report":
        integrity()
        checks(out)
    report(out)


if __name__ == "__main__":
    main()
