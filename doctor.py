"""Local tools for the user's agent. No listener, browser or model call on scan."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

BASE = Path(__file__).resolve().parent
AGENTS = ("agy", "claude", "codex", "gemini")


def verify(allow_sparse=True):
    for name, digest in json.loads((BASE / "manifest.json").read_bytes()).items():
        p = BASE / name
        if not p.resolve().is_relative_to(BASE):
            raise RuntimeError("Changed release file: " + name)
        if not p.is_file():
            if allow_sparse and name.startswith(("source/", "research/")):
                continue
            raise RuntimeError(
                "Missing release file: "
                + name
                + " (if using sparse checkout, disable it for benchmarks or download a fresh release zip)"
            )
        if hashlib.sha256(p.read_bytes()).hexdigest() != digest:
            raise RuntimeError(
                "Changed release file: "
                + name
                + " (if caused by Git CRLF conversion, set `git config core.autocrlf false` and re-clone or download a fresh release zip)"
            )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", default="scan",
                        choices=("scan", "models", "papers", "history", "status", "stop", "diff", "export-safe"))
    parser.add_argument("--id")
    parser.add_argument("--old")
    parser.add_argument("--new")
    parser.add_argument("--workspace")
    parser.add_argument("--agent", choices=AGENTS)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--no-open", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    verify()
    sys.path.insert(0, str(BASE / "scripts"))
    import web_report
    if args.action == "scan":
        import health
        workspace = None
        if args.workspace:
            ws = Path(args.workspace)
            if not ws.is_dir():
                parser.error("Workspace directory does not exist: " + args.workspace)
            workspace = ws.resolve()
        folder = health.scan(workspace=workspace) if workspace else health.scan()
        result = web_report.summary(folder)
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
        health_dir = BASE / "health"
        if args.id:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", args.id):
                parser.error("Invalid scan ID")
            target = health_dir / args.id
            if not target.is_dir() or target.resolve().parent != health_dir.resolve() or not (target / "audit.json").is_file():
                parser.error("Unknown scan ID")
        else:
            scans = sorted(
                (p for p in health_dir.iterdir() if p.is_dir() and (p / "audit.json").is_file()),
                key=lambda p: p.name,
            ) if health_dir.is_dir() else []
            if not scans:
                parser.error("No completed health scans found")
            target = scans[-1]
        out = health.export_sanitized(target)
        result = dict(
            id=target.name,
            safe_report=str(out["report"]),
            safe_audit=str(out["audit"]),
            redacted=True,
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
            if not flag.exists():
                with flag.open("x"):
                    pass
            result["stop_requested"] = True
    print("CHAT_RESULT=" + json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
