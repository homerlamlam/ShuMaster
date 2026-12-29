"""Native Claude Code & Gemini CLI runners. Authentication belongs to the CLI."""

import hashlib
import json
import os
import re
import subprocess as sp
import sys
import time
from pathlib import Path

import platform_utils
import skill_choice
from health_common import actions, compound_command
from local_io import read_json, write_json
from trial_records import EVIDENCE_METHODS, require
from trial_work import check_stop


def which(name):
    path = platform_utils.client_path(name)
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
        if os.environ.get(k) and platform_utils.client_path(n)
    ]
    if not hits:
        hits = [
            n
            for n in ("claude", "gemini", "codex", "agy")
            if platform_utils.client_path(n)
        ]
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
    names = sorted(re.findall(r"(?m)^(\S[^\r\n]*?) \[Enabled\]", text))
    disabled = sorted(re.findall(r"(?m)^(\S[^\r\n]*?) \[Disabled\]", text))
    require(
        names or "No skills discovered" in text or disabled,
        "Unknown Gemini skills format",
    )
    return names, disabled


def arguments(agent, model, effort, arm, skill=""):
    opts = [] if model == "default" else ["--model", model]
    if agent == "claude":
        if effort != "default":
            opts += ["--effort", effort]
        if arm == "off":
            opts += ["--disable-slash-commands"]
        if skill:
            skill_choice.group(skill)
            opts += ["--input-format", "stream-json"]
        skill_tool = "".join(
            f",Skill({n})" for n in skill_choice.group(skill)
        ) or ",Skill"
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
            "Read,Edit,Write,Glob,Grep,Bash(python *),Bash(python3 *)"
            + (skill_tool if arm == "on" else ""),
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


def claude_initialize(skills=None):
    # Claude Agent SDK control protocol. The Skill(...) permission alone only
    # pre-approves calls. The initialize allowlist filters the model's catalog.
    request = {"subtype": "initialize"}
    if skills is not None:
        request["skills"] = skills
    return (
        json.dumps(dict(type="control_request", request_id="scope", request=request))
        + "\n"
    ).encode()


def _scoped_prompt(prompt, allowed):
    user = dict(type="user", message=dict(role="user", content=prompt),
                parent_tool_use_id=None, session_id="default")
    return (
        claude_initialize(allowed)
        + (json.dumps(user, ensure_ascii=False) + "\n").encode()
    )


def claude_response(events):
    replies = [e["response"] for e in events if e["type"] == "control_response"
               and e["response"].get("request_id") == "scope"]
    require(len(replies) == 1 and replies[0].get("subtype") == "success",
            "Claude did not acknowledge Skill initialization. Check the CLI version.")
    return replies[0]["response"]


def claude_target(exe, wd, env, skill):
    # Resolve shorthand using metadata only, without sending a user message.
    result = sp.run(
        [*exe, "--print", "--verbose", "--strict-mcp-config",
         "--input-format", "stream-json", "--output-format", "stream-json"],
        cwd=wd, env=env, input=claude_initialize(), capture_output=True, timeout=100,
    )
    require(result.returncode == 0, "Cannot query Claude Skill names")
    response = claude_response(jsonevents(result.stdout))
    names = [cmd["name"] for cmd in response["commands"]]
    # Model-only skills may be absent from the slash command menu. Only
    # init.skills from a restricted session can confirm that exact name.
    known = {s.casefold() for n in names for s in (n, n.partition(":")[2])}
    return skill_choice.pack([
        skill_choice.resolve(n, names) if n.casefold() in known else n
        for n in skill_choice.group(skill)
    ])


def skill_file_name(path):
    """Only accept a final SKILL.md path component, not a backup or prose."""
    if not isinstance(path, str):
        return None
    match = re.search(r"(?i)(?:^|/)([\w.:-]+)/SKILL\.md\Z", path.replace("\\", "/"))
    if match and match[1] not in (".", ".."):
        return match[1]
    return None


class _ToolLog:
    """Match each request to later receipts with the same ID in one response."""

    def __init__(self):
        self.calls = {}
        self.results = {}

    def request(self, token, name, args):
        require(
            isinstance(token, str) and token and isinstance(args, dict),
            "Missing tool request ID or parameters",
        )
        require(
            token not in self.calls or self.calls[token] == (name, args),
            "Conflicting tool call ID",
        )
        self.calls[token] = name, args

    def result(self, token, ok):
        # Never attach an early result to a later call or overwrite a failure.
        if token in self.calls:
            self.results[token] = self.results.get(token, True) and ok

    def claude(self, event):
        message = event.get("message")
        if not isinstance(message, dict):
            return
        for item in message.get("content", []):
            if not isinstance(item, dict):
                continue
            if item.get("type") == "tool_use":
                self.request(item.get("id"), item["name"], item["input"])
            elif item.get("type") == "tool_result":
                self.result(
                    item.get("tool_use_id"),
                    not item.get("is_error") and not item.get("error"),
                )

    def gemini(self, event):
        token = event.get("tool_id")
        if event["type"] == "tool_use":
            self.request(token, event["tool_name"], event.get("parameters", {}))
        elif event["type"] == "tool_result":
            ok = event.get("status") == "success" and not event.get("error")
            self.result(token, ok)


def _skill_paths(name, args, arm, succeeded):
    value = str(
        args.get("file_path") or args.get("absolute_path") or args.get("path")
        or args.get("command") or ""
    ).replace("\\", "/")
    if not re.search(r"(?i)\bskill\.md\b", value):
        return ()
    require(arm == "on", "Skill file access attempted in control")
    if not succeeded:
        return ()
    if name in ("Read", "read_file"):
        return (value,)
    if compound_command(value):
        return ()
    return actions(value, Path("."), ".")


def tools(agent, events, arm):
    log = _ToolLog()
    consume = log.claude if agent == "claude" else log.gemini
    for event in events:
        consume(event)

    injected, reads = set(), set()
    for token, (name, args) in log.calls.items():
        succeeded = log.results.get(token, False)
        if name in ("Skill", "activate_skill"):
            require(arm == "on", "Skill activation attempted in control")
            target = args.get("skill") or args.get("name")
            if succeeded and isinstance(target, str) and target.strip():
                injected.add(target.strip())
        elif name in ("Read", "read_file", "Bash", "run_shell_command", "PowerShell"):
            paths = _skill_paths(name, args, arm, succeeded)
            reads.update(target for path in paths if (target := skill_file_name(path)))
    return len(log.calls), sorted(injected), sorted(reads)


def _usage(model, inp, out, total, cache):
    require(
        model and all(type(v) is int for v in (inp, out, total))
        and inp > 0 and total > inp and out >= 0
        and (cache is None or (type(cache) is int and 0 <= cache <= inp)),
        "Missing model or token usage",
    )
    return dict(input_tokens=inp, cached_input_tokens=cache, output_tokens=out,
                 total_tokens=total, unclassified_tokens=total - inp - out)


def _claude_session(init, last, events, arm):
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
    cache = u.get("cache_read_input_tokens")
    parts = (u.get("input_tokens"), u.get("cache_read_input_tokens", 0),
             u.get("cache_creation_input_tokens", 0), u.get("output_tokens"))
    require(all(type(v) is int and v >= 0 for v in parts), "Invalid Claude token usage")
    inp = sum(parts[:3])
    out = u["output_tokens"]
    total = inp + out
    return model, names, _usage(model, inp, out, total, cache)


def _gemini_session(init, last, names):
    require(
        last.get("status") == "success" and names is not None,
        "Gemini session or catalog missing",
    )
    u = last["stats"]
    cache = u.get("cached")
    inp = u["input_tokens"]
    out, total = u["output_tokens"], u["total_tokens"]
    # Gemini's candidate tokens need not exhaust the total minus prompt.
    require(total >= inp + out, "Gemini usage inconsistent")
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
            "Gemini switched models or model unavailable. "
            "Use --model with one concrete model.",
        )
        model = init["model"]
    return model, _usage(model, inp, out, total, cache)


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
        model, names, usage = _claude_session(init, last, events, arm)
    else:
        model, usage = _gemini_session(init, last, names)
    require(arm != "off" or not names, "Control inventory not empty")
    commands, injected, reads = tools(agent, events, arm)
    ev = dict(
        thread=init["session_id"],
        count=len(names),
        names=names,
        model=model,
        requested=init.get("model"),
        native_inventory_verified=True,
        method=EVIDENCE_METHODS[agent],
        injected=injected,
        read_paths=[],
        confirmed=reads,
    )
    return ev, usage, commands


class Native:
    def __init__(self, root, agent, model, effort, skill=""):
        self.root = root
        self.agent = agent
        self.model = model
        self.effort = effort
        self.skill = skill
        self.gemini_disabled = None
        self.exe = which(agent)
        self.env = config_env(agent)
        arguments(agent, model, effort, "on", skill)

    def _environment(self):
        env = self.env.copy()
        root = platform_utils.resolve_venv(
            self.root, Path(__file__).resolve().parents[1], "env"
        )
        env["PATH"] = os.pathsep.join(
            [
                str(platform_utils.venv_bin_dir(root)),
                str(Path(sys.executable).parent),
                env.get("PATH", ""),
            ]
        )
        return env

    def _prepare_gemini(self, arm, wd, env):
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
        env["GEMINI_CLI_TRUST_WORKSPACE"] = "true"
        path = wd / ".gemini/settings.json"
        options = {"skills": {"enabled": arm == "on"}}
        if arm == "off":
            options["tools"] = {"exclude": ["activate_skill"]}
        elif self.skill:
            if self.gemini_disabled is None:
                # Discover once during the probe. Keep previously disabled
                # entries disabled even if workspace lists replace user lists.
                write_json(path, options)
                enabled, disabled = gemini_catalog(self.exe, wd, env)
                self.skill = skill_choice.resolve_group(self.skill, enabled)
                self.gemini_disabled = sorted(
                    (set(enabled) | set(disabled)) - set(skill_choice.group(self.skill))
                )
            options["skills"]["disabled"] = self.gemini_disabled
        write_json(path, options)
        settings = path.read_bytes()
        names, _ = gemini_catalog(self.exe, wd, env)
        require(arm != "off" or not names, "Gemini control has visible skills")
        if arm == "on" and self.skill:
            require(
                sorted(names) == sorted(skill_choice.group(self.skill)),
                "Gemini could not isolate the selected Skill"
            )
        if (self.root / "config.json").exists():
            expected = (
                read_json(self.root / "config.json").get("inventory", {}).get(arm)
            )
            require(
                expected is None or names == expected,
                "Gemini catalog changed before task",
            )
        return names, settings

    def _check_gemini(self, wd, env, names, settings):
        require(
            (wd / ".gemini/settings.json").read_bytes() == settings
            and not (wd / ".env").exists(),
            "Gemini workspace changed",
        )
        require(
            names == gemini_catalog(self.exe, wd, env)[0],
            "Gemini catalog changed during task",
        )

    def _invoke(self, cmd, wd, env, log, timeout, *, scoped=False, **input_options):
        """Create a fresh trace for each call. Never persist Claude account metadata."""
        log.parent.mkdir(exist_ok=True, parents=True)
        check_stop(self.root)
        started = time.time()
        events = None
        with log.open("xb") as stdout, log.with_suffix(".stderr").open("xb") as stderr:
            run = sp.run(
                cmd, cwd=wd, env=env, stdout=sp.PIPE if scoped else stdout,
                stderr=stderr, timeout=timeout, **input_options,
            )
            if scoped:
                events = jsonevents(run.stdout)
                for event in events:
                    if event["type"] != "control_response":
                        stdout.write(
                            (json.dumps(event, ensure_ascii=False) + "\n").encode()
                        )
        return run.returncode, started, time.time(), events

    def _run_info(self, evidence, usage, commands, start, end):
        total = usage.get("total_tokens")
        if total is None:
            total = usage["input_tokens"] + usage["output_tokens"]
        return dict(
            usage=[usage],
            total=total,
            model=evidence["model"],
            effort=self.effort,
            skill_count=evidence["count"],
            start=start,
            end=end,
            seconds=round(end - start, 2),
            commands=commands,
            exit_code=0,
        )

    def call(self, arm, wd, prompt, limit, log):
        env = self._environment()
        names = None
        if self.agent == "gemini":
            names, settings = self._prepare_gemini(arm, wd, env)
        args = [
            *self.exe,
            *arguments(self.agent, self.model, self.effort, arm, self.skill),
        ]
        scoped = self.agent == "claude" and bool(self.skill)
        allowed = skill_choice.group(self.skill) if arm == "on" else []
        data = _scoped_prompt(prompt, allowed) if scoped else prompt.encode("utf8")
        code, start, end, events = self._invoke(
            args, wd, env, log, limit, scoped=scoped, input=data
        )
        require(
            code == 0,
            f"{self.agent} failed. Check local login, quota and logs {log}",
        )
        if names is not None:
            self._check_gemini(wd, env, names, settings)
        if scoped:
            claude_response(events)
        else:
            events = jsonevents(log.read_bytes())
        ev, usage, commands = parse(self.agent, arm, events, names)
        if scoped:
            require(
                sorted(ev["names"]) == sorted(allowed),
                "Claude could not isolate the selected Skill"
            )
        return ev, self._run_info(ev, usage, commands, start, end)

    def probes(self):
        import uuid

        evidence = {}
        if self.agent == "claude" and self.skill:
            self.skill = claude_target(self.exe, self.root, self.env, self.skill)
        for arm in (("on", "off") if self.skill else ("off", "on")):
            check_stop(self.root)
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
                "Use your shell tool to execute exactly python probe.py "
                "in this directory. Do not change any files yourself "
                "or call a skill. After running reply OK.",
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
        pre = read_json(self.root / "preflight" / arm / (k + ".json"))
        log = self.root / "trace" / arm / (k + ".jsonl")
        ev, run = self.call(arm, self.root / arm / k, pre["prompt"], pre["limit"], log)
        run.update(prompt_hash=pre["prompt_hash"], arm=arm, k=k)
        write_json(self.root / "evidence" / arm / (k + ".json"), ev)
        write_json(self.root / "runs" / arm / (k + ".json"), run)
        return run
