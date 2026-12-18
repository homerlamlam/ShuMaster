"""Codex catalog + Agent Skill Eval native Codex harness. No auth files copied."""

import hashlib
import json
import re
import shutil
import subprocess as sp
import tempfile
import time
from pathlib import Path


def catalog(cwd, flags=()):
    raw = sp.check_output(
        [shutil.which("codex"), "debug", "prompt-input", *flags, "probe"],
        cwd=cwd,
        stderr=sp.DEVNULL,
        timeout=50,
    )

    def strings(x):
        if isinstance(x, str):
            yield x
        elif isinstance(x, (dict, list)):
            for v in x.values() if isinstance(x, dict) else x:
                yield from strings(v)

    text = "\n".join(
        s for s in strings(json.loads(raw)) if "(file: " in s or "Skill roots" in s
    )
    roots = dict(re.findall(r"`(r\d+)` = `([^`]+)`", text))
    files = set()
    for rel in re.findall(r"\(file: (.+?/SKILL.md)\)", text):
        k, _, rest = rel.partition("/")
        p = Path(roots[k]) / rest if k in roots else Path(rel)
        if p.is_file():
            files.add(p.absolute())
    if not files and "(file: " in text:
        raise ValueError("Codex catalog unavailable")
    return files


def override(files):
    if not files:
        return []
    parts = [
        "{path=" + json.dumps(f.as_posix(), ensure_ascii=False) + ",enabled=false}"
        for f in files
    ]
    return ["-c", "skills.config=[" + ",".join(parts) + "]"]


def grade(text, expected):
    try:
        x = json.loads(text.strip().removeprefix("```json").removesuffix("```").strip())
        return [
            k
            for k, v in expected.items()
            if isinstance(x, dict) and k in x and json.dumps(x.get(k)) == json.dumps(v)
        ]
    except ValueError:
        return []


def valid_answer(answer):
    try:
        return isinstance(
            json.loads(
                answer.strip().removeprefix("```json").removesuffix("```").strip()
            ),
            dict,
        )
    except ValueError:
        return False


def compare(path, task, out, model, index, modes=None):
    from agent_skill_eval.harnesses import CodexHarness

    results = []
    with tempfile.TemporaryDirectory(dir=out.resolve().parent) as tmp:
        cwd = Path(tmp)
        (cwd / "case.js").write_text(task["source"], encoding="utf8")
        all_files = catalog(cwd)
        own = {f for f in all_files if f.parent.name == "skillbench"}
        if (
            path not in all_files
            or sum(p.parent.name == path.parent.name for p in all_files) != 1
        ):
            raise ValueError("Target unavailable or ambiguous in CLI")
        engine = CodexHarness(
            cwd, model=model, sandbox="read-only", reasoning_effort="medium"
        )
        order = ["off", "natural", "explicit"]
        for mode in modes or (order if index % 2 == 0 else order[::-1]):
            excluded = own | ({path} if mode == "off" else set())
            flags = override(excluded)
            if catalog(cwd, flags) != all_files - excluded:
                raise ValueError("catalog mismatch")
            prompt = (
                (
                    "First read the file "
                    + path.as_posix()
                    + " via Get-Content or cat and follow its instructions. "
                    if mode == "explicit"
                    else ""
                )
                + task["prompt"]
                + " The complete case.js is provided inline. Do not search for other source files.\n"
                + task["source"]
            )
            if task.get("kind") == "decision":
                request = (
                    (
                        "先通过 Get-Content -Raw 或 cat 读取 "
                        + path.as_posix()
                        + " ，仅参考其中相关信息。"
                    )
                    if mode == "explicit"
                    else ""
                )
                prompt = request + task["prompt"]
            cmd = engine.build_command(prompt, cwd)
            cmd[0] = shutil.which("codex")
            start = time.perf_counter()
            r = sp.run(
                cmd[:-1] + ["--ephemeral", *flags, cmd[-1]],
                cwd=cwd,
                capture_output=True,
                stdin=sp.DEVNULL,
                timeout=200,
            )
            seconds = round(time.perf_counter() - start, 2)
            raw = r.stdout.decode("utf8", "replace")
            if r.returncode or "turn.completed" not in raw:
                raise RuntimeError("Codex execution failed")
            _, usage = engine.parse_output(raw, "")
            items = [
                e["item"]
                for e in map(json.loads, raw.splitlines())
                if e.get("type") == "item.completed"
            ]
            commands = [
                x["command"]
                for x in items
                if x.get("type") == "command_execution" and x.get("exit_code") == 0
            ]
            answer = next(
                (
                    x["text"]
                    for x in reversed(items)
                    if x.get("type") == "agent_message"
                ),
                "",
            )
            hits = grade(answer, task["expected"])
            read = any(
                path.parent.name.lower() + "/skill.md"
                in re.sub("/+", "/", c.lower().replace(chr(92), "/"))
                for c in commands
            )
            row = dict(
                name=path.parent.name,
                mode=mode,
                task=task["id"],
                model=model,
                seconds=seconds,
                passed=len(hits),
                checks=len(task["expected"]),
                hits=hits,
                valid=valid_answer(answer),
                answer=answer[:450],
                read=read,
                commands=len(commands),
                input=usage.input_tokens,
                cached=usage.cached_tokens,
                output=usage.output_tokens,
                hash=hashlib.sha256(path.read_bytes()).hexdigest(),
                catalog_checked=True,
            )
            print(
                row["name"],
                mode,
                seconds,
                "seconds",
                len(hits),
                "checks passed",
                flush=True,
            )
            with out.open("a", encoding="utf8") as w:
                w.write(json.dumps(row) + "\n")
            results.append(row)
    return results
