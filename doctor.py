"""Local tools for the user's agent. No listener, browser or model call on scan."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

BASE = Path(__file__).resolve().parent
AGENTS = ("agy", "claude", "codex", "gemini")


def verify():
    for name, digest in json.loads((BASE / "manifest.json").read_bytes()).items():
        p = BASE / name
        if (
            not p.resolve().is_relative_to(BASE)
            or hashlib.sha256(p.read_bytes()).hexdigest() != digest
        ):
            raise RuntimeError("Changed release file: " + name)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", default="scan",
                        choices=("scan", "models", "papers", "history", "status", "stop", "diff"))
    parser.add_argument("--id")
    parser.add_argument("--old")
    parser.add_argument("--new")
    parser.add_argument("--agent", choices=AGENTS)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--no-open", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    verify()
    sys.path.insert(0, str(BASE / "scripts"))
    import web_report
    if args.action == "scan":
        import health
        folder = health.scan()
        result = web_report.summary(folder)
    elif args.action == "models":
        if not args.agent:
            parser.error("Specify the current agent with --agent")
        result = web_report.models(args.agent)
    elif args.action == "papers":
        result = web_report.papers_info(include_experimental=args.all)
    elif args.action == "diff":
        result = web_report.diff(old_id=args.old, new_id=args.new)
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
