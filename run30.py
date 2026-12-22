"""ShuMaster native paired runner for Windows."""

import argparse, hashlib, json, os, re, shutil, subprocess as sp, sys, time, zipfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / "scripts"))
import advanced as a
import official as o
import antigravity
import skill_choice
import local_trials
import domain_bridge
import native, pilot30, grade30, report30, papers, model_catalog
from native import require


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def verify_files():
    for path, digest in a.read(BASE / "manifest.json").items():
        require(sha(BASE / path) == digest, "Changed file " + path)
    papers.validate()


def prepare(root, form):
    for env in ("env", "calculation"):
        py = root / env / "Scripts/python.exe"
        if not py.exists():
            sp.run(["uv", "venv", "--python", "3.12.14", str(root / env)], check=True)
        sp.run(
            ["uv", "pip", "sync", "--python", str(py), str(BASE / (env + ".txt"))],
            check=True,
        )
    shutil.copyfile(form, root / "frozen.json")
    for k in a.read(form)["chosen"]:
        if k not in domain_bridge.TASKS or not (root / "source" / k / "prompt.txt").is_file():
            stage_task(root, k)


def stage_task(root, k):
    if k in domain_bridge.TASKS:
        return domain_bridge.stage(root, k)
    folder = root / "source" / k
    shutil.copytree(BASE / "source" / k, folder)
    if k in local_trials.TASKS:
        local_trials.stage(folder, k)


def codex_context(ev):
    (path,) = list(
        (Path.home() / ".codex/sessions").glob("*/*/*/*" + ev["thread"] + ".jsonl")
    )
    contexts = {
        (x["payload"]["model"], x["payload"].get("effort") or "default")
        for x in map(json.loads, path.read_bytes().splitlines())
        if x.get("type") == "turn_context"
    }
    ((model, effort),) = contexts
    require(
        a.MODEL in ("default", model) and a.EFFORT in ("default", effort),
        "Unexpected Codex model/effort",
    )
    ev.update(model=model, effort=effort, method="session paths + SHA256")
    return ev


def probes(root, runner, config, resume):
    if runner:
        ev = runner.probes()
    else:
        if not resume:
            a.stage(root)
        a.runtime_probes(root)
        ev = {
            arm: codex_context(a.read(root / "evidence" / ("probe" + arm + ".json")))
            for arm in ("on", "off")
        }
        require(ev["on"]["effort"] == ev["off"]["effort"], "Unequal effort")
        a.MODEL = ev["on"]["model"]
        a.EFFORT = ev["on"]["effort"]
        config["effort"] = a.EFFORT
    require(ev["on"]["thread"] != ev["off"]["thread"], "Reused probe session")
    require(
        ev["on"]["model"] == ev["off"]["model"],
        "Probe model changed. Specify --model explicitly.",
    )
    require(ev["off"]["count"] == 0, "Control not empty")
    require(
        ev["on"]["count"] > 0,
        "No enabled skills detected. Check the selected CLI profile before spending quota.",
    )
    if (config.get("provider") == "claude"
            and config.get("requested_model") not in (None, "default", "sonnet", "opus", "haiku")):
        require(config["requested_model"] == ev["on"]["model"], "Unexpected Claude model")
    config["model"] = ev["on"]["model"]
    if resume:
        require(
            config["requested_model"]
            == a.read(root / "config.json")["requested_model"],
            "Requested model differs",
        )
    config["inventory"] = {arm: sorted(item["names"]) for arm, item in ev.items()}
    skill_choice.check(config.get("skill"), config["inventory"]["on"])
    config["skills"] = native.fingerprint(config["inventory"]["on"])
    if not runner:
        config["skills"] = native.fingerprint(
            [r["sha256"] for r in a.read(root / "catalog.json")]
        )
    config["counts"] = {arm: item["count"] for arm, item in ev.items()}
    config["evidence"] = ev["on"]["method"]
    if config["provider"] == "agy":
        print(
            "Both agy probes wrote solve.py, ran it and verified output + Python environment."
        )
        print("Probe input tokens:", {arm: i["first_input"] for arm, i in ev.items()})
        config["skill_evidence"] = "probe_report_not_session_inventory"
    if resume:
        require(config == a.read(root / "config.json"), "Client or skill set changed")
    for arm, item in ev.items():
        a.save(root / "evidence" / ("probe" + arm + ".json"), item)
    print(
        "Probe OK:",
        config["provider"],
        config["model"],
        config["effort"],
        config["counts"],
        flush=True,
    )


def checkpoint(root, phase):
    if (root.parent / (".stop-" + root.name)).is_file():
        raise RuntimeError("SHU_USER_STOP")
    # Keep each progress line in one write when workers share stdout.
    print(f"SHU {phase}\n", end="", flush=True)


def check_trial_config(run, ev, cfg, arm, task, *, before_probes=False):
    """Use the same configuration checks for saved and newly completed work."""
    require(run.get("k") == task and run.get("arm") == arm,
            f"Wrong trial record: {arm} {task}")
    # Codex stores the model in the rollout. trial() still validates that
    # session after the probes, including when reusing an existing answer.
    pending = before_probes and cfg["provider"] == "codex" and "model" not in ev
    require(
        run.get("model") == cfg["model"] and run.get("effort") == cfg["effort"]
        and (pending or ev.get("model") == cfg["model"]),
        "Model changed or fallback detected " + task,
    )
    require(
        isinstance(ev.get("names"), list) and sorted(ev["names"]) == cfg["inventory"][arm]
        and ev.get("count") == run.get("skill_count") == cfg["counts"][arm],
        "Skill inventory drift " + arm + " " + task,
    )


def check_resume(root, form):
    """Reject incomplete pairs before probes or other workers can spend quota."""
    def record(path):
        try:
            value = a.read(path)
        except (OSError, ValueError) as exc:
            raise RuntimeError("Unreadable record: " + str(path.relative_to(root))) from exc
        require(isinstance(value, dict), "Invalid record: " + path.name)
        return value

    ready = root / "ready.json"
    require(ready.is_file() and a.read(ready) is True, "Incomplete setup. Use a new id.")
    require(sha(root / "frozen.json") == sha(form), "Form changed")
    cfg = record(root / "config.json")
    sessions = set()
    for task in a.read(form)["chosen"]:
        name = task + ".json"
        prompts = set()
        inputs = None
        for arm in ("on", "off"):
            pre = record(root / "preflight" / arm / name)
            require(isinstance(pre.get("inputs"), dict),
                    f"Missing input snapshot: {arm} {task}. Use the original project version.")
            if inputs is not None:
                require(inputs == pre["inputs"], "Unequal initial inputs: " + task)
            inputs = pre["inputs"]
            require(pre.get("count") == cfg["counts"][arm], f"Skill count changed: {arm} {task}")
            require(isinstance(pre.get("prompt"), str), f"Missing prompt: {arm} {task}")
            digest = hashlib.sha256(pre["prompt"].encode()).hexdigest()
            require(digest == pre.get("prompt_hash"), f"Prompt changed: {arm} {task}")
            prompts.add(digest)
            saved = root / "runs" / arm / name
            evidence = root / "evidence" / arm / name
            if saved.is_file():
                run = record(saved)
                require(
                    run.get("exit_code") == 0 and run.get("usage") and (run.get("total") or 0) > 0
                    and run.get("prompt_hash") == digest,
                    f"Incomplete previous trial: {arm} {task}. Preserve it and use a new id.",
                )
                ev = record(evidence)
                check_trial_config(run, ev, cfg, arm, task, before_probes=True)
                thread = ev.get("thread")
                require(isinstance(thread, str) and thread, f"Missing session: {arm} {task}")
                require(thread not in sessions, f"Repeated session: {arm} {task}")
                sessions.add(thread)
                continue
            trace = root / "trace" / arm
            require(
                (root / arm / task).is_dir() and not evidence.exists()
                and not (root / "rejected" / arm / task).exists()
                and not any((trace / (task + ext)).exists() for ext in (".jsonl", ".stderr")),
                f"Incomplete previous trial: {arm} {task}. Preserve it and use a new id.",
            )
            # Completed work is allowed to contain new and changed deliverables.
            try:
                actual = pilot30.input_snapshot(root / arm / task, inputs)
            except (OSError, ValueError) as exc:
                raise RuntimeError(f"Unexpected input files: {arm} {task}") from exc
            require(actual == inputs, f"Changed input files: {arm} {task}")
        require(len(prompts) == 1, "Unequal prompts: " + task)


def trial(root, runner, cfg, arm, k):
    checkpoint(root, "trial " + arm + " " + k)
    file = k + ".json"
    dest = root / "runs" / arm / file
    if dest.exists():
        run = a.read(dest)
    else:
        require(
            not (root / "trace" / arm / (k + ".jsonl")).exists(),
            "Incomplete previous trace. Preserve it and use a new id.",
        )
        run = runner.solve(arm, k) if runner else a.solve(root, k, arm)
    ev = a.read(root / "evidence" / arm / file)
    if not runner:
        codex_context(ev)
    require(
        not run["exit_code"] and run["usage"] and run["total"] > 0,
        "Incomplete trial " + k,
    )
    check_trial_config(run, ev, cfg, arm, k)
    require(
        run["prompt_hash"] == a.read(root / "preflight" / arm / file)["prompt_hash"],
        "Prompt changed",
    )
    return ev["thread"]


def execute(root, runner, cfg):
    require(sha(root / "frozen.json") == cfg["form"], "Form changed")
    keys = a.read(root / "frozen.json")["chosen"]
    jobs = [
        (arm, k)
        for i, k in enumerate(keys)
        for arm in (("on", "off") if i % 2 == 0 else ("off", "on"))
    ]
    seen = set()
    with ThreadPoolExecutor(2) as grader, ThreadPoolExecutor(cfg["workers"]) as pool:
        pending = {}
        grading = []
        remaining = iter(jobs)
        try:
            while True:
                for g in grading:
                    if g.done():
                        g.result()
                while len(pending) < cfg["workers"]:
                    job = next(remaining, None)
                    if job is None:
                        break
                    pending[pool.submit(trial, root, runner, cfg, *job)] = job
                if not pending:
                    break
                done, _ = wait(pending, return_when=FIRST_COMPLETED)
                for future in done:
                    thread = future.result()
                    require(thread not in seen, "Repeated session")
                    seen.add(thread)
                    job = pending.pop(future)
                    print(f"{len(seen)} / {len(jobs)} {job[0]} {job[1]}\n", end="", flush=True)
                    grading.append(grader.submit(grade30.grade, root, *job))
            checkpoint(root, "grade")
            for g in grading:
                g.result()
        except BaseException:
            for f in pending:
                f.cancel()
            raise
    require(len(seen) == len(jobs), "Incomplete paired experiment")
    checkpoint(root, "export")
    export_report(root, cfg)


def export_report(root, cfg, python=None):
    require(
        sha(root / "frozen.json") == cfg["form"] == sha(papers.path(cfg["profile"])),
        "Form changed",
    )
    report30.build(root)
    report = root / "report"
    import csv

    with (BASE / "baseline/selection.csv").open(encoding="utf-8-sig") as f:
        source = {r["task"]: r for r in csv.DictReader(f)}
    with (report / "selection.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(next(iter(source.values()))))
        w.writeheader()
        w.writerows(source.get(k, {"task": k, "selected": 1}) for k in a.read(root / "frozen.json")["chosen"])
    a.save(report / "config.json", {k: v for k, v in cfg.items() if k != "inventory"})
    sp.run(
        [
            str(python or root / "env/Scripts/python.exe"),
            "-B",
            str(BASE / "scripts/share.py"),
            str(report / "results.json"),
            str(report / "share.png"),
        ],
        check=True,
    )
    result = root / (root.name + "-return.zip")
    with zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED) as z:
        for name in (
            "index.html",
            "results.json",
            "pairs.csv",
            "selection.csv",
            "config.json",
            "share.png",
        ):
            z.write(report / name, name)
    report30.local_review(root)
    print("RETURN:", result)
    metrics = a.read(report / "results.json")["summary"]
    print("CHAT_RESULT=" + json.dumps(dict(
        id=root.name, agent=cfg["provider"], model=cfg["model"],
        off=metrics["off"]["continuous"], on=metrics["on"]["continuous"],
        delta=metrics["continuous"]["delta"], tokens={arm:metrics[arm]["total"] for arm in ("on","off")},
        seconds=metrics["with_grading"], report=str(report / "index.html")
    )), flush=True)


def parse_args(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["audit", "check", "probe", "run", "resume"])
    p.add_argument(
        "--agent", choices=["auto", "claude", "gemini", "codex", "agy"], default="auto"
    )
    p.add_argument("--form", choices=papers.PROFILES,
                   type=lambda key: "video-screen" if key == "video" else key)
    p.add_argument("--confirmed", action="store_true",
                   help="Agent confirms explicit consent in the current conversation")
    p.add_argument(
        "--recent-audit",
        action="store_true",
        help="Reuse the last local scan for up to 5 minutes",
    )
    p.add_argument("--skill", default="", help="Request one installed Skill on all tasks")
    p.add_argument("--model", default="default")
    p.add_argument("--effort", default="default")
    p.add_argument("--id", default=time.strftime("%Y%m%d-%H%M%S"))
    p.add_argument(
        "--workers", type=int, choices=range(1, 7), default=5,
        help="Concurrent answers (default: %(default)s)",
    )
    args = p.parse_args(argv)
    if args.skill and not skill_choice.valid(args.skill):
        p.error("Invalid Skill name")
    if args.mode in ("run", "resume") and not args.form:
        p.error("Select a paper with --form")
    return args


def main():
    args = parse_args()
    if args.mode in ("run", "resume", "probe"):
        require(args.confirmed, "Ask for confirmation in chat before using model quota")
        require(args.agent != "auto" and args.model != "default",
                "Confirm a specific client and model in chat")
    require(re.fullmatch("[A-Za-z0-9][A-Za-z0-9_-]{0,39}", args.id), "Invalid id")
    require(
        model_catalog.MODEL_ID.fullmatch(args.model)
        and model_catalog.TOKEN.fullmatch(args.effort),
        "Invalid model/effort",
    )
    verify_files()
    if args.mode in ("run", "resume"):
        selected = papers.read(args.form)["chosen"]
        local_trials.validate(selected)
        for task in selected:
            if task in local_trials.TASKS:
                pilot30.read_card(BASE / "cards" / (task + ".md"))
    root = BASE / "runs" / args.id
    if args.mode == "resume":
        check_resume(root, papers.path(args.form))
    if args.mode in ("audit", "run", "resume"):
        import health

        report = None
        if args.mode != "audit" and args.recent_audit:
            report = max(
                (BASE / "health").glob("*/audit.json"),
                key=lambda x: x.stat().st_mtime,
                default=None,
            )
            if report and not (
                0 <= time.time() - report.stat().st_mtime <= 300
                and report.with_name("index.html").is_file()
            ):
                report = None
        if report:
            print(
                "Using recent local scan:", report.with_name("index.html"), flush=True
            )
            folder = report.parent
        else:
            folder = health.scan()
        if args.mode == "audit":
            return
    profile = args.form or "screen"
    form = papers.path(profile)
    selected = papers.read(profile)["chosen"]
    print("Form", profile, len(selected), "pairs", flush=True)
    agent = native.select(args.agent)
    for k in [
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ]:
        os.environ[k] = "1"
    o.BANK = BASE / "cards"
    a.MODEL, a.EFFORT = args.model, args.effort
    runner = (
        None
        if agent == "codex"
        else (antigravity.Antigravity if agent == "agy" else native.Native)(
            root, agent, args.model, args.effort
        )
    )
    exe = native.which(agent)
    version = sp.check_output(
        [*exe, "--version"], timeout=60, text=True, encoding="utf8", errors="replace"
    ).strip()
    print(agent, version, flush=True)
    if runner:
        help_text = sp.check_output(
            [*exe, "--help"],
            env=runner.env,
            stderr=sp.STDOUT,
            timeout=60,
            text=True,
            encoding="utf8",
            errors="replace",
        )
        for flag in (
            ["--disable-slash-commands", "--output-format"]
            if agent in ("claude", "agy")
            else ["--policy", "--approval-mode", "--output-format"]
        ):
            require(flag in help_text, "Upgrade " + agent + " for " + flag)
    if args.mode != "probe":
        for name in (["git"] if not runner else []) + ["uv", "ffmpeg", "ffprobe"]:
            require(shutil.which(name), "Missing executable " + name)
    if args.mode == "check":
        print("Files and programs OK. Run probe to check login and skills.")
        return
    if args.mode in ("run", "resume"):
        import run_history
        run_history.register(BASE)
    resume = args.mode == "resume"
    config = dict(
        provider=agent,
        id=args.id,
        requested_model=args.model,
        skill=args.skill,
        effort=args.effort,
        desktop=False,
        workers=args.workers,
        cli=version,
        profile=profile,
        form=sha(form),
        bundle=sha(BASE / "manifest.json"),
    )
    if not resume:
        root.mkdir(parents=True)
    else:
        old = a.read(root / "config.json")
        # Codex resolves "default" to an actual effort during its probes.
        resolve_effort = agent == "codex" and args.effort == "default"
        require(
            all(old.get(k) == v for k, v in config.items() if k != "effort" or not resolve_effort),
            "Incompatible resume arguments",
        )
    if agent == "agy" and not resume:
        if args.mode == "probe":
            # Lightweight PATH check. A full run checks the actual pinned environment.
            sp.run(
                [sys.executable, "-m", "venv", "--without-pip", str(root / "env")],
                check=True,
            )
        else:
            sp.run(["uv", "venv", "--python", "3.12.14", str(root / "env")], check=True)
    if args.mode == "run":
        for task in selected:
            if task in domain_bridge.TASKS:
                checkpoint(root, "input " + task)
                stage_task(root, task)
    checkpoint(root, "probe")
    probes(root, runner, config, resume)
    checkpoint(root, "prepare")
    if resume:
        require(config == old, "Environment changed")
    else:
        a.save(root / "config.json", config)
    if args.mode == "probe":
        return
    if not resume:
        prepare(root, form)
        pilot30.setup(root, native=agent if runner else False, skill=args.skill)
        a.save(root / "ready.json", True)
    else:
        require((root / "ready.json").exists(), "Incomplete setup. Use a new id.")
    execute(root, runner, config)


if __name__ == "__main__":
    main()
