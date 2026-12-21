"""Only executed in the ephemeral guest."""
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

cfg = json.loads(Path("config").read_bytes())
if "variants" in cfg:
    import shutil
    results = {}
    root = Path(cfg.get("cwd", "/app")).resolve()
    pristine = Path("/work/pristine")
    root.rename(pristine)
    for label in cfg.pop("variants"):
        if cfg.get("browser"):
            os.environ["DEV_PORT"] = str(8765 + len(results))
        shutil.copytree(pristine, root)
        shutil.copytree("/variants/" + label, root, dirs_exist_ok=True)
        Path("config").write_text(json.dumps(cfg))
        child = subprocess.run(["python3", "/work/start.py"], capture_output=True, text=True)
        if child.returncode:
            raise RuntimeError(child.stderr[-1100:])
        results[label] = json.loads(child.stdout.split("DEV_DONE ")[-1])
        shutil.rmtree(root)
        for path in (Path("/work/.local"), Path("/work/.cache")):
            if path.exists():
                shutil.rmtree(path)
    print("DEV_DONE " + json.dumps(results))
    sys.exit()
os.environ.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", PYTHONHASHSEED="0",
                  PIP_NO_INDEX="1", PIP_NO_BUILD_ISOLATION="0", PIP_BREAK_SYSTEM_PACKAGES="1",
                  PIP_USER="1", PATH="/work/.local/bin:" + os.environ["PATH"])
os.chdir(cfg.get("cwd", "/app"))
if cfg.get("sql"):
    import sql_check
    print("DEV_DONE " + json.dumps(sql_check.run()))
    sys.exit()
if cfg.get("ci"):
    import shutil
    for folder in ("ci", "deployments", "automation"):
        for f in Path(folder, "properties").glob("*.properties.json"):
            shutil.copyfile(f, Path(folder, f.name))
    if Path("ci/python-fastapi.yml").is_file():
        shutil.copyfile("ci/python-fastapi.yml", "ci/fastapi.yml")
if cfg.get("compiler"):
    os.environ["PATH"] = "/usr/local/bin:" + os.environ["PATH"]
    commands = ["rustc", "g++"] if cfg["compiler"] == "rust" else ["gcc", "make"]
    for command in commands:
        subprocess.run([command, "--version"], check=True, stdout=subprocess.DEVNULL)
    if cfg["compiler"] == "c":
        build = subprocess.run(["make", "-j1", "-C", "pmars-0.9.5/src"], stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True)
        if build.returncode:
            print(build.stdout[-650:], file=sys.stderr)
if cfg.get("vendor"):
    os.environ["PYTHONPATH"] = os.getcwd() + ":/vendor"
if cfg.get("nextjs"):
    from next_check import start
    start(cfg["nextjs"])
for cmd in cfg.get("before", []):
    subprocess.run(cmd, check=True)
if cfg.get("export"):
    print("DEV_DONE " + json.dumps({f: Path(f).read_text() for f in cfg["export"]}))
    sys.exit()
args = ["python3", "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider",
        "-o", "addopts=", "--junitxml=/tmp/result.xml", *cfg.get("tests", ["/tests/test_outputs.py"])]
p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
if p.returncode not in (0, 1) or not Path("/tmp/result.xml").exists():
    raise RuntimeError(p.stdout[-1200:])
cases = ET.parse("/tmp/result.xml").findall(".//testcase")
failed = [x.get("name") for x in cases if len(x)]
passed = len(cases) - len(failed)
errors = [x.find("error") for x in cases if x.find("error") is not None]
missing_page = cfg.get("browser") and not Path("/app/output/index.html").is_file()
if not cases or (errors and not (missing_page and all("index.html not found" in str(e.text) for e in errors))):
    raise RuntimeError(p.stdout[-1100:])
print("DEV_DONE " + json.dumps(dict(total=len(cases), passed=passed, failed=failed,
                                   ok=p.returncode == 0 and not failed, log=p.stdout[:2200] + p.stdout[-600:])))
