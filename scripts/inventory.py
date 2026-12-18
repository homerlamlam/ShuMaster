"""Read-only orchestration: local projections for Skillkill and OpenAI plugin-eval."""

import hashlib
import json
import os
import re
import shutil
import subprocess as sp
import tempfile
from pathlib import Path

import bench

BASE = Path(__file__).resolve().parent.parent
TOOLS = Path(os.environ.get("SKILLBENCH_TOOLS", Path.home() / ".cache/skillbench"))
CODEX = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
PERSONAL = [Path.home() / ".agents/skills", CODEX / "skills"]


def project(src, dst):
    seen = set()
    stats = dict(logs=0, events=0, errors=0)
    dst.mkdir()
    with (dst / "events.jsonl").open("w", encoding="utf8") as w:
        for d in ["sessions", "archived_sessions"]:
            for f in (src / d).rglob("*.jsonl"):
                stats["logs"] += 1
                try:
                    with f.open("rb") as inp:
                        for line in inp:
                            if (
                                b'custom_tool_call"' not in line
                                and b'function_call"' not in line
                            ):
                                continue
                            if (
                                b"skill.md" not in line.lower()
                                and b"/scripts/" not in line
                            ):
                                continue
                            try:
                                e = json.loads(line)
                                p = e.get("payload", {})
                                if not isinstance(p, dict) or p.get("type") not in (
                                    "custom_tool_call",
                                    "function_call",
                                ):
                                    continue
                                v = p.get("input", p.get("arguments", ""))
                                if not isinstance(v, str):
                                    continue
                                k = p.get("call_id") or hashlib.sha256(line).hexdigest()
                                if k in seen:
                                    continue
                                seen.add(k)
                                # Keep only short direct path fragments from tool calls.
                                v = re.sub(r"/+", "/", v.replace(chr(92), "/"))
                                fragments = []
                                for m in re.finditer(
                                    r'(?i)(?:[A-Z]:/|/|~/|\$HOME/)(?:[^\s"\x27`<>|;()]{1,250})/(?:SKILL\.md|scripts/[\w.-]+)',
                                    v,
                                ):
                                    prefix = v[
                                        max(0, m.start() - 140) : m.start()
                                    ].split("\n")[-1]
                                    if re.search(
                                        r"(?i)\b(get-content|cat|type|readfile(?:sync)?|open|head|sed|python3?|node)\b",
                                        prefix,
                                    ):
                                        short = (
                                            m[0]
                                            .replace("$HOME", "~")
                                            .replace(Path.home().as_posix(), "~")
                                        )
                                        if re.fullmatch(
                                            r"~/\.(agents|codex)/skills/[\w.-]+/SKILL\.md",
                                            short,
                                        ):
                                            fragments.append("cat " + short)
                                if not fragments:
                                    continue
                                rec = dict(
                                    timestamp=e.get("timestamp"),
                                    type="response_item",
                                    payload=dict(
                                        type="custom_tool_call",
                                        input="\n".join(set(fragments)),
                                    ),
                                )
                                w.write(json.dumps(rec) + "\n")
                                stats["events"] += 1
                            except (ValueError, AttributeError, TypeError):
                                stats["errors"] += 1
                except OSError:
                    stats["errors"] += 1
    return stats


def usage(roots, history):
    with tempfile.TemporaryDirectory() as tmp:
        stats = project(CODEX, Path(tmp) / "sessions") if history else {}
        cmd = [
            "node",
            str(TOOLS / "tools/node_modules/skillkill/bin/skillkill.js"),
            "list",
            "--source",
            "codex",
            "--json",
            "--no-cache",
            "--state-dir",
            tmp,
            "--codex-dir",
            tmp,
        ]
        for d in sorted(roots):
            cmd += ["--path", str(d)]
        env = {
            **os.environ,
            "HOME": str(Path.home()),
            "PATH": str(Path(shutil.which("node")).parent),
        }
        rows = json.loads(sp.check_output(cmd, timeout=180, env=env))["rows"]
        return {Path(p): r for r in rows for p in r["paths"]}, stats


def static(files):
    data = json.dumps([str(p.parent) for p in files]).encode()
    result = sp.check_output(
        [
            "node",
            str(BASE / "scripts/plugin.mjs"),
            str(TOOLS / "openai-plugins/plugins/plugin-eval"),
        ],
        input=data,
        timeout=600,
    )
    return {
        Path(r["dir"]) / "SKILL.md": r for r in map(json.loads, result.splitlines())
    }


def profile(f, cli):
    desc = f.read_text("utf-8-sig", errors="replace")
    m = re.search(r"(?m)^description:\s*([\s\S]*?)(?=\n(?:\S)|\Z)", desc)
    detail = " ".join(m[1].strip(' "|>\x27-').split()) if m else ""
    group = (
        "个人"
        if f.parent.parent in PERSONAL
        else ("系统" if f.parent.parent.name == ".system" else "插件")
    )
    plugin = (
        f.parent.parents[2].name
        if group == "插件" and len(f.parent.parents) > 2
        else ""
    )
    return dict(
        name=f.parent.name,
        group=group,
        plugin=plugin,
        cli=f in cli,
        path=str(f),
        description=detail[:420],
        links=sorted(set(re.findall(r"\.\./([\w-]+)/SKILL\.md", desc))),
        hash=hashlib.sha256(f.read_bytes()).hexdigest(),
    )


def inventory(manifest=None, history=True):
    cli = bench.catalog(Path.cwd())
    files = cli.copy()
    if manifest:
        files = {
            Path(x).absolute() for x in json.loads(manifest.read_text("utf-8-sig"))
        }
        if any(f.name != "SKILL.md" or not f.is_file() for f in files):
            raise ValueError("Invalid manifest")
    files.update(f.absolute() for d in PERSONAL for f in d.glob("*/SKILL.md"))
    active = sorted(files)
    people = {p.parent.parent for p in active if p.parent.parent in PERSONAL}
    uses, stats = usage(people, history) if people else ({}, {})
    scores = static(active)
    rows = []
    for p in active:
        r = profile(p, cli)
        u = uses.get(p)
        r.update({k: v for k, v in scores.get(p, {}).items() if k != "dir"})
        r.update(
            reads=u["codex_usage_count"] if u and history else None,
            last=u.get("last_used") if u and history else None,
            fingerprint=next(
                (x["fingerprint"] for x in u["installs"] if Path(x["path"]) == p), None
            )
            if u
            else None,
        )
        rows.append(r)
    return dict(
        rows=rows, history=stats, cli=len(cli), source="manifest" if manifest else "cli"
    )
