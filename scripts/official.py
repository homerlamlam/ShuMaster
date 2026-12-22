"""Windows task prompt and local evaluation of the bundled SkillsBench verifiers."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import time

BANK = Path(__file__).resolve().parents[1] / "cards"
_PORT_LABEL = "Windows native port." if os.name == "nt" else "Local native port."
MOD = f"{_PORT_LABEL} Both /app and /root in the task refer to your current working directory; use relative paths. Work only here, except reading installed skill instructions. Do not access tests, external solutions, network services, other workspaces or credentials. Do not call other agents. Save actual deliverables in this directory. Use the provided Python environment at "


def load(p):
    return json.loads(p.read_text("utf-8-sig"))


def save(p, x):
    f = p.with_suffix(".tmp")
    f.write_text(json.dumps(x, ensure_ascii=False, indent=1), encoding="utf8")
    f.replace(p)


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def verify(out, name, *, source, python):
    import xml.etree.ElementTree as ET

    src = source
    field = name.startswith("field-")
    if field:
        import field_bundle
        engine = field_bundle.verifier(name, src)
    wd = out / "work" / name
    dest = out / "checks" / name
    dest.mkdir(exist_ok=True, parents=True)
    if (dest / "score.json").exists():
        cached = load(dest / "score.json")
        if digest(src / "test_outputs.py") != cached["verifier"]:
            raise ValueError("Changed verifier: " + name)
        return cached
    for f in src.iterdir():
        if f.suffix == ".py":
            code = f.read_text("utf8")
            for key, path in [("/app/", wd), ("/root/", wd), ("/verifier", dest)]:
                code = code.replace(
                    key, path.as_posix() + ("/" if key.endswith("/") else "")
                )
            code = code.replace('"/root"', '"'+wd.as_posix()+'"')
            if field and f.name == "test_outputs.py":
                code = engine
            (dest / f.name).write_text(code, encoding="utf8")
        if f.suffix in (".json",".csv"):
            shutil.copyfile(f, dest / f.name)
    start = time.time()
    log = dest / "tests.xml"
    env = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTHONUTF8": "1"}
    env.pop("PYTHONPATH", None)
    env.pop("PYTEST_ADDOPTS", None)
    # On Windows, -c NUL can make pytest traverse ancestors up to the drive root.
    config = dest / "pytest.ini"
    config.write_text("[pytest]\n", encoding="utf8")
    r = sp.run(
        [
            str(python),
            "-I",
            "-X",
            "utf8",
            "-B",
            "-m",
            "pytest",
            "-c",
            str(config),
            "--rootdir=" + str(dest),
            "--noconftest",
            "--disable-warnings",
            "-p",
            "no:cacheprovider",
            "--junitxml=" + str(log),
            str(dest / "test_outputs.py"),
            "-q",
        ],
        cwd=wd,
        env=env,
        capture_output=True,
        check=False,
        timeout=900,
    )
    (dest / "log.txt").write_bytes(r.stdout + r.stderr)
    if r.returncode not in (0, 1) or not log.exists():
        raise RuntimeError(
            name + ": " + (r.stdout + r.stderr).decode("utf8", "replace")[-440:]
        )
    cases = list(ET.parse(log).iter("testcase"))
    passed = sum(
        not any(c.find(x) is not None for x in ("failure", "error", "skipped"))
        for c in cases
    )
    if any(
        any(
            k in node.get("message", "")
            for k in ("ModuleNotFoundError", "ImportError", "PySCIPOpt is required")
        )
        for node in ET.parse(log).iter("error")
    ):
        raise RuntimeError("Missing verifier dependency " + name)
    if not cases or all(c.find("skipped") is not None for c in cases):
        raise ValueError("No active checks: " + name)
    score = (
        round(passed / len(cases), 3)
        if name in ("dialogue-parser","lab-unit-harmonization")
        else int(r.returncode == 0)
    )
    info = {
        "passed": passed,
        "tests": len(cases),
        "score": score,
        "start": start,
        "end": time.time(),
        "verifier": digest(src / "test_outputs.py"),
    }
    if field:
        # The single pytest case verifies delivery. Quality is measured independently.
        properties = ET.parse(log).findall(".//property[@name='field']")
        if len(properties) != 1 or len(cases) != 1 or cases[0].find("error") is not None:
            raise RuntimeError("Missing field measurements: " + name)
        measurement = json.loads(properties[0].attrib["value"])
        if not 0 <= measurement["points"] <= 100 or not all(
            0 <= v <= 100 for v in measurement["metrics"].values()
        ) or bool(measurement["metrics"]) != bool(passed):
            raise ValueError("Invalid field measurements: " + name)
        info["field"] = measurement
        score = info["score"] = measurement["points"] / 100
    save(dest / "score.json", info)
    print(name, score, passed, len(cases), flush=True)
    return info
