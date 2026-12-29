"""Local tools for the user's agent. No listener, browser or model call on scan."""
import argparse
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
AGENTS = ("agy", "claude", "codex", "gemini")


def sha_file(path, buffer=None):
    """Bound memory even for the largest benchmark inputs."""
    digest = hashlib.sha256()
    if buffer is None:
        buffer = memoryview(bytearray(256 * 1024))
    with open(path, "rb", buffering=0) as stream:
        while n := stream.readinto(buffer):
            digest.update(buffer[:n])
    return digest.hexdigest()


def _missing(name):
    return RuntimeError(
        "Missing release file: "
        + name
        + " (if using sparse checkout, "
        "disable it for benchmarks or download a fresh release zip)"
    )


def _manifest_groups(root):
    """Reject malformed paths even for optional files in sparse releases."""
    directories = {}
    for name, digest in json.loads((root / "manifest.json").read_bytes()).items():
        if "\\" in name or ":" in name or "\x00" in name or any(
            part in ("", ".", "..") for part in name.split("/")
        ):
            raise RuntimeError("Changed release file: " + name)
        directory, _, leaf = name.rpartition("/")
        directories.setdefault(directory, {})[leaf] = (name, digest)
    return directories


def _release_stat(root, path, info):
    if (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        if not Path(path).resolve(strict=True).is_relative_to(root):
            raise RuntimeError("Changed release file: " + str(path))
        return os.stat(path)
    return info


def _release_directory(root, key, checked):
    """Inspect every ancestor once, including missing optional directories."""
    if key in checked:
        return checked[key]
    parent, _, leaf = key.rpartition("/")
    source = _release_directory(root, parent, checked)
    path = os.path.join(source, leaf) if source else None
    if path:
        try:
            info = _release_stat(root, path, os.lstat(path))
            if not stat.S_ISDIR(info.st_mode):
                path = None
        except FileNotFoundError:
            path = None
    checked[key] = path
    return path


def _release_files(root, allow_sparse):
    """Validate the file type and location before handing off to hash workers."""
    directories = _manifest_groups(root)
    checked = {"": str(root)}
    for key, wanted in directories.items():
        optional = allow_sparse and key.partition("/")[0] in ("source", "research")
        folder = _release_directory(root, key, checked)
        if not folder:
            if optional:
                continue
            raise _missing(next(iter(wanted.values()))[0])
        # On Windows the directory listing already contains sizes and attributes.
        # Use a direct lookup for other platforms and case aliases.
        entries = {}
        if os.name == "nt":
            with os.scandir(folder) as listing:
                entries = {e.name: e for e in listing if e.name in wanted}
        for leaf, (name, digest) in wanted.items():
            path = os.path.join(folder, leaf)
            try:
                info = (
                    entries[leaf].stat(follow_symlinks=False)
                    if leaf in entries
                    else os.lstat(path)
                )
                info = _release_stat(root, path, info)
            except FileNotFoundError as exc:
                if optional:
                    continue
                raise _missing(name) from exc
            if not stat.S_ISREG(info.st_mode):
                raise RuntimeError("Changed release file: " + name)
            yield info.st_size, path, digest, name


def _check_files(files):
    buffer = memoryview(bytearray(256 * 1024))
    for _, path, expected, name in files:
        try:
            current = sha_file(path, buffer)
        except FileNotFoundError as exc:
            raise _missing(name) from exc
        if current != expected:
            raise RuntimeError(
                "Changed release file: "
                + name
                + " (if caused by Git CRLF conversion, "
                "set git config core.autocrlf false and re-clone "
                "or download a fresh release zip)"
            )


def verify(allow_sparse=True, *, base=None):
    """Always hash the actual bytes. Small installations avoid worker startup."""
    files = list(_release_files(base or BASE, allow_sparse))
    if len(files) < 16 or sum(item[0] for item in files) < 32 * 1024 * 1024:
        return _check_files(files)
    from concurrent.futures import ThreadPoolExecutor

    # Balance large files and per-file open overhead across four bounded buffers.
    batches = [[] for _ in range(4)]
    sizes = [0] * len(batches)
    for item in sorted(files, reverse=True):
        i = sizes.index(min(sizes))
        batches[i].append(item)
        sizes[i] += item[0] + 48 * 1024
    with ThreadPoolExecutor(max_workers=len(batches)) as pool:
        list(pool.map(_check_files, batches))


def _parse_args(argv):
    """Reject ambiguous selectors before scanning, exporting or moving files."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        nargs="?",
        default="scan",
        choices=(
            "scan",
            "models",
            "papers",
            "questions",
            "compose",
            "saved",
            "history",
            "status",
            "stop",
            "diff",
            "export-safe",
            "env",
            "optimize",
            "disable",
            "restore",
        ),
    )
    parser.add_argument("--domain", help="Public domain code, e.g. med")
    parser.add_argument("--query", help="Keywords separated by spaces or commas")
    parser.add_argument("--tasks", help="Ordered comma-separated public task IDs")
    parser.add_argument("--detail", action="store_true", help="Include task text")
    parser.add_argument("--title", help="Local paper title")
    parser.add_argument("--tier", choices=("light", "medium", "full"))
    publish = parser.add_mutually_exclusive_group()
    publish.add_argument("--save", action="store_true", help="Save a local paper")
    publish.add_argument("--draft", action="store_true", help="Freeze once for a run")
    parser.add_argument("--id")
    parser.add_argument("--old")
    parser.add_argument("--new")
    parser.add_argument("--scan")
    parser.add_argument("--workspace")
    parser.add_argument("--agent", choices=AGENTS)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--duplicates", action="store_true")
    parser.add_argument("--last", action="store_true")
    parser.add_argument("--path", action="append", default=[])
    parser.add_argument("--name", action="append", default=[])
    parser.add_argument("--no-open", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.action != "compose" and (
        args.title is not None or args.tier or args.save or args.draft
    ):
        parser.error("--title, --tier, --save and --draft require compose")
    if args.action != "questions" and (
        args.domain is not None or args.query is not None or args.detail
    ):
        parser.error("--domain, --query and --detail require questions")
    if args.tasks is not None and args.action not in ("questions", "compose"):
        parser.error("--tasks requires questions or compose")
    if args.action == "compose" and not args.tasks:
        parser.error("Specify --tasks in relevance order")
    if args.detail and not args.tasks:
        parser.error("Use --tasks with --detail to inspect selected task text")
    if args.tasks is not None and (args.domain is not None or args.query is not None):
        parser.error("Use exact IDs or search filters separately")
    for flag in ("id", "scan", "old", "new"):
        value = getattr(args, flag)
        if value is not None and not value.strip():
            parser.error(f"--{flag} cannot be empty")
    if args.scan is not None:
        if args.action not in ("optimize", "disable", "export-safe"):
            parser.error(
                "--scan selects an existing audit for optimize, disable or export-safe"
            )
        if args.id is not None and args.scan != args.id:
            parser.error("--scan and --id select different scans")
        args.id = args.scan
    if args.action == "restore" and any(
        (
            args.name,
            args.path,
            args.duplicates,
            args.old,
            args.new,
            args.workspace,
            args.agent,
        )
    ):
        parser.error("Select a restore operation with --id, --last or --all")
    if args.apply and args.action not in ("disable", "restore"):
        parser.error("--apply is only available for disable and restore")
    if args.action == "disable" and not (args.duplicates or args.path or args.name):
        parser.error("Specify --duplicates, --name, or --path")
    return parser, args


def _scan_dir(parser, scan_id):
    from scan_history import resolve_scan

    try:
        return resolve_scan(BASE / "health", scan_id)
    except ValueError as exc:
        parser.error(str(exc))


def _audit_for_plan(parser, args):
    from local_io import read_json

    if args.id is not None:
        return read_json(_scan_dir(parser, args.id) / "audit.json")
    import health

    return health.Audit(use_cache=not args.no_cache).run()


def _scan_agent(agent):
    """Use the invoking client, never the set of clients installed on this host."""
    from platform_utils import BENCHMARK_CLIENTS

    if agent:
        return BENCHMARK_CLIENTS[agent]
    signals = {
        "AGY_CLI": "agy",
        "CLAUDECODE": "claude",
        "GEMINI_CLI": "gemini",
        "CODEX_THREAD_ID": "codex",
    }
    hits = [slug for key, slug in signals.items() if os.environ.get(key)]
    return BENCHMARK_CLIENTS[hits[0]] if len(hits) == 1 else "unknown"


def _scan(parser, args):
    import health

    workspace = None
    if args.workspace:
        from platform_utils import scan_path

        ws = scan_path(args.workspace)
        if not ws.is_dir():
            parser.error("Workspace directory does not exist: " + args.workspace)
        workspace = ws.resolve()
    return health.scan_report(
        workspace=workspace,
        use_cache=not args.no_cache,
        report_agent=_scan_agent(args.agent),
    )


def _disable(parser, args):
    import optimize

    audit = _audit_for_plan(parser, args)
    plan = optimize.plan_disable(
        audit, paths=args.path, names=args.name, duplicates=args.duplicates
    )
    try:
        return optimize.apply_disable(plan, BASE / "health") if args.apply else plan
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(f"停用中断，请保留还原记录并用 restore 预览核对。{exc}")


def _restore(parser, args):
    import optimize

    try:
        plan = optimize.plan_restore(
            BASE / "health",
            op_id=args.id,
            last=args.last,
            restore_all=args.all,
        )
        return optimize.apply_restore(plan, BASE / "health") if args.apply else plan
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(f"还原中断，请保留还原记录并核对目录状态。{exc}")


def _export_safe(parser, args):
    import health

    target = _scan_dir(parser, args.id)
    out = health.export_sanitized(target)
    return dict(
        id=target.name,
        safe_report=str(out["report"]),
        safe_audit=str(out["audit"]),
        redacted=True,
        share_notice=(
            "分享版仍含 Skill 和插件名称、记录日期与使用次数，外发前请人工核对。"
        ),
    )


def _run_status(parser, args, progress):
    if not args.id or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", args.id):
        parser.error("Specify the original run ID")
    root = BASE / "runs" / args.id
    if not root.is_dir() or root.resolve() != root:
        parser.error("Unknown run")
    result = progress(root)
    if args.action == "stop" and not result["complete"]:
        flag = root.parent / (".stop-" + args.id)
        try:
            with flag.open("x"):
                pass
        except FileExistsError:
            if not flag.is_file():
                raise
        result["stop_requested"] = True
    return result


def _library(args):
    import papers
    import question_bank as bank
    import web_report

    if args.action == "saved":
        if not args.id:
            return dict(papers=list(bank.saved()))
        spec = bank.load(args.id)
        chosen = spec["chosen"]
        return dict(
            paper=spec, preview=papers.preview(chosen),
            **web_report.paper_review(chosen, profile=spec["profile"]),
        )
    keys = None
    if args.tasks is not None:
        keys = bank.checked([t.strip() for t in args.tasks.split(",")])
    if args.action == "questions":
        if args.domain is not None and args.domain not in papers.PUBLIC_DOMAINS:
            raise ValueError("Unknown domain. Use " + ", ".join(papers.PUBLIC_DOMAINS))
        rows = ([bank.question(k, detail=args.detail) for k in keys] if keys
                else bank.search(args.domain, args.query or ""))
        for row in rows:
            row.update(domain_title=papers.title(row["domain"]),
                       needs_media=papers.tasks_need_media([row["id"]]),
                       needs_network=row["id"] in papers.NETWORK_TASKS)
        return dict(count=len(rows), total=len(bank.ITEMS), questions=rows)
    groups = bank.tiers(keys)
    chosen = groups[args.tier or "full"]
    result = dict(
        tiers={k: papers.preview(v) for k, v in groups.items()},
        preview=papers.preview(chosen),
    )
    if args.save or args.draft:
        spec = bank.store(chosen, args.title or "自选试卷", saved=args.save)
        result.update(profile=spec["profile"], title=spec["title"])
    result.update(
        web_report.paper_review(
            chosen, groups=None if args.tier else groups, profile=result.get("profile")
        )
    )
    return result


def main(argv=None):
    parser, args = _parse_args(argv)
    verify()
    scripts = str(BASE / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import web_report

    if args.action == "scan":
        result = web_report.summary(*_scan(parser, args))
    elif args.action == "env":
        result = web_report.environment(BASE)
    elif args.action == "optimize":
        import optimize

        plan = optimize.build_optimization_plan(_audit_for_plan(parser, args))
        result = dict(scan_id=args.id, **plan)
    elif args.action == "disable":
        result = _disable(parser, args)
    elif args.action == "restore":
        result = _restore(parser, args)
    elif args.action == "models":
        if not args.agent:
            parser.error("Specify the current agent with --agent")
        result = web_report.models(args.agent)
    elif args.action in ("questions", "compose", "saved"):
        try:
            result = _library(args)
        except (OSError, ValueError) as e:
            parser.error(str(e))
    elif args.action == "papers":
        result = web_report.papers_info(include_experimental=args.all)
    elif args.action == "diff":
        result = web_report.diff(old_id=args.old, new_id=args.new)
    elif args.action == "export-safe":
        result = _export_safe(parser, args)
    elif args.action == "history":
        import run_history

        result, _ = run_history.scan(
            run_history.projects(BASE), None, run_history.FILES
        )
    else:
        result = _run_status(parser, args, web_report.progress)
    print("CHAT_RESULT=" + json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
