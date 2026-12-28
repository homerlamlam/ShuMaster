"""Cross-platform local task prompt and pytest evaluation of bundled SkillsBench
verifiers."""

import os
import shutil
import subprocess as sp
import time
from pathlib import Path

if __package__:
    from .grade_records import (
        cached_grade,
        case_results,
        field_measurement,
        pytest_score,
        pytest_success,
        read_tests,
    )
    from .local_io import file_hash as digest
    from .local_io import read_json as load
    from .local_io import write_json as save
else:
    from grade_records import (
        cached_grade,
        case_results,
        field_measurement,
        pytest_score,
        pytest_success,
        read_tests,
    )
    from local_io import file_hash as digest
    from local_io import read_json as load
    from local_io import write_json as save

# The offline field and video audits also use these I/O aliases.
__all__ = ("BANK", "MOD", "digest", "load", "save", "verify")

BANK = Path(__file__).resolve().parents[1] / "cards"
_PORT_LABEL = "Windows native port." if os.name == "nt" else "Local native port."
MOD = (
    f"{_PORT_LABEL} Both /app and /root in the task refer to your current "
    "working directory; use relative paths. Work only here, "
    "except reading installed skill instructions. "
    "Do not access tests, external solutions, network services, "
    "other workspaces or credentials. Do not call other agents. "
    "Save actual deliverables in this directory. "
    "Use the provided Python environment at "
)


def _prepare_verifier(name, src, wd, dest, engine):
    if name.startswith(("pub-dev-live-", "pub-dev-swt-")):
        shutil.copyfile(
            Path(__file__).with_name("dev_checks.py"), dest / "dev_checks.py"
        )
    for f in src.iterdir():
        if f.suffix == ".py":
            code = f.read_text("utf8")
            for key, path in [("/app/", wd), ("/root/", wd), ("/verifier", dest)]:
                code = code.replace(
                    key, path.as_posix() + ("/" if key.endswith("/") else "")
                )
            code = code.replace('"/root"', '"' + wd.as_posix() + '"')
            if engine is not None and f.name == "test_outputs.py":
                code = engine
            (dest / f.name).write_text(code, encoding="utf8")
        if f.suffix in (".json", ".csv"):
            shutil.copyfile(f, dest / f.name)


def _run_tests(name, python, wd, dest):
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
    output = r.stdout + r.stderr
    (dest / "log.txt").write_bytes(output)
    if r.returncode not in (0, 1) or not log.exists():
        raise RuntimeError(name + ": " + output.decode("utf8", "replace")[-440:])
    return r.returncode == 0


def _read_results(name, dest, success):
    results = read_tests(dest)
    if any(
        any(
            k in node.get("message", "")
            for k in ("ModuleNotFoundError", "ImportError", "PySCIPOpt is required")
        )
        for node in results.iter("error")
    ):
        raise RuntimeError("Missing verifier dependency " + name)
    cases = case_results(results)
    if success != pytest_success(cases):
        raise ValueError("Pytest result disagrees with XML: " + name)
    return results, cases


def verify(out, name, *, source, python):
    engine = None
    if name.startswith("field-"):
        import field_bundle

        engine = field_bundle.verifier(name, source)
    wd = out / "work" / name
    dest = out / "checks" / name
    dest.mkdir(exist_ok=True, parents=True)
    if (dest / "score.json").exists():
        cached = cached_grade(dest, source / "test_outputs.py")
        if cached is None:
            raise ValueError("Incomplete cached grade: " + name)
        return cached
    # grade30 archives partial directories. A direct caller must use a fresh one.
    if (dest / "tests.xml").exists():
        raise ValueError("Incomplete previous verification: " + name)
    _prepare_verifier(name, source, wd, dest, engine)
    start = time.time()
    success = _run_tests(name, python, wd, dest)
    results, cases = _read_results(name, dest, success)
    passed = sum(status == "pass" for status in cases.values())
    score = pytest_score(name, passed, len(cases), success)
    info = {
        "passed": passed,
        "tests": len(cases),
        "score": score,
        "start": start,
        "end": time.time(),
        "verifier": digest(source / "test_outputs.py"),
    }
    if engine is not None:
        # The single pytest case verifies delivery. Quality is measured independently.
        measurement = field_measurement(results, passed, len(cases))
        info["field"] = measurement
        score = info["score"] = measurement["points"] / 100
    save(dest / "score.json", info)
    print(name, score, passed, len(cases), flush=True)
    return info
