"""Single-user local report. Only the fixed runner and its public outputs are reachable."""

import json, secrets, os, re, shutil, subprocess as sp, sys, threading, time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import native
import model_catalog
import papers
import skill_choice
import review
import run_history

BASE = Path(__file__).resolve().parent.parent
FORMS = {k: 2 * n for k, n in papers.COUNTS.items()}
AGENTS = ("agy", "claude", "codex", "gemini")
FILES = {
    "index.html": "text/html; charset=utf-8",
    "share.png": "image/png",
    "return.zip": "application/zip",
    "pairs.csv": "text/csv",
    "selection.csv": "text/csv",
    "results.json": "application/json",
}


def detect():
    found = []
    for a in AGENTS:
        try:
            native.which(a)
        except RuntimeError:
            continue
        found.append(a)
    return found


def explain(line):
    text = line.lower()
    for term, msg in [
        ("skill inventory mismatch", "Codex 技能清单与预检不一致。已保留记录，请检查插件同步后重新测评。"),
        ("codex plugin inventory changed", "Codex 两组插件清单不一致，请等待插件同步后重新测评。"),
        ("codex skill inventory did not stabilize", "Codex 技能清单仍在变化，请等待插件同步后重新测评。"),
        ("selected skill unavailable", "指定的 Skill 在当前客户端不可用或重名，请更换或切回自主选择。"),
        ("quota", "请检查客户端登录、额度和模型可用性。"),
        ("missing executable", "本机缺少运行依赖，请让 Agent 查看检查结果。"),
        ("permission", "客户端拒绝了工具权限。该轮未计分，请保留日志。"),
        ("timeouterror", "作答超时。已保留日志，未自动重试。"),
        ("timeout", "作答超时。已保留日志，未自动重试。"),
        ("probe", "探针没有通过，请检查登录、模型和 Skill 开关。"),
        ("agy failed", "Antigravity 中断，请检查该题的超时、权限和账号额度。"),
        ("changed file", "运行包校验未通过，请重新获取完整项目。"),
        ("model", "客户端未确认指定模型，请检查模型 ID。"),
        ("uv", "依赖准备失败，请检查 uv、网络和磁盘空间。"),
    ]:
        if term in text:
            return msg
    return "运行中断，请让 Agent 核对本机日志。"


class Run:
    def __init__(self, base=BASE, skills=()):
        self.skills = frozenset(skills)
        self.base = base
        self.lock = threading.RLock()
        self.clients = detect()
        self.ticket = secrets.token_hex(16)
        self.state = {"phase": "idle"}
        self.files = {}
        self.catalog = model_catalog.presets()
        if "claude" in self.clients:
            self.catalog["claude"] = model_catalog.claude_models()
        self.synced = {}
        self.refresh_lock = threading.Lock()

    def history(self, data):
        with self.lock:
            if data != {"ticket": self.ticket}:
                raise ValueError("请刷新后再查看历史")
            active = self.base / "runs" / self.state["id"] if self.state.get("busy") else None
        result, routes = run_history.scan(run_history.projects(self.base), active, FILES)
        with self.lock:
            self.files.update(routes)
        return result

    def refresh(self, data):
        with self.lock:
            if data != {"ticket": self.ticket} or self.state.get("busy"):
                raise ValueError("请在空闲时刷新页面")
            if not self.refresh_lock.acquire(False):
                raise ValueError("正在同步模型")
        try:
            clients = detect()
            failed = []
            for agent in model_catalog.COMMANDS:
                if agent not in clients:
                    continue
                try:
                    models = model_catalog.discover(agent)
                except (OSError, RuntimeError, sp.SubprocessError, ValueError,
                        KeyError, TypeError, AttributeError):
                    failed.append(agent)
                    continue
                with self.lock:
                    self.catalog[agent] = models
                    self.synced[agent] = int(time.time())
            with self.lock:
                if "claude" in clients:
                    self.catalog["claude"] = model_catalog.claude_models()
                self.clients = clients
                return dict(catalog=self.catalog.copy(), clients=clients,
                            synced=self.synced.copy(), failed=failed)
        finally:
            self.refresh_lock.release()

    def snapshot(self):
        with self.lock:
            return dict(self.state, ticket=self.ticket, clients=self.clients)

    def stop(self, job):
        with self.lock:
            if not self.state.get("busy") or job != self.state.get("id"):
                raise ValueError("没有对应的运行任务")
            (self.base / "runs" / (".stop-" + job)).touch()
            self.state.update(stopping=True)

    def start(self, data):
        with self.lock:
            if self.state.get("busy"):
                raise ValueError("已经有评测正在运行")
            if (
                set(data) - {"skill"} != {"form", "agent", "model", "effort", "ticket"}
                or not all(type(v) is str for v in data.values())
                or data["ticket"] != self.ticket
            ):
                raise ValueError("页面已更新，请刷新后再试")
            agent, form, model, effort = [
                data[k] for k in ("agent", "form", "model", "effort")
            ]
            skill = data.get("skill", "")
            if skill and (not skill_choice.valid(skill) or skill not in self.skills):
                raise ValueError("请从本机清单选择 Skill")
            if agent not in self.clients or form not in FORMS:
                raise ValueError("选择可用的客户端和试卷")
            if not any(
                [model, effort] in entry["options"].values()
                for entry in self.catalog[agent].values()
            ):
                raise ValueError("模型或推理强度已不可用，请同步后重新选择")
            missing = [
                k
                for k in (
                    ["uv", "ffmpeg", "ffprobe"] + (["git"] if agent == "codex" else [])
                )
                if not shutil.which(k)
            ]
            if missing:
                raise ValueError(
                    "本机缺少 "
                    + ", ".join(missing)
                    + "，请让 Agent 补齐依赖后重新体检。"
                )
            job = "web-" + time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
            folder = self.base / "runs"
            folder.mkdir(exist_ok=True)
            cmd = [
                sys.executable,
                "-B",
                "-u",
                str(self.base / "run30.py"),
                "run",
                "--agent",
                agent,
                "--model",
                model,
                "--form",
                form,
                "--effort",
                effort,
                "--id",
                job,
                "--recent-audit",
            ]
            if skill:
                cmd.extend(["--skill", skill])
            self.ticket = secrets.token_hex(16)
            self.state = dict(
                skill=skill,
                id=job,
                agent=agent,
                model=model,
                effort=effort,
                form=form,
                phase="正在检查运行环境",
                busy=True,
                start=time.time(),
                total=FORMS[form],
                done=0,
                tokens=0,
            )
            threading.Thread(target=self.watch, args=(cmd, job), daemon=True).start()

    def progress(self, **kw):
        with self.lock:
            self.state.update(**kw)

    def watch(self, cmd, job):
        root = self.base / "runs" / job
        stop = root.parent / (".stop-" + job)
        log = root.parent / (job + ".log")
        active = set()
        last = ""
        try:
            with log.open("x", encoding="utf8") as fp:
                with sp.Popen(
                    cmd,
                    cwd=self.base,
                    stdin=sp.DEVNULL,
                    stdout=sp.PIPE,
                    stderr=sp.STDOUT,
                    env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                    text=True,
                    encoding="utf8",
                    errors="replace",
                    creationflags=getattr(sp, "CREATE_NO_WINDOW", 0),
                ) as proc:
                    for line in proc.stdout:
                        fp.write(line)
                        fp.flush()
                        if line.strip():
                            last = line.strip()
                        event = re.fullmatch(
                            r"SHU (probe|prepare|grade|export|trial)(?: (on|off) ([\w.-]+))?",
                            last,
                        )
                        if event:
                            stage, arm, task = event.groups()
                            phase = {
                                "probe": "检查登录与 Skill 开关",
                                "prepare": "准备试题与 Python 环境",
                                "grade": "等待判分",
                                "export": "正在生成报告",
                                "trial": "正在作答",
                            }[stage]
                            if task:
                                active.add((arm, task))
                                phase = f"正在作答 · {len(active)} 路进行中"
                            self.progress(phase=phase)
                        match = re.fullmatch(r"(\d+) / (\d+) (on|off) ([\w.-]+)", last)
                        if match:
                            n, total, arm, k = match.groups()
                            if k in (".", ".."):
                                continue
                            active.discard((arm, k))
                            if active:
                                self.progress(phase=f"正在作答 · {len(active)} 路进行中")
                            try:
                                val = json.loads(
                                    (root / "runs" / arm / (k + ".json")).read_bytes()
                                )["total"]
                                self.progress(
                                    done=int(n), tokens=self.state["tokens"] + int(val)
                                )
                            except (OSError, KeyError, ValueError, TypeError):
                                pass
                    code = proc.wait()
            if code:
                if stop.exists() and "SHU_USER_STOP" in last:
                    self.progress(phase="已停止", stopped=True)
                else:
                    self.progress(phase=explain(last), failed=True)
                return
            files = {name: root / "report" / name for name in FILES}
            files["return.zip"] = root / (job + "-return.zip")
            if not all(
                f.is_file() and f.resolve().is_relative_to(root.resolve())
                for f in files.values()
            ):
                raise ValueError("Incomplete export")
            x = json.loads(files["results.json"].read_bytes())
            if len(x["rows"]) * 2 != self.state["total"]:
                raise ValueError("Incomplete results")
            with self.lock:
                self.files[job] = files
                self.progress(
                    phase="评测完成",
                    success=True,
                    done=self.state["total"],
                    score=round(x["summary"]["on"]["continuous"], 2),
                    delta=round(x["summary"]["continuous"]["delta"], 2),
                )
        except Exception as exc:
            self.progress(
                phase="启动或导出失败，请让 Agent 检查本机日志。", failed=True
            )
            with log.open("a", encoding="utf8") as fp:
                print(type(exc).__name__, str(exc), file=fp)
        finally:
            self.progress(busy=False, end=time.time())


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def send(self, code, obj, mime="application/json", filename=None):
        payload = (
            obj
            if isinstance(obj, bytes)
            else json.dumps(obj, ensure_ascii=False).encode()
        )
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; connect-src 'self'; media-src 'self'; img-src 'self' data:; style-src 'unsafe-inline'; script-src "
            + ("'unsafe-inline'" if self.path == self.server.prefix else "'none'"),
        )
        if filename:
            self.send_header(
                "Content-Disposition", f'attachment; filename="{filename}"'
            )
        self.end_headers()
        self.wfile.write(payload)

    def route(self):
        s = self.server
        if self.headers.get("Host") != s.host or not self.path.startswith(s.prefix):
            return None
        s.last = time.monotonic()
        return self.path[len(s.prefix) :]

    def review_file(self, index, folder, name):
        # Only generated pages and numbered assets. Never resolve user filenames.
        if not re.fullmatch(r"review-[a-z0-9_]{8}", folder):
            return self.send(404, {})
        page = re.fullmatch(r"q[0-9]+[.]html", name)
        asset = re.fullmatch(r"q[0-9]+-(off|on)-[0-9]+([.][a-z0-9]+)", name)
        if not page and not (asset and asset[2] in {*review.MEDIA, ".bin"}):
            return self.send(404, {})
        parent = index.parent.resolve()
        f = parent / folder / name
        if not f.is_file() or f.resolve() != f or f.stat().st_nlink != 1:
            return self.send(404, {})
        if page:
            return self.send(200, f.read_bytes(), FILES["index.html"])
        size = f.stat().st_size
        start, end = 0, size - 1
        match = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        if match:
            start = int(match[1])
            if match[2]:
                end = min(end, int(match[2]))
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
        self.send_response(206 if match else 200)
        if match:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Type", review.MEDIA.get(f.suffix, "application/octet-stream"))
        if f.suffix == ".bin":
            self.send_header("Content-Disposition", "attachment")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        left = end - start + 1
        self.send_header("Content-Length", str(left))
        self.end_headers()
        try:
            with f.open("rb") as stream:
                stream.seek(start)
                while left:
                    data = stream.read(min(left, 262144))
                    if not data:
                        break
                    self.wfile.write(data)
                    left -= len(data)
        except (ConnectionError, TimeoutError):
            pass

    def do_GET(self):
        path = self.route()
        if path == "":
            return self.send(200, self.server.page, FILES["index.html"])
        if path == "state":
            return self.send(200, self.server.run.snapshot())
        if path and path.count("/") == 2:
            job, folder, name = path.split("/")
            index = self.server.run.files.get(job, {}).get("index.html")
            if index and index.parent.resolve() == index.parent:
                return self.review_file(index, folder, name)
        if path and path.count("/") == 1:
            job, name = path.split("/")
            f = self.server.run.files.get(job, {}).get(name)
            if f and run_history.safe(f):
                return self.send(
                    200,
                    f.read_bytes(),
                    FILES[name],
                    job + "-return.zip" if name == "return.zip" else None,
                )
        self.send(404, {})

    def do_POST(self):
        path = self.route()
        if (
            path not in ("start", "stop", "models", "history")
            or self.headers.get("Origin") != "http://" + self.server.host
            or self.headers.get("X-ShuMaster") != "1"
            or self.headers.get_content_type() != "application/json"
        ):
            return self.send(403, {})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= 1024:
                raise ValueError("请求长度不正确")
            data = json.loads(self.rfile.read(n))
            if type(data) is not dict:
                raise ValueError("请求格式不正确")
            if path == "history":
                return self.send(200, self.server.run.history(data))
            if path == "models":
                return self.send(200, self.server.run.refresh(data))
            if path == "stop":
                self.server.run.stop(data.get("id"))
            else:
                self.server.run.start(data)
        except (TypeError, ValueError, OSError) as exc:
            return self.send(400, dict(error=str(exc)))
        self.send(200, self.server.run.snapshot())


def make_server(page, run=None):
    s = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    s.host = "127.0.0.1:" + str(s.server_port)
    s.prefix = "/" + secrets.token_urlsafe(32) + "/"
    s.link = "http://" + s.host + s.prefix
    s.page = page
    s.run = run or Run()
    s.last = time.monotonic()
    return s


def serve(folder):
    run_history.register(BASE)
    audit = json.loads((folder / "audit.json").read_bytes())
    run = Run(skills=skill_choice.choices(audit["rows"]))
    with make_server((folder / "index.html").read_bytes(), run) as server:
        server.timeout = 2
        marker = folder / "session.url.txt"
        marker.write_text(server.link, "ascii")
        while True:
            if server.run.snapshot().get("busy"):
                # A long job can finish with no tabs open. Leave time to return.
                server.last = time.monotonic()
            elif time.monotonic() - server.last >= 900:
                break
            server.handle_request()
