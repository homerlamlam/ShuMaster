"""Local SkillsBench snapshot. Read a frozen task manifest and check every session."""

import hashlib, re, shutil
from pathlib import Path
import advanced as a
import official as o
import platform_utils
import skill_choice
import domain_bridge
from local_cards import read_card


def input_snapshot(wd, expected=None):
    """Record relative paths and content, including required empty directories."""
    if wd.resolve() != wd.absolute():
        raise ValueError("Unexpected input directory")
    result = {}
    for path in wd.rglob("*"):
        name = path.relative_to(wd).as_posix()
        if (expected is not None and name not in expected) or path.resolve() != path.absolute():
            raise ValueError("Unexpected input path")
        if path.is_dir():
            result[name] = None
        else:
            with path.open("rb") as stream:
                result[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return result


def setup(root, keys=None, native=False, skill=""):
    for k in keys or a.read(root / "frozen.json")["chosen"]:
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
            platform_utils.resolve_venv(root, Path(__file__).resolve().parents[1], "env")
        )
        prompt = (
            o.MOD
            + env_py.as_posix()
            + ". Use only the local files provided for this task. Do not install packages. Work autonomously without asking for follow-up.\n\n"
            + body.strip()
        )
        prompt += skill_choice.instruction(skill)
        if native:
            prompt = prompt.replace(
                "Use the provided Python environment at " + env_py.as_posix(),
                "Use the provided Python environment by calling python from PATH, e.g. python solve.py",
            )
        if native == "agy":
            from antigravity import PROTOCOL

            names = sorted(
                f.name
                for f in src.iterdir()
                if f.name not in ("Dockerfile", "skills", "groundtruth")
            )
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
            a.save(
                root / "preflight" / arm / (k + ".json"),
                dict(
                    count=a.read(root / "evidence" / ("probe" + arm + ".json"))[
                        "count"
                    ],
                    limit=timeout,
                    inputs=inputs,
                    prompt=prompt,
                    prompt_hash=hashlib.sha256(prompt.encode()).hexdigest(),
                ),
            )


def prepare_work(root, arm, k):
    src = root / "source" / k / "environment"
    wd = root / arm / k
    wd.mkdir()
    for f in src.iterdir():
        if f.name in ("Dockerfile", "skills", "groundtruth"):
            continue
        dest = wd / f.name
        if k == "lab-unit-harmonization":
            dest = wd / "environment" / f.name
        if f.is_dir():
            shutil.copytree(f, dest)
        else:
            shutil.copyfile(f, dest)
    if k.startswith("manufacturing-") or k in (
        "exam-block-sequencing",
        "lake-warming-attribution",
        "ada-bathroom-plan-repair",
    ):
        (wd / "output").mkdir(exist_ok=True)
