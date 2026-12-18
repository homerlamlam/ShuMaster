"""ShuMaster entry point for a local agent. No model execution during the initial scan."""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import build_opener, ProxyHandler

BASE = Path(__file__).resolve().parent


def verify():
    import hashlib

    for name, digest in json.loads((BASE / "manifest.json").read_bytes()).items():
        p = BASE / name
        if (
            not p.resolve().is_relative_to(BASE)
            or hashlib.sha256(p.read_bytes()).hexdigest() != digest
        ):
            raise RuntimeError("Changed release file: " + name)


def open_report(folder, show=True):
    marker = folder / "session.url.txt"
    flags = (0x00000008 | 0x00000200) if os.name == "nt" else 0
    with (folder / "service.log").open("ab") as log:
        child = subprocess.Popen(
            [sys.executable, "-B", str(BASE / "doctor.py"), "--serve", folder.name],
            cwd=BASE,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            creationflags=flags,
            start_new_session=os.name != "nt",
        )
    client = build_opener(ProxyHandler({}))
    for _ in range(160):
        if child.poll() is not None:
            break
        time.sleep(0.1)
        if not marker.is_file():
            continue
        link = marker.read_text("ascii").strip()
        if not re.fullmatch(r"http://127\.0\.0\.1:\d+/[\w-]{40,50}/", link):
            continue
        try:
            with client.open(link + "state", timeout=2) as resp:
                if resp.status != 200:
                    continue
        except OSError:
            continue
        print("LOCAL_REPORT=" + link, flush=True)
        if show:
            try:
                if os.name == "nt":
                    os.startfile(link)
                else:
                    import webbrowser

                    webbrowser.open(link)
            except OSError:
                pass
        return link
    raise RuntimeError(
        "Local service did not start. Check " + str(folder / "service.log")
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--no-open", action="store_true")
    p.add_argument("--serve", help=argparse.SUPPRESS)
    args = p.parse_args()
    verify()
    sys.path.insert(0, str(BASE / "scripts"))
    if args.serve:
        if not re.fullmatch(r"\d{8}-\d{6}-[a-f0-9]{5}", args.serve):
            p.error("Invalid report id")
        import web_report

        web_report.serve(BASE / "health" / args.serve)
        return
    import health

    folder = health.scan()
    open_report(folder, not args.no_open)


if __name__ == "__main__":
    main()
