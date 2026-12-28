"""Local SkillsBench snapshot. Read a frozen task manifest and check every session."""

import hashlib
import re
from pathlib import Path

import domain_bridge
import official as o
import platform_utils
import skill_choice
from local_cards import read_card
from local_io import read_json, write_json
from trial_work import input_snapshot, prepare_work, source_files


def setup(root, keys=None, native=False, skill=""):
    for k in keys or read_json(root / "frozen.json")["chosen"]:
        src = root / "source" / k / "environment"
        if k in domain_bridge.TASKS:
            body = (src.parent / "prompt.txt").read_text("utf8")
            timeout = 1800
        else:
            meta, body = read_card(o.BANK / (k + ".md")).split("---", 2)[1:]
            timeout = int(
                float(re.search(r"(?m)^agent:\s*\n\s*timeout_sec: ([0-9.]+)", meta)[1])
            )
        env_py = platform_utils.venv_python(
            platform_utils.resolve_venv(
                root, Path(__file__).resolve().parents[1], "env"
            )
        )
        # SWT-Bench asks for a test as the deliverable. Only the external
        # verification suite stays off limits, including during local checks.
        prefix = o.MOD
        if k.startswith("pub-dev-swt-"):
            prefix = prefix.replace(
                "Do not access tests,", "Do not access hidden tests,"
            )
        prompt = (
            prefix
            + env_py.as_posix()
            + ". Use only the local files provided for this task. "
            "Do not install packages. "
            "Work autonomously without asking for follow-up.\n\n"
            + body.strip()
        )
        prompt += skill_choice.instruction(skill)
        if native:
            prompt = prompt.replace(
                "Use the provided Python environment at " + env_py.as_posix(),
                "Use the provided Python environment by calling python "
                "from PATH, e.g. python solve.py",
            )
        if native == "agy":
            from antigravity import PROTOCOL

            names = sorted(f.name for f in source_files(src))
            files = (
                "environment/" if k == "lab-unit-harmonization" else ", ".join(names)
            )
            prompt = (
                PROTOCOL + "Local task inputs: " + (files or "(none)") + "\n" + prompt
            )
        first = None
        for arm in ["on", "off"]:
            prepare_work(root, arm, k)
            inputs = input_snapshot(root / arm / k)
            if first is not None and first != inputs:
                raise ValueError(k)
            first = inputs
            write_json(
                root / "preflight" / arm / (k + ".json"),
                dict(
                    count=read_json(root / "evidence" / ("probe" + arm + ".json"))[
                        "count"
                    ],
                    limit=timeout,
                    inputs=inputs,
                    prompt=prompt,
                    prompt_hash=hashlib.sha256(prompt.encode()).hexdigest(),
                ),
            )
