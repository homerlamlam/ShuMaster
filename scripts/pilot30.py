"""Local SkillsBench snapshot. Read a frozen task manifest and check every session."""

import hashlib, re, shutil
import advanced as a
import official as o
import skill_choice


def setup(root, keys=None, native=False, skill=""):
    for k in keys or a.read(root / "frozen.json")["chosen"]:
        src = root / "source" / k / "environment"
        meta, body = (o.BANK / (k + ".md")).read_text("utf8").split("---", 2)[1:]
        timeout = int(
            float(re.search(r"(?m)^agent:\s*\n\s*timeout_sec: ([0-9.]+)", meta)[1])
        )
        prompt = (
            o.MOD
            + (root / "env/Scripts/python.exe").as_posix()
            + ". Use only the local files provided for this task. Do not install packages. Work autonomously without asking for follow-up.\n\n"
            + body.strip()
        )
        prompt += skill_choice.instruction(skill)
        if native:
            prompt = prompt.replace(
                "Use the provided Python environment at "
                + (root / "env/Scripts/python.exe").as_posix(),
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
        for arm in ["on", "off"]:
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
            a.save(
                root / "preflight" / arm / (k + ".json"),
                dict(
                    count=a.read(root / "evidence" / ("probe" + arm + ".json"))[
                        "count"
                    ],
                    limit=timeout,
                    prompt=prompt,
                    prompt_hash=hashlib.sha256(prompt.encode()).hexdigest(),
                ),
            )

        def hashes(arm):
            wd = root / arm / k
            return {
                str(p.relative_to(wd)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in wd.rglob("*")
                if p.is_file()
            }

        if hashes("on") != hashes("off"):
            raise ValueError(k)
