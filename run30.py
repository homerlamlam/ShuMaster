"""ShuMaster native paired runner."""

import argparse
import json
import os
import re
import shutil
import subprocess as sp
import sys
import time
import zipfile
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

from doctor import sha_file as sha
from doctor import verify

sys.path.insert(0, str(Path(__file__).resolve().with_name("scripts")))
import antigravity

import advanced as a
import domain_bridge
import grade30
import local_trials
import model_catalog
import native
import official as o  # noqa: F401
import papers
import pilot30
import platform_utils
import report30
import skill_choice
from check_details import check_changes
from local_io import atomic_path, exclusive, write_text
from run_recovery import check_resume, isolate_failed_trials
from skill_evidence import session_path
from trial_records import (
    EVIDENCE_METHODS,
    check_skill_arm,
    checked_session,
    require,
)
from trial_records import check_trial_config as check_trial_config
from trial_work import check_inputs, check_stop

BASE = Path(__file__).resolve().parent


def verify_files():
    verify(allow_sparse=False, base=BASE)
    return papers.validate()


def ensure_shared_venv(name):
    req_file = BASE / (name + ".txt")
    venv_dir = platform_utils.shared_venv_dir(BASE, name, req_file)
    py = platform_utils.venv_python(venv_dir)
    marker = venv_dir / ".synced"
    wanted = platform_utils.requirements_digest(req_file)
    with exclusive(venv_dir.with_suffix(".lock"), timeout=900):
        if (
            py.is_file()
            and marker.is_file()
            and marker.read_text("utf8").strip() == wanted
        ):
            return venv_dir
        if not py.exists():
            sp.run(["uv", "venv", "--python", "3.12.14", str(venv_dir)], check=True)
        sp.run(["uv", "pip", "sync", "--python", str(py), str(req_file)], check=True)
        write_text(marker, wanted)
    return venv_dir


def prepare(root, form):
    for env in ("env", "calculation"):
        ensure_shared_venv(env)
    frozen = root / "frozen.json"
    shutil.copyfile(form, frozen)
    selection = a.read(frozen)
    if papers.question_bank.is_local(form.stem):
        require(selection == papers.read(form.stem), "Local paper changed")
    for k in selection["chosen"]:
        if (
            k not in domain_bridge.TASKS
            or not (root / "source" / k / "prompt.txt").is_file()
        ):
            stage_task(root, k)


def stage_task(root, k):
    if k in domain_bridge.TASKS:
        return domain_bridge.stage(root, k)
    folder = root / "source" / k
    shutil.copytree(BASE / "source" / k, folder)
    (folder / "environment").mkdir(parents=True, exist_ok=True)
    if k in local_trials.TASKS:
        local_trials.stage(folder, k)


def codex_context(ev, requested_model=None, requested_effort=None):
    req_m = a.MODEL if requested_model is None else requested_model
    req_e = a.EFFORT if requested_effort is None else requested_effort
    with session_path(ev["thread"]).open(encoding="utf-8-sig") as stream:
        contexts = {
            (x["payload"]["model"], x["payload"].get("effort") or "default")
            for x in map(json.loads, stream)
            if x.get("type") == "turn_context"
        }
    ((model, effort),) = contexts
    require(
        req_m in ("default", model) and req_e in ("default", effort),
        "Unexpected Codex model/effort",
    )
    ev.update(model=model, effort=effort, method=EVIDENCE_METHODS["codex"])
    return ev


def probes(root, runner, config, resume):
    if runner:
        ev = runner.probes()
    else:
        if not resume or config.get("skill"):
            a.stage(root, skill=config.get("skill", ""), resume=resume)
        req_m = config.get("requested_model", "default")
        req_e = config.get("effort", "default")
        inventories = a.runtime_probes(root, model=req_m, effort=req_e)
        ev = {
            arm: codex_context(item, requested_model=req_m, requested_effort=req_e)
            for arm, item in inventories.items()
        }
        require(ev["on"]["effort"] == ev["off"]["effort"], "Unequal effort")
        config["effort"] = ev["on"]["effort"]
    require(ev["on"]["thread"] != ev["off"]["thread"], "Reused probe session")
    require(
        ev["on"]["model"] == ev["off"]["model"],
        "Probe model changed. Specify --model explicitly.",
    )
    for arm in ("off", "on"):
        item = ev[arm]
        check_skill_arm(config, arm, item["names"], item["count"], item)
    if config.get("provider") == "claude" and config.get("requested_model") not in (
        None,
        "default",
        "sonnet",
        "opus",
        "haiku",
    ):
        require(
            config["requested_model"] == ev["on"]["model"], "Unexpected Claude model"
        )
    config["model"] = ev["on"]["model"]
    if resume:
        require(
            config["requested_model"]
            == a.read(root / "config.json")["requested_model"],
            "Requested model differs",
        )
    config["inventory"] = {arm: sorted(item["names"]) for arm, item in ev.items()}
    if runner:
        config["skills"] = native.fingerprint(config["inventory"]["on"])
    else:
        catalog = a.read(root / "catalog.json")
        config["skills"] = native.fingerprint([r["sha256"] for r in catalog])
        if config.get("skill"):
            # A dashboard key can be the directory rather than the CLI name.
            names = [row.get("alias", row["name"]) for row in catalog]
            mapping = dict(zip(names, [row["name"] for row in catalog], strict=True))
            config["resolved_skill"] = skill_choice.pack([
                mapping[skill_choice.resolve(n, names)]
                for n in skill_choice.group(config["skill"])
            ])
    config["counts"] = {arm: item["count"] for arm, item in ev.items()}
    config["evidence"] = ev["on"]["method"]
    if config["provider"] == "agy":
        print(
            "Both agy probes wrote solve.py, ran it "
            "and verified output + Python environment."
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
    check_stop(root)
    # Keep each progress line in one write when workers share stdout.
    print(f"SHU {phase}\n", end="", flush=True)


def trial(root, runner, cfg, arm, k):
    checkpoint(root, "trial " + arm + " " + k)
    file = k + ".json"
    dest = root / "runs" / arm / file
    pre = a.read(root / "preflight" / arm / file)
    if dest.exists():
        run = a.read(dest)
    else:
        require(
            not (root / "trace" / arm / (k + ".jsonl")).exists(),
            "Incomplete previous trace. Preserve it and use a new id.",
        )
        check_inputs(root / arm / k, pre.get("inputs"), arm, k)
        run = (
            runner.solve(arm, k)
            if runner
            else a.solve(root, k, arm, model=cfg.get("model"), effort=cfg.get("effort"))
        )
    ev = a.read(root / "evidence" / arm / file)
    if not runner:
        codex_context(
            ev, requested_model=cfg.get("model"), requested_effort=cfg.get("effort")
        )
    return checked_session(run, ev, cfg, arm, k, pre["prompt_hash"])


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
        grading = set()
        remaining = iter(jobs)
        try:
            while True:
                # Bound the grading backlog and observe failures even when every
                # answer worker is still busy. Do not retain completed futures.
                while (
                    len(pending) < cfg["workers"] and len(grading) < 2 * cfg["workers"]
                ):
                    job = next(remaining, None)
                    if job is None:
                        break
                    pending[pool.submit(trial, root, runner, cfg, *job)] = job
                if not pending and not grading:
                    break
                done, _ = wait(grading.union(pending), return_when=FIRST_COMPLETED)
                for future in done & grading:
                    grading.remove(future)
                    future.result()
                for future in done.intersection(pending):
                    thread = future.result()
                    require(thread not in seen, "Repeated session")
                    seen.add(thread)
                    job = pending.pop(future)
                    print(
                        f"{len(seen)} / {len(jobs)} {job[0]} {job[1]}\n",
                        end="",
                        flush=True,
                    )
                    grading.add(grader.submit(grade30.grade, root, *job))
            checkpoint(root, "grade")
        except BaseException:
            for f in grading.union(pending):
                f.cancel()
            if seen:
                print(
                    f"Run interrupted after {len(seen)} / {len(jobs)} "
                    "completed answers. "
                    f"Fix the issue and ask the user to confirm before running: "
                    "python -B -u run30.py resume --confirmed "
                    f"--retry-failed --id {root.name} ...",
                    flush=True,
                )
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
    with (
        atomic_path(report / "selection.csv") as tmp,
        tmp.open("w", encoding="utf-8-sig", newline="") as f,
    ):
        w = csv.DictWriter(f, fieldnames=list(next(iter(source.values()))))
        w.writeheader()
        w.writerows(
            source.get(k, {"task": k, "selected": 1})
            for k in a.read(root / "frozen.json")["chosen"]
        )
    a.save(report / "config.json", {k: v for k, v in cfg.items() if k != "inventory"})
    default_py = platform_utils.venv_python(
        platform_utils.resolve_venv(root, BASE, "env")
    )
    sp.run(
        [
            str(python or default_py),
            "-B",
            str(BASE / "scripts/share.py"),
            str(report / "results.json"),
            str(report / "share.png"),
        ],
        check=True,
    )
    result = root / (root.name + "-return.zip")
    with (
        atomic_path(result) as tmp,
        zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z,
    ):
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
    results = a.read(report / "results.json")
    metrics = results["summary"]
    print(
        "CHAT_RESULT="
        + json.dumps(
            dict(
                id=root.name,
                agent=cfg["provider"],
                model=cfg["model"],
                off=metrics["off"]["continuous"],
                on=metrics["on"]["continuous"],
                delta=metrics["continuous"]["delta"],
                tokens={arm: metrics[arm]["total"] for arm in ("on", "off")},
                seconds=metrics["with_grading"],
                report=str(report / "index.html"),
                check_changes=check_changes(results),
                share_card=str(report / "share.png"),
                required_outputs=["share_card"],
                next_steps=[
                    "【必做】向用户固定输出本次跑分生成的一图流分享图（share_card）及离线详情报告（report）",
                    "可自然提示用户：后续可用 doctor.py history 查看历史跑分，"
                    "或针对某一个具体 Skill（--skill <名称>）做定向复测",
                ],
            )
        ),
        flush=True,
    )


def _form(key):
    if key == "video":
        return "video-screen"
    if key not in papers.PROFILES and not papers.question_bank.is_local(key):
        raise argparse.ArgumentTypeError("Unknown form or local paper ID")
    return key


def parse_args(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["audit", "check", "probe", "run", "resume"])
    p.add_argument(
        "--agent", choices=["auto", "claude", "gemini", "codex", "agy"], default="auto"
    )
    p.add_argument("--form", type=_form, help="Built-in form or saved/draft paper ID")
    p.add_argument("--confirmed", action="store_true",
                   help="Agent confirms explicit consent in the current conversation")
    p.add_argument(
        "--recent-audit",
        action="store_true",
        help="Reuse the last local scan for up to 5 minutes",
    )
    p.add_argument(
        "--skill", action="append",
        help="Repeat for the ON allowlist. OFF always disables all.",
    )
    p.add_argument("--model", default="default")
    p.add_argument("--effort", default="default")
    p.add_argument("--id", default=time.strftime("%Y%m%d-%H%M%S"))
    p.add_argument(
        "--workers", type=int, choices=range(1, 7), default=5,
        help="Concurrent answers (default: %(default)s)",
    )
    p.add_argument(
        "--retry-failed", action="store_true",
        help="Archive partial/failed trials and re-stage clean inputs before resuming",
    )
    args = p.parse_args(argv)
    if args.retry_failed and args.mode != "resume":
        p.error("--retry-failed can only be used with resume")
    try:
        args.skill = skill_choice.pack(args.skill or [])
    except ValueError as e:
        p.error(str(e))
    if args.mode in ("run", "resume") and not args.form:
        p.error("Select a paper with --form")
    return args


def _check_assets(args, selected):
    if args.mode in ("check", "run", "resume") and args.form:
        if any(t in local_trials.TASKS for t in selected):
            require(
                local_trials.PACK.is_dir(),
                f"Form {args.form} requires private external "
                "benchmark assets (../题库说明/逐题验收/pack9) "
                "not included in the public repository. "
                "Choose a core form from `doctor.py papers` instead.",
            )
        if any(t in domain_bridge.TASKS for t in selected):
            has_ext = (BASE.parent / "题库说明").is_dir() or bool(
                os.environ.get("SHU_OFF_BASE") or os.environ.get("SHU_DEV_ROOT")
            )
            require(
                has_ext,
                f"Form {args.form} requires private external "
                "domain assets (../题库说明) "
                "not included in the public repository. "
                "Choose a core form from `doctor.py papers` instead.",
            )
    if args.mode in ("run", "resume"):
        local_trials.validate(selected)
        for task in selected:
            if task in local_trials.TASKS:
                pilot30.read_card(BASE / "cards" / (task + ".md"))


def _client(args, root, profile, selected):
    agent = native.select(args.agent)
    for k in [
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ]:
        os.environ[k] = "1"
    runner = (
        None
        if agent == "codex"
        else (antigravity.Antigravity if agent == "agy" else native.Native)(
            root, agent, args.model, args.effort, skill=args.skill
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
        needed = (["git"] if not runner else []) + ["uv"]
        if papers.tasks_need_media(selected):
            needed += ["ffmpeg", "ffprobe"]
        for name in needed:
            require(
                shutil.which(name),
                f"Missing executable {name} (required for form {profile})",
            )
    return agent, runner, version


def _audit(args):
    import health

    reuse = args.mode != "audit" and args.recent_audit
    report = health.recent_report(BASE / "health", time.time()) if reuse else None
    if report:
        print("Using recent local scan:", report, flush=True)
    else:
        health.scan()


def _configuration(args, profile, form):
    return dict(
        provider=args.agent,
        id=args.id,
        requested_model=args.model,
        skill=args.skill,
        effort=args.effort,
        desktop=False,
        workers=args.workers,
        profile=profile,
        form=sha(form),
        bundle=sha(BASE / "manifest.json"),
    )


def _resume_config(args, root, config, form):
    previous = a.read(root / "config.json")
    # Codex resolves "default" to an actual effort during its probes.
    resolve_effort = args.agent == "codex" and args.effort == "default"
    require(
        isinstance(previous, dict)
        and all(
            previous.get(k) == v
            for k, v in config.items()
            if k != "effort" or not resolve_effort
        ),
        "Incompatible resume arguments",
    )
    checkpoint(root, "resume")
    check_resume(root, form, allow_partial=args.retry_failed)
    return previous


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
    forms = verify_files()
    if args.mode == "audit":
        return _audit(args)
    if papers.question_bank.is_local(args.form):
        forms[args.form] = papers.read(args.form)
    selected = forms[args.form or "screen"]["chosen"]
    _check_assets(args, selected)
    root = BASE / "runs" / args.id
    if args.mode in ("run", "resume", "probe"):
        require(root.resolve() == root, "Invalid run directory")
        with exclusive(root.parent / (".run-" + args.id + ".lock")):
            return _run(args, root, selected)
    return _run(args, root, selected)


def _run(args, root, selected):
    profile = args.form or "screen"
    form = papers.path(profile)
    config = _configuration(args, profile, form)
    if papers.question_bank.is_local(profile):
        require(papers.read(profile)["chosen"] == selected, "Local paper changed")
    resume = args.mode == "resume"
    if resume:
        previous = _resume_config(args, root, config, form)
    if args.mode in ("run", "resume"):
        _audit(args)
    print("Form", profile, len(selected), "pairs", flush=True)
    agent, runner, version = _client(args, root, profile, selected)
    if args.mode == "check":
        print("Files and programs OK. Run probe to check login and skills.")
        return
    if args.mode in ("run", "resume"):
        import run_history
        run_history.register(BASE)
    config.update(provider=agent, cli=version)
    if not resume:
        root.mkdir(parents=True)
    else:
        require(previous.get("cli") == version, "Incompatible resume arguments")
        if args.retry_failed:
            isolated = isolate_failed_trials(root, form)
            if isolated:
                print("Isolated failed/partial trials for retry:",
                      ", ".join(f"{arm}/{task}" for arm, task in isolated), flush=True)
            check_resume(root, form)
    if agent == "agy" and not resume:
        if args.mode == "probe":
            # Lightweight PATH check. A full run checks the actual pinned environment.
            sp.run(
                [sys.executable, "-m", "venv", "--without-pip", str(root / "env")],
                check=True,
            )
        else:
            ensure_shared_venv("env")
    if args.mode == "run":
        for task in selected:
            if task in domain_bridge.TASKS:
                checkpoint(root, "input " + task)
                stage_task(root, task)
    checkpoint(root, "probe")
    probes(root, runner, config, resume)
    checkpoint(root, "prepare")
    if resume:
        require(config == previous, "Environment changed")
    else:
        a.save(root / "config.json", config)
    if args.mode == "probe":
        return
    if not resume:
        prepare(root, form)
        resolved_skill = config.get("resolved_skill") or skill_choice.resolve_group(
            args.skill, config["inventory"]["on"]
        )
        pilot30.setup(root, native=agent if runner else False, skill=resolved_skill)
        a.save(root / "ready.json", True)
    else:
        require((root / "ready.json").exists(), "Incomplete setup. Use a new id.")
    execute(root, runner, config)


if __name__ == "__main__":
    main()
