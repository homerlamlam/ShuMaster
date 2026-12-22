"""Native Claude Code & Gemini CLI runners. Authentication belongs to the CLI."""

from pathlib import Path
import os, sys, re, json, time, shutil, subprocess as sp, hashlib
import advanced as a
import platform_utils


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def which(name):
    path = shutil.which(name)
    if name == "agy" and not path:
        if platform_utils.is_windows():
            candidate = (
                Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
                / "agy/bin/agy.exe"
            )
        else:
            candidate = Path.home() / ".local/bin/agy"
        if candidate.is_file():
            path = str(candidate)
    require(path, f"Missing {name} on PATH. Install/sign in to that CLI only.")
    return [path]


def select(agent):
    if agent != "auto":
        return agent
    hits = [
        n
        for n, k in [
            ("agy", "AGY_CLI"),
            ("claude", "CLAUDECODE"),
            ("gemini", "GEMINI_CLI"),
            ("codex", "CODEX_THREAD_ID"),
        ]
        if os.environ.get(k) and shutil.which(n)
    ]
    if not hits:
        hits = [n for n in ("claude", "gemini", "codex", "agy") if shutil.which(n)]
    require(len(hits) == 1, "Please specify --agent agy, codex, claude or gemini")
    return hits[0]


def fingerprint(names):
    return hashlib.sha256(
        json.dumps(sorted(names), ensure_ascii=False).encode()
    ).hexdigest()


def config_env(agent):
    env = {
        **os.environ,
        "NO_COLOR": "1",
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    for key in [
        "ANTHROPIC_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "OPENAI_API_KEY",
        "XAI_API_KEY",
        "DEEPSEEK_API_KEY",
        "MISTRAL_API_KEY",
        "OPENROUTER_API_KEY",
    ]:
        env.pop(key, None)
    if agent == "claude":
        require(
            not env.get("CLAUDE_CODE_SIMPLE"),
            "Claude simple/bare mode skips the login or skills",
        )
    return env


def gemini_catalog(exe, wd, env):
    run = sp.run(
        [*exe, "skills", "list", "--all"],
        cwd=wd,
        env=env,
        stdin=sp.DEVNULL,
        capture_output=True,
        timeout=100,
    )
    text = re.sub(r"\x1b\[[0-9;]*m", "", run.stdout.decode("utf8", "replace"))
    require(
        run.returncode == 0
        and ("No skills discovered" in text or "Discovered Agent Skills" in text),
        "Cannot verify gemini skills list --all",
    )
    names = sorted(re.findall(r"(?m)^([^\r\n]+?) \[Enabled\]", text))
    require(
        names or "No skills discovered" in text or "[Disabled]" in text,
        "Unknown Gemini skills format",
    )
    return names


def arguments(agent, model, effort, arm):
    opts = [] if model == "default" else ["--model", model]
    if agent == "claude":
        if effort != "default":
            opts += ["--effort", effort]
        if arm == "off":
            opts += ["--disable-slash-commands"]
        return [
            *opts,
            "--print",
            "--output-format",
            "stream-json",
            "--verbose",
            "--strict-mcp-config",
            "--permission-mode",
            "acceptEdits",
            "--allowedTools",
            "Read,Edit,Write,Glob,Grep,Bash(python *)"
            + (",Skill" if arm == "on" else ""),
            "--disallowedTools",
            "Agent,WebFetch,WebSearch",
        ]
    require(
        effort == "default", "Gemini CLI has no portable --effort. Omit the option."
    )
    return [
        *opts,
        "--output-format",
        "stream-json",
        "--approval-mode",
        "auto_edit",
        "--policy",
        str(
            Path(__file__).with_name(
                "native-policy.toml" if arm == "on" else "off-policy.toml"
            )
        ),
        "-p",
        "Complete the task supplied via stdin.",
    ]


def jsonevents(raw):
    events = []
    for line in raw.decode("utf8", "replace").splitlines():
        if line.lstrip().startswith("{"):
            event = json.loads(line)
            if event.get("type"):
                events.append(event)
    return events


def tools(agent, events, arm):
    calls = {}
    successful = set()
    for e in events:
        if agent == "claude":
            for item in (
                e.get("message", {}).get("content", [])
                if isinstance(e.get("message"), dict)
                else []
            ):
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "tool_use":
                    calls[item["id"]] = (item["name"], item["input"])
                if item.get("type") == "tool_result" and not item.get("is_error"):
                    successful.add(item["tool_use_id"])
        elif e["type"] == "tool_use":
            calls[e["tool_id"]] = (e["tool_name"], e.get("parameters", {}))
        elif e["type"] == "tool_result" and e.get("status") == "success":
            successful.add(e["tool_id"])
    injected = set()
    reads = set()
    for t, (name, args) in calls.items():
        if name in ("Skill", "activate_skill"):
            require(arm == "on", "Skill activation attempted in control")
            if t in successful:
                injected.add(args.get("skill") or args.get("name") or "unknown")
        if name in ("Read", "read_file", "Bash", "run_shell_command", "PowerShell"):
            value = str(
                args.get("file_path") or args.get("path") or args.get("command") or ""
            ).replace(chr(92), "/")
            if re.search(r"(?i)\bskill\.md\b", value):
                require(arm == "on", "Skill file access attempted in control")
                if t in successful:
                    reads.update(re.findall(r"(?i)([\w.:-]+)/SKILL\.md\b", value))
    return len(calls), sorted(injected), sorted(reads)


def parse(agent, arm, events, names=None):
    (init,) = [
        e
        for e in events
        if e["type"] == "init" or e["type"] == "system" and e.get("subtype") == "init"
    ]
    (last,) = [e for e in events if e["type"] == "result"]
    require(
        init.get("session_id")
        and last.get("session_id", init["session_id"]) == init["session_id"],
        "Session mismatch",
    )
    if agent == "claude":
        require(
            last.get("subtype") == "success" and not last.get("is_error"),
            "Claude session failed",
        )
        require(isinstance(init.get("skills"), list), "Claude init missing skills")
        names = sorted(init["skills"])
        if arm == "off":
            require("Skill" not in init["tools"], "Skill tool visible in control")
        if arm == "on" and names:
            require("Skill" in init["tools"], "Missing Claude Skill tool")
        models = {
            e["message"]["model"]
            for e in events
            if e["type"] == "assistant"
            and e.get("message", {}).get("model") not in (None, "<synthetic>")
            and not e.get("parent_tool_use_id")
        }
        require(len(models) == 1, "Cannot establish one Claude response model")
        model = next(iter(models))
        u = last["usage"]
        cache = u.get("cache_read_input_tokens", 0)
        inp = u["input_tokens"] + cache + u.get("cache_creation_input_tokens", 0)
        out = u["output_tokens"]
    else:
        require(
            last.get("status") == "success" and names is not None,
            "Gemini session or catalog missing",
        )
        u = last["stats"]
        cache = u.get("cached", 0)
        inp = u["input_tokens"]
        out = u["total_tokens"] - inp
        require(out >= u["output_tokens"], "Gemini usage inconsistent")
        models = [
            key
            for key, v in u.get("models", {}).items()
            if v.get("total_tokens", 0) > 0
        ]
        if len(models) == 1:
            model = models[0]
        else:
            require(
                not models and not init.get("model", "auto").startswith("auto"),
                "Gemini switched models or model unavailable. Use --model with one concrete model.",
            )
            model = init["model"]
    require(
        model and inp > 0 and out > 0 and 0 <= cache <= inp,
        "Missing model or token usage",
    )
    require(arm != "off" or not names, "Control inventory not empty")
    commands, injected, reads = tools(agent, events, arm)
    ev = dict(
        thread=init["session_id"],
        count=len(names),
        names=names,
        model=model,
        requested=init.get("model"),
        native_inventory_verified=True,
        method="init.skills"
        if agent == "claude"
        else "skills list --all before and after",
        injected=injected,
        read_paths=[],
        confirmed=reads,
    )
    usage = dict(input_tokens=inp, cached_input_tokens=cache, output_tokens=out)
    return ev, usage, commands


class Native:
    def __init__(self, root, agent, model, effort):
        self.root = root
        self.agent = agent
        self.model = model
        self.effort = effort
        self.exe = which(agent)
        self.env = config_env(agent)
        arguments(agent, model, effort, "on")

    def call(self, arm, wd, prompt, limit, log):
        env = self.env.copy()
        venv_bin = platform_utils.venv_bin_dir(
            platform_utils.resolve_venv(self.root, Path(__file__).resolve().parents[1], "env")
        )
        env["PATH"] = (
            str(venv_bin)
            + os.pathsep
            + str(Path(sys.executable).parent)
            + os.pathsep
            + env.get("PATH", "")
        )
        names = None
        if self.agent == "gemini":
            # Trust is scoped to the freshly created benchmark cwd, never the user's repo.
            require(
                not wd.is_symlink() and wd.resolve().parent == self.root / arm,
                "Unexpected workspace",
            )
            require(
                not any(
                    (wd / x).exists() for x in (".gemini", ".git", ".env", ".agents")
                ),
                "Unexpected CLI configuration in task",
            )
            require(
                env.get("GEMINI_CLI_TRUST_WORKSPACE") != "false"
                and env.get("GEMINI_RESTRICTED_MODE") != "true",
                "Gemini restricted workspace",
            )
            (wd / ".git").mkdir()
            a.save(
                wd / ".gemini/settings.json",
                {"skills": {"enabled": True}}
                if arm == "on"
                else {
                    "skills": {"enabled": False},
                    "tools": {"exclude": ["activate_skill"]},
                },
            )
            settings = (wd / ".gemini/settings.json").read_bytes()
            env["GEMINI_CLI_TRUST_WORKSPACE"] = "true"
            names = gemini_catalog(self.exe, wd, env)
            require(arm != "off" or not names, "Gemini control has visible skills")
            if (self.root / "config.json").exists():
                expected = (
                    a.read(self.root / "config.json").get("inventory", {}).get(arm)
                )
                require(
                    expected is None or names == expected,
                    "Gemini catalog changed before task",
                )
        log.parent.mkdir(exist_ok=True, parents=True)
        args = [*self.exe, *arguments(self.agent, self.model, self.effort, arm)]
        started = time.time()
        with log.open("xb") as stdout, log.with_suffix(".stderr").open("xb") as stderr:
            run = sp.run(
                args,
                input=prompt.encode("utf8"),
                cwd=wd,
                env=env,
                stdout=stdout,
                stderr=stderr,
                timeout=limit,
            )
        end = time.time()
        require(
            run.returncode == 0,
            f"{self.agent} failed. Check local login, quota and logs {log}",
        )
        if names is not None:
            require(
                (wd / ".gemini/settings.json").read_bytes() == settings
                and not (wd / ".env").exists(),
                "Gemini workspace changed",
            )
            require(
                names == gemini_catalog(self.exe, wd, env),
                "Gemini catalog changed during task",
            )
        ev, u, n = parse(self.agent, arm, jsonevents(log.read_bytes()), names)
        info = dict(
            usage=[u],
            total=u["input_tokens"] + u["output_tokens"],
            model=ev["model"],
            effort=self.effort,
            skill_count=ev["count"],
            start=started,
            end=end,
            seconds=round(end - started, 2),
            commands=n,
            exit_code=0,
        )
        return ev, info

    def probes(self):
        import uuid

        evidence = {}
        for arm in ["off", "on"]:
            name = "probe-" + uuid.uuid4().hex[:10]
            wd = self.root / arm / name
            wd.mkdir(parents=True)
            proof = wd / "probe.py"
            proof.write_text(
                "from pathlib import Path;Path('ready.txt').write_text('OK')",
                encoding="utf8",
            )
            ev, _ = self.call(
                arm,
                wd,
                "Use your shell tool to execute exactly python probe.py in this directory. Do not change any files yourself or call a skill. After running reply OK.",
                180,
                self.root / "trace" / arm / (name + ".jsonl"),
            )
            require(
                (wd / "ready.txt").is_file()
                and (wd / "ready.txt").read_text().strip() == "OK"
                and ev["count"] == len(ev["names"]),
                "Shell probe failed: check python on PATH and tool permissions",
            )
            evidence[arm] = ev
        return evidence

    def solve(self, arm, k):
        pre = a.read(self.root / "preflight" / arm / (k + ".json"))
        log = self.root / "trace" / arm / (k + ".jsonl")
        ev, run = self.call(arm, self.root / arm / k, pre["prompt"], pre["limit"], log)
        run.update(prompt_hash=pre["prompt_hash"], arm=arm, k=k)
        a.save(self.root / "evidence" / arm / (k + ".json"), ev)
        a.save(self.root / "runs" / arm / (k + ".json"), run)
        return run
