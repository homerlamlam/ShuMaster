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
        "Missing release file: " + name
        + " (if using sparse checkout, disable it for benchmarks or download a fresh release zip)"
    )


def _release_files(root, allow_sparse):
    """Inspect each parent once. Never traverse a link outside the release."""
    directories = {}
    for name, digest in json.loads((root / "manifest.json").read_bytes()).items():
        if "\\" in name or ":" in name or "\x00" in name or any(
            part in ("", ".", "..") for part in name.split("/")
        ):
            raise RuntimeError("Changed release file: " + name)
        directory, _, leaf = name.rpartition("/")
        directories.setdefault(directory, {})[leaf] = (name, digest)

    checked = {"": str(root)}

    def safe_stat(path, info):
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            if not Path(path).resolve(strict=True).is_relative_to(root):
                raise RuntimeError("Changed release file: " + str(path))
            return os.stat(path)
        return info

    def directory_path(key):
        if key not in checked:
            parent, _, leaf = key.rpartition("/")
            source = directory_path(parent)
            path = os.path.join(source, leaf) if source else None
            try:
                if path and not stat.S_ISDIR(safe_stat(path, os.lstat(path)).st_mode):
                    path = None
            except FileNotFoundError:
                path = None
            checked[key] = path
        return checked[key]

    for key, wanted in directories.items():
        optional = allow_sparse and key.partition("/")[0] in ("source", "research")
        folder = directory_path(key)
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
                info = entries[leaf].stat(follow_symlinks=False) if leaf in entries else os.lstat(path)
                info = safe_stat(path, info)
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
                "Changed release file: " + name
                + " (if caused by Git CRLF conversion, set git config core.autocrlf false and re-clone or download a fresh release zip)"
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", default="scan",
                        choices=("scan", "models", "papers", "history", "status", "stop", "diff", "export-safe", "env", "optimize", "disable", "restore"))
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
    verify()
    scripts = str(BASE / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import web_report

    def _resolve_scan_dir(scan_id=None):
        health_dir = BASE / "health"
        if scan_id:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", scan_id):
                parser.error("Invalid scan ID")
            target = health_dir / scan_id
            if not target.is_dir() or target.resolve().parent != health_dir.resolve() or not (target / "audit.json").is_file():
                parser.error("Unknown scan ID")
            return target
        scans = sorted(
            (p for p in health_dir.iterdir() if p.is_dir() and (p / "audit.json").is_file()),
            key=lambda p: p.name,
        ) if health_dir.is_dir() else []
        if not scans:
            parser.error("No completed health scans found")
        return scans[-1]

    if args.action == "scan":
        import health
        workspace = None
        if args.workspace:
            from platform_utils import scan_path
            ws = scan_path(args.workspace)
            if not ws.is_dir():
                parser.error("Workspace directory does not exist: " + args.workspace)
            workspace = ws.resolve()
        folder, audit = health.scan_report(workspace=workspace, use_cache=not args.no_cache)
        result = web_report.summary(folder, audit)
    elif args.action == "env":
        result = web_report.environment(BASE)
    elif args.action == "optimize":
        import health, optimize
        from local_io import read_json
        health_dir = BASE / "health"
        has_scan = bool(args.scan or (args.id and args.action == "optimize"))
        if has_scan:
            target = _resolve_scan_dir(args.scan or args.id)
            audit = read_json(target / "audit.json")
            scan_id = target.name
        else:
            audit = health.Audit(use_cache=not args.no_cache).run()
            scan_id = None
        plan = optimize.build_optimization_plan(audit)
        result = dict(scan_id=scan_id, **plan)
    elif args.action == "disable":
        import health, optimize
        from local_io import read_json
        if not (args.duplicates or args.path or args.name):
            parser.error("Specify --duplicates, --name, or --path")
        if args.scan or args.id:
            target = _resolve_scan_dir(args.scan or args.id)
            audit = read_json(target / "audit.json")
        else:
            audit = health.Audit(use_cache=not args.no_cache).run()
        plan = optimize.plan_disable(
            audit, paths=args.path, names=args.name, duplicates=args.duplicates
        )
        try:
            result = optimize.apply_disable(plan, BASE / "health") if args.apply else plan
        except (OSError, ValueError, RuntimeError) as exc:
            parser.error(f"停用中断，请保留还原记录并用 restore 预览核对。{exc}")
    elif args.action == "restore":
        import optimize
        try:
            plan = optimize.plan_restore(
                BASE / "health",
                op_id=args.id,
                last=args.last,
                restore_all=args.all,
            )
            result = optimize.apply_restore(plan, BASE / "health") if args.apply else plan
        except (OSError, ValueError, RuntimeError) as exc:
            parser.error(f"还原中断，请保留还原记录并核对目录状态。{exc}")
    elif args.action == "models":
        if not args.agent:
            parser.error("Specify the current agent with --agent")
        result = web_report.models(args.agent)
    elif args.action == "papers":
        result = web_report.papers_info(include_experimental=args.all)
    elif args.action == "diff":
        result = web_report.diff(old_id=args.old, new_id=args.new)
    elif args.action == "export-safe":
        import health
        target = _resolve_scan_dir(args.id)
        out = health.export_sanitized(target)
        result = dict(
            id=target.name,
            safe_report=str(out["report"]),
            safe_audit=str(out["audit"]),
            redacted=True,
            share_notice="分享版仍含 Skill 和插件名称、记录日期与使用次数，外发前请人工核对。",
        )
    elif args.action == "history":
        import run_history
        result, _ = run_history.scan(run_history.projects(BASE), None, run_history.FILES)
    else:
        if not args.id or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", args.id):
            parser.error("Specify the original run ID")
        root = BASE / "runs" / args.id
        if not root.is_dir() or root.resolve() != root:
            parser.error("Unknown run")
        result = web_report.progress(root)
        if args.action == "stop" and not result["complete"]:
            flag = root.parent / (".stop-" + args.id)
            try:
                with flag.open("x"):
                    pass
            except FileExistsError:
                if not flag.is_file():
                    raise
            result["stop_requested"] = True
    print("CHAT_RESULT=" + json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
