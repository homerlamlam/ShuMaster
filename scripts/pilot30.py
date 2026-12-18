"""Local SkillsBench snapshot. Read a frozen task manifest and check every session."""

from pathlib import Path
import argparse, hashlib, concurrent.futures, os, re, shutil, time
import advanced as a
import official as o


def setup(root, keys=None, native=False):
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


def run(root, workers):
    for key in [
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ]:
        os.environ[key] = "1"
    keys = a.read(root / "frozen.json")["chosen"]
    jobs = [
        (k, arm)
        for i, k in enumerate(keys)
        for arm in (("on", "off") if i % 2 == 0 else ("off", "on"))
        if not (root / "trace" / arm / (k + ".jsonl")).exists()
    ]
    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        results = [pool.submit(a.solve, root, k, arm) for k, arm in jobs]
        for f in concurrent.futures.as_completed(results):
            try:
                f.result()
            except Exception as e:
                print(type(e).__name__, str(e)[:170], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--setup", action="store_true")
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    root = args.root.resolve()
    if args.setup:
        setup(root)
    run(root, args.workers)
