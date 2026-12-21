import csv
from functools import cache
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import tarfile
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("dev_vm", HERE / "vm.py")
vm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vm)
DATA = vm.DATA
NUM = "py3-numpy openblas libgcc libstdc++ libgfortran libquadmath".split()
PLANS = ["task_file/output_data/plan_b%d.jsonl" % i for i in (1, 2)]


@cache
def catalog():
    rows = {}
    csv.field_size_limit(10000000)
    for file in (DATA.parent / "专项题库初版/分领域/软件工程").glob("DEV-*.csv"):
        with file.open(encoding="utf-8-sig", newline="") as fp:
            for row in csv.DictReader(fp):
                rows[row["题号"]] = row
    return rows


@cache
def records():
    return json.loads((DATA / "rows.json").read_bytes())


def raw(url):
    return (DATA / "raw" / (hashlib.sha256(url.encode()).hexdigest()[:24] + ".bin")).read_bytes()


@cache
def extras(key):
    urls = json.loads((DATA / "extras.json").read_bytes())[key]
    return {url.split("/" + key[3:] + "/")[-1]: raw(url) for url in urls}


def database(key):
    name = records()[key]["db_id"]
    link = (DATA / "mirror.txt").read_text().strip()
    path = DATA / "raw" / (hashlib.sha256(link.encode()).hexdigest()[:24] + ".bin")
    with zipfile.ZipFile(path) as arc:
        return arc.read(f"spider_data/database/{name}/{name}.sqlite")




@cache
def frontend():
    import types
    spec = importlib.util.spec_from_file_location("dev_frontend", HERE / "frontend.py")
    module = importlib.util.module_from_spec(spec)
    module.a = types.SimpleNamespace(vm=vm, extras=extras)
    spec.loader.exec_module(module)
    return module


@cache
def ds299():
    data = (vm.SCRATCH / "deps/test.jsonl").read_bytes()
    if hashlib.sha256(data).hexdigest() != "57b93fbde78ba5d0cc622648b1f0770a29c8cede9ad50d6cfc2d6598f8140702":
        raise RuntimeError("DS-1000 snapshot changed")
    return json.loads(data.splitlines()[299])


def material(task):
    key = task["source_id"]
    kind = key[:2]
    visible, hidden, cfg = {}, {}, {}
    if kind == "DS":
        hidden.update(vm.packages(NUM))
        path = "usr/lib/python3.12/site-packages/numpy/_core/tests/_natype.py"
        with tarfile.open(vm.BASE / "py3-numpy-tests-2.2.4-r1.apk", ignore_zeros=True) as arc:
            hidden[path] = arc.extractfile(path).read()
        hidden["tests/context299.py"] = ds299()["code_context"].encode()
        hidden["tests/test_outputs.py"] = b"""
from pathlib import Path
import context299

def test_numerical():
    context299.test_execution(Path("solution.py").read_text())

def test_vectorized():
    context299.test_string(Path("solution.py").read_text())
"""
    elif kind == "SP":
        visible["database.sqlite"] = database(key)
        hidden["gold.sql"] = records()[key]["query"].encode()
        hidden["work/sql_check.py"] = (HERE / "sql_check.py").read_bytes()
        cfg["sql"] = True
    elif kind == "EV":
        row = records()[key]
        visible["solution.py"] = row["prompt"].encode()
        hidden.update(vm.packages(NUM))
        test = "from solution import " + row["entry_point"] + "\n" + row["test"]
        test += "\ndef test_evalplus():\n    check(" + row["entry_point"] + ")\n"
        hidden["tests/test_outputs.py"] = test.encode()
        cfg["vendor"] = True
    elif kind in ("SB", "TB"):
        cfg["clock"] = key.endswith("cancel-async-tasks")
        for name, data in extras(key).items():
            prefix, _, tail = name.partition("/")
            if prefix == "environment" and tail.startswith(("task_file/", "data/", "src/", "problem.json")):
                visible[tail] = data
            elif prefix == "environment" and tail.startswith("reference/"):
                hidden["work/app/" + tail] = data
            elif prefix in ("tests", "verifier") and tail.endswith(".py"):
                hidden["work/app/test.py" if tail == "test.py" else "tests/" + tail] = data
        if key == "SB:data-to-d3":
            cfg.update(browser=True, clock=True)
            visible["output/js/d3.v6.min.js"] = (vm.SCRATCH / "deps/d3.min.js").read_bytes()
            visible.update({"output/" + n: b for n,b in visible.items() if n.startswith("data/")})
            test = hidden["tests/test_outputs.py"].replace(b"/root/", b"/app/").replace(b"/logs/", b"/work/logs/")
            test = test.replace(b"PORT = 8765", b'PORT = int(os.getenv("DEV_PORT", "8765"))')
            launch = b'p.chromium.launch(executable_path="/usr/lib/chromium/chromium", args=["--disable-gpu","--disable-dev-shm-usage","--disable-crash-reporter"], headless=True)'
            hidden["tests/test_outputs.py"] = re.sub(rb"p\.chromium\.launch\([^)]*\)", lambda _: launch, test)
        elif key in ("SB:fix-visual-stability", "SB:react-performance-debugging"):
            visible = frontend().inputs(key)
            cfg.update(browser=True, clock=True, nextjs=key)
            if key.endswith("stability"):
                hidden["tests/test_outputs.py"] = hidden["tests/test_outputs.py"].replace(
                    b"p.chromium.launch(headless=True)", b'p.chromium.launch(headless=True, executable_path="/usr/lib/chromium/chromium")')
            else:
                hidden["tests/conftest.py"] += b"""
_upstream_launch = browser_type_launch_args.__wrapped__
@pytest.fixture(scope='session')
def browser_type_launch_args(browser_type_launch_args):
    return dict(_upstream_launch(browser_type_launch_args), executable_path="/usr/lib/chromium/chromium")
"""
                cfg["tests"] = ["--asyncio-mode=auto","--base-url=http://localhost:3000","/tests/test_outputs.py"]
        elif kind == "SB":
            hidden.update(vm.packages(NUM))
        if key == "TB:polyglot-rust-c":
            cfg["compiler"] = "rust"
            hidden["work/app/polyglot"] = (b"", 0o40755)
        if key == "TB:cancel-async-tasks":
            # Start the upstream 500 ms window after the interpreter and stdlib
            # are loaded, before importing any submitted code.
            script = hidden["work/app/test.py"]
            marker = b"from typing import Callable, Awaitable\nopen('/tmp/driver_ready', 'w').close()\n"
            hidden["work/app/test.py"] = script.replace(b"from run import", marker + b"from run import")
            hidden["tests/conftest.py"] = b"""
import pathlib, subprocess, time
import pytest

@pytest.fixture(autouse=True)
def synchronize(monkeypatch):
    flag = pathlib.Path('/tmp/driver_ready')
    class ReadyProcess(subprocess.Popen):
        def __init__(self, args, *pos, **kw):
            flag.unlink(missing_ok=True)
            super().__init__(args, *pos, **kw)
            if isinstance(args, list) and args[:2] == ['python','test.py']:
                deadline = time.monotonic() + 15
                while not flag.exists():
                    if self.poll() is not None or time.monotonic() >= deadline:
                        self.kill()
                        pytest.fail('driver startup failed')
                    time.sleep(.002)
    monkeypatch.setattr(subprocess, 'Popen', ReadyProcess)
"""
        if key == "TB:build-pmars":
            cfg["compiler"] = "c"
            for path in ("pmars_0.9.5.orig.tar.xz", "pmars_0.9.5-1.debian.tar.xz"):
                with tarfile.open(vm.SCRATCH / "deps" / path) as archive:
                    for entry in archive:
                        if entry.isfile():
                            visible["pmars-0.9.5/" + entry.name] = archive.extractfile(entry).read()
            for n, data in extras(key).items():
                if n.endswith(".red"):
                    visible[n.split("/")[-1]] = data
    else:
        project(task, visible, hidden, cfg)
    return visible, hidden, cfg


def task_for(task_id):
    return next(t for t in json.loads((HERE / "tasks.json").read_bytes()) if t["id"] == task_id)


def put(root, files):
    for name, data in files.items():
        path = root / name
        if not path.resolve().is_relative_to(root.resolve()):
            raise ValueError(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def prepare(task_id, workdir):
    task = task_for(task_id)
    return prepare_row(task, workdir)


def prepare_row(task, workdir):
    if any(workdir.iterdir()):
        raise ValueError("expected empty workspace")
    visible, _, _ = material(task)
    put(workdir, visible)
    key = task["source_id"]
    prompt = ds299()["prompt"] if key == "DS:299" else catalog()[key]["题面或任务说明"]
    if key.startswith("EV:"):
        prompt = records()[key]["prompt"]
    if key.startswith("SP:"):
        prompt = records()[key]["question"]
    if key == "SB:data-to-d3":
        prompt = prompt.replace("/root/", "/app/")
    return prompt + "\n\n当前目录对应项目根目录或 /app。仅收取以下相对路径，其他输入由判分器复原。\n" + "\n".join(task["files"])


def evaluate(task, submission):
    key = task["source_id"]
    visible, hidden, cfg = material(task)
    base = cfg.pop("base", "work/app/")
    hidden["work/app/.ready"] = b""
    hidden.update({base + n: data for n, data in (visible | submission).items()})
    if cfg.get("nextjs"):
        hidden.update(frontend().layer(key))
    return vm.run(hidden, cfg)


def grade(task_id, workdir):
    task = task_for(task_id)
    submission = {}
    for name in task["files"]:
        path = workdir / name
        if not path.resolve().is_relative_to(workdir.resolve()) or path.is_symlink():
            return dict(score=0, detail="不接受外部链接")
        if path.is_file():
            if path.stat().st_size > 2000000:
                return dict(score=0, detail="文件超过 2 MB")
            submission[name] = path.read_bytes()
    result = evaluate(task, submission)
    if result["total"] <= 0 or result["total"] != task["tests"]:
        raise RuntimeError("test count changed")
    if result["ok"] and result["passed"] != result["total"]:
        raise RuntimeError("inconsistent test report")
    return dict(score=100 if result["ok"] else 0, detail=f"{result['passed']}/{result['total']} 通过")


def samples(task):
    key = task["source_id"]
    name = task["files"][0]
    if key == "DS:299":
        good = ds299()["reference_code"].encode()
        return {name:good}, {name:good.replace(b".ravel()", b".ravel(order='F')")}
    if key.startswith(("SP:", "EV:")):
        row = records()[key]
        before, after = {
            "SP:battle_death/493": ("DESC", "ASC"),
            "SP:car_1/98": (" < ", " > "),
            "SP:concert_singer/33": ("EXCEPT", "INTERSECT"),
            "SP:pets_1/72": ("max(", "min("),
            "EV:HumanEval/95": ("if keys == []: return False", "if keys == []: return True"),
            "EV:HumanEval/146": ("str(num)[-1]", "str(num)[0]"),
            "EV:HumanEval/149": ("if s < t", "if s > t"),
            "EV:HumanEval/154": ("range(0, len(b))", "range(0, 1)"),
        }[key]
        sql = key.startswith("SP:")
        body = row["query"] if sql else row["canonical_solution"]
        prefix = "" if sql else row["prompt"]
        if body.count(before) != 1:
            raise ValueError(key)
        return {name: (prefix + body).encode()}, {name: (prefix + body.replace(before, after)).encode()}
    if key.startswith("SB:"):
        if key in ("SB:fix-visual-stability", "SB:react-performance-debugging"):
            good = frontend().oracle(key)
            if key == "SB:react-performance-debugging":
                # Ensure interactive controls have handlers, and avoid loading a
                # general-purpose maths bundle for a handful of sample statistics.
                page = "src/app/compare/page.tsx"
                good[page] = good[page].replace(b"import { useState,", b"import { useEffect, useState,").replace(
                    b"  const [activeTab,", b"  const [ready, setReady] = useState(false);\n"
                    b"  useEffect(() => setReady(true), []);\n  const [activeTab,").replace(
                    b"<button data-testid=", b"<button disabled={!ready} data-testid=")
                panel = "src/components/AdvancedAnalysis.tsx"
                good[panel] = good[panel].replace(
                    b"import { mean, std, median, quantileSeq, variance } from 'mathjs';", b"""
function mean(xs: number[]) { return xs.reduce((a,b) => a+b, 0) / xs.length; }
function variance(xs: number[]) {
  const m = mean(xs);
  return xs.reduce((v,x) => v + (x-m)**2, 0) / Math.max(1, xs.length-1);
}
function std(xs: number[]) { return Math.sqrt(variance(xs)); }
function quantileSeq(xs: number[], q: number) {
  const a = xs.slice().sort((x,y) => x-y);
  const p = q*(a.length-1), i = Math.floor(p);
  return a[i] + (p-i)*(a[Math.ceil(p)]-a[i]);
}
function median(xs: number[]) { return quantileSeq(xs, 0.5); }
""")
            target = "src/components/ThemeProvider.tsx" if key.endswith("stability") else "src/app/api/checkout/route.ts"
            return good, good | {target:frontend().inputs(key)[target]}
        if key == "SB:data-to-d3":
            code = extras(key)["oracle/solve.sh"]
            good = {n: code.split(b"cat > /root/" + n.encode() + b" << '")[1].split(b"\n", 1)[1].split(b"\n" + marker + b"_EOF")[0] for n,marker in zip(task["files"], (b"HTML", b"JS", b"CSS"))}
            js = task["files"][1]
            # Warm up collision resolution synchronously on emulated CPUs.
            good[js] = good[js].replace(b"d3.forceCollide()", b"d3.forceCollide().iterations(3)").replace(
                b"// Create bubbles", b"simulation.tick(180);\n    // Create bubbles")
            return good, good | {js: good[js].replace(b".on('click'", b".on('dblclick'")}
        good = {n: extras(key)["environment/reference/" + n] for n in task["files"]}
        return good, good | {name: good[name][:-4] + b"\x00\x00\x7f\x7f"}
    if key.startswith("TB:"):
        code = extras(key)["solution/solve.sh"]
        if key == "TB:polyglot-rust-c":
            good = code.split(b"polyglot/main.rs\n", 1)[1].split(b"\nEOF")[0]
            return {name: good}, {name: good.replace(b"let mut b = 1;", b"let mut b = 2;")}
        if key == "TB:build-pmars":
            makefile = material(task)[0][name].replace(b"-DXWINGRAPHX", b"")
            good = re.sub(rb"^LIB *=.*", b"LIB = -lncurses", makefile, flags=re.M)
            return {name: good}, {name: good.replace(b"-DEXT94", b"-DEXT94 -DSERVER")}
        if name in PLANS:
            visible, _, _ = material(task)
            files = {"work/app/" + n: b for n, b in visible.items()}
            files["work/app/oracle.py"] = code.split(b"<<'PY'\n")[1].split(b"\nPY\n")[0]
            plans = vm.run(files, dict(before=[["python3", "oracle.py"]], export=PLANS))
            good = {n: s.encode() for n, s in plans.items()}
            return good, good | {name: good[name].split(b"\n", 1)[1]}
        good = code.split(b"\nEOF")[0].rsplit(b"\n", 1)[1] if name == "regex.txt" else code.split(b"<< 'EOF'\n")[1].split(b"\nEOF")[0]
        wrong = {"regex.txt": b".*", "program.py": good.replace(b"-= amount", b"+= amount"),
                 "run.py": good.replace(b"Semaphore(max_concurrent)", b"Semaphore(100)")}
        return {name: good}, {name: wrong[name]}
    return project_samples(task)


def selftest(task_id):
    task = task_for(task_id)
    vm.SCRATCH.mkdir(exist_ok=True, parents=True)
    good, wrong = samples(task)
    if good == wrong:
        raise RuntimeError("mutation failed")
    results = {}
    for label, patch, score in [("base", {}, 0), ("reference", good, 100), ("wrong", wrong, 0), ("empty", None, 0)]:
        with tempfile.TemporaryDirectory(dir=vm.SCRATCH) as tmp:
            root = Path(tmp)
            if patch is not None:
                prepare(task_id, root)
                put(root, patch)
            results[label] = grade(task_id, root)
            if results[label]["score"] != score:
                raise AssertionError((label, results))
    return results


def project(task, visible, hidden, cfg):
    key = task["source_id"]
    if key.startswith("SW:"):
        archive = vm.BASE / "sw" / (key[3:] + ".tar.gz")
        row = records()[key]
        hidden["test.patch"] = row["test_patch"].encode()
        cfg.update(before=[["git", "apply", "--no-index", "/test.patch"]], vendor=True,
                   tests=json.loads(row["FAIL_TO_PASS"]) + json.loads(row["PASS_TO_PASS"]))
        hidden.update(vm.packages(["py3-markupsafe"]))
        wheels = [p for p in (vm.BASE / "sw").glob("*.whl") if not p.name.lower().startswith(("docutils-", "jinja2-"))]
        for name in ["docutils-0.20.1", "jinja2-3.1.6"]:
            wheels.append(vm.SCRATCH / "deps" / (name + "-py3-none-any.whl"))
        for wheel in wheels:
            with zipfile.ZipFile(wheel) as z:
                for name in z.namelist():
                    if not name.endswith("/"):
                        hidden["vendor/" + name] = z.read(name)
    else:
        repo = task["repo"]
        archive = DATA / "project6" / (task["base_commit"] + ".tar.gz")
        cfg.update(base="work/workspace/" + repo + "/", cwd="/workspace/" + repo)
        hidden["tests/test_outputs.py"] = raw(catalog()[key]["判分入口"])
        if repo == "packaging":
            hidden.update(vm.packages("py3-pip py3-setuptools py3-click py3-packaging".split()))
        if repo == "starter-workflows":
            hidden.update(vm.packages(["py3-yaml", "yaml"]))
            hidden["tests/test_ci.py"] = (HERE / "ci_checks.py").read_bytes()
            cfg.update(tests=["/tests/test_outputs.py", "/tests/test_ci.py"], ci=True)
        if repo == "BeautifulSoup4":
            hidden.update(vm.packages(["py3-soupsieve", "py3-typing-extensions"]))
    with tarfile.open(archive) as arc:
        for member in arc:
            name = member.name.partition("/")[2]
            if member.isfile() and name and member.size <= 4000000:
                visible[name] = arc.extractfile(member).read()
    if task.get("repo") == "starter-workflows":
        for file in ("nowsecure", "nowsecure-mobile-sbom"):
            path = "code-scanning/" + file + ".yml"
            visible[path] = visible[path].replace(b": {{ groupId }}", b": '{{ groupId }}'")
    if task.get("repo") == "BeautifulSoup4":
        # Compatibility only, equally applied before prepare and grading.
        parser = "bs4/builder/_htmlparser.py"
        visible[parser] = (visible[parser].replace(b"    HTMLParseError,\n", b"")
                           .replace(b"except HTMLParseError", b"except ValueError")
                           .replace(b"kwargs['strict'] = False", b"kwargs['convert_charrefs'] = False"))
        for path in ["bs4/element.py", "bs4/builder/_lxml.py"]:
            visible[path] = visible[path].replace(b"collections.Callable", b"collections.abc.Callable")


def project_samples(task):
    key = task["source_id"]
    name = task["files"][0]
    original, _, _ = material(task)
    if key.startswith("SW:"):
        data = original[name].decode()
        for chunk in re.split(r"^@@ .*?@@[^\n]*\n", records()[key]["patch"], flags=re.M)[1:]:
            lines = chunk.splitlines(True)
            old = "".join(s[1:] for s in lines if s.startswith((" ", "-")))
            new = "".join(s[1:] for s in lines if s.startswith((" ", "+")))
            if data.count(old) != 1:
                raise ValueError("patch context mismatch")
            data = data.replace(old, new)
        return {name: data.encode()}, {name: data.replace("FIELD_NAME_RE.match(line)", "False").encode()}
    spec = importlib.util.spec_from_file_location("dev_samples", HERE / "references.py")
    refs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(refs)
    files, before, after = getattr(refs, task["repo"].replace("-", "_"))()
    good = {n: s.encode() for n, s in zip(task["files"], files, strict=True)}
    if task["repo"] == "networkx":
        good[task["files"][1]] = original[task["files"][1]] + good[task["files"][1]]
    return good, good | {name: good[name].replace(before.encode(), after.encode())}
