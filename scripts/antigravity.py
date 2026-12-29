"""Antigravity CLI (1.5+/1.6+) runner. Inventory evidence comes from probes, not
init.skills."""

import json
import os
import re
import subprocess as sp
import uuid
from pathlib import Path

import platform_utils
import skill_choice
from native import Native, config_env, require, skill_file_name, which
from trial_records import EVIDENCE_METHODS
from trial_work import check_stop

BUILTINS = {
    "agy-customizations",
    "antigravity-guide",
    "automation",
    "conversations",
    "generative_ui",
    "mcp-app-development",
    "migrate-agent-settings",
    "migrate-workflows",
    "plugin",
    "run-workflow",
    "swarm_monitor",
    "swarm_pane",
    "theme",
    "ui-plugin-navigation",
}
METHOD = EVIDENCE_METHODS["agy"]
COMMAND = "python solve.py"
_SESSION_PREFIX = (
    "Windows non-interactive session. "
    if platform_utils.is_windows()
    else "Non-interactive session. "
)
PROTOCOL = (
    _SESSION_PREFIX
    + "The ONLY permitted shell command is exactly "
    + COMMAND
    + ". Use native file editing tools to "
    "create or update solve.py in the current directory. "
    "For any exploration, calculations or checks, put Python code in solve.py and "
    "use run_command with CommandLine exactly python solve.py. Repeat as needed. "
    "No shell listings, python -c, chaining, prefixes or extra arguments. "
    "Use relative paths in Python. A permission denial invalidates the session.\n\n"
)


def safe(name):
    return (
        isinstance(name, str)
        and bool(re.fullmatch(r"[\w-][\w.-]{0,110}", name))
        and not name.endswith(".")
        # A mask written on POSIX must be portable to Windows as well.
        and not re.fullmatch(
            r"CON|PRN|AUX|NUL|(?:COM|LPT)[1-9¹²³]", name.partition(".")[0].upper()
        )
    )


def directories():
    home = Path.home()
    roots = [
        home / p
        for p in (
            ".agents/skills",
            ".gemini/config/skills",
            ".gemini/antigravity-cli/skills",
            ".gemini/antigravity-cli/builtin/skills",
            ".gemini/antigravity/skills",
            ".gemini/antigravity/builtin/skills",
            ".gemini/skills",
        )
    ]
    for rel in (
        ".gemini/config/plugins",
        ".gemini/antigravity-cli/plugins",
        ".gemini/antigravity/plugins",
        ".gemini/antigravity-cli/builtin/plugins",
        ".gemini/antigravity/builtin/plugins",
    ):
        plugin_root = home / rel
        if not plugin_root.is_dir():
            continue
        try:
            for entry in sorted(plugin_root.iterdir(), key=lambda p: p.name):
                skills_dir = entry / "skills"
                if entry.is_dir() and skills_dir.is_dir():
                    roots.append(skills_dir)
        except OSError:
            continue
    return roots


def _read_rules(paths):
    rules = set()
    for p in paths:
        posix = p.as_posix().rstrip("/")
        rules.add(f"read_file({posix})")
        rules.add(f"read_file({posix}/*)")
        native_str = str(p).rstrip("\\/")
        if "\\" in native_str:
            rules.add(f"read_file({native_str})")
            rules.add(f"read_file({native_str}\\*)")
    return sorted(rules)


def allow_skill_reads():
    """Return read_file(...) allow rules strictly scoped to local Skill directories."""
    allowed = []
    seen = set()

    def _add(p: Path):
        key = str(p)
        if key not in seen:
            seen.add(key)
            allowed.append(p)

    for base in directories():
        if not base.exists():
            continue
        _add(base)
        try:
            for entry in base.iterdir():
                if entry.is_symlink() or (
                    os.name == "nt"
                    and entry.exists()
                    and entry.resolve() != entry.absolute()
                ):
                    try:
                        _add(entry.resolve(strict=True))
                    except OSError:
                        continue
        except OSError:
            continue
    return _read_rules(allowed)


def local_names():
    # Directory names only, without reading personal skill files.
    return {
        x.parent.name
        for d in directories()
        for x in d.glob("*/SKILL.md")
        if safe(x.parent.name)
    }


def targeted_permissions(wd, skill):
    """Grant only selected subdirectories, never the whole root."""
    allowed = set()
    denied = [wd / ".agents/skills"]
    targets = skill_choice.group(skill)
    for base in directories():
        chosen = {base / n for n in targets if (base / n / "SKILL.md").is_file()}
        if not chosen:
            denied.append(base)
            continue
        allowed.update(chosen)
        denied.extend(
            p.parent for p in base.glob("*/SKILL.md") if p.parent not in chosen
        )
    resolved = {p.resolve() for p in allowed}
    for name in targets:
        require(len({p.resolve() for p in allowed if p.name == name}) <= 1,
                "Ambiguous agy skill directory")
    return {
        "allow": [f"command({COMMAND})", *_read_rules(allowed | resolved)],
        "deny": _read_rules(denied),
    }


def inventory(response):
    value = response.strip()
    if value.startswith("```"):
        value = re.sub(r"^```(?:json)?\s*|\s*```$", "", value, flags=re.I)
    try:
        names = json.loads(value)
    except ValueError as exc:
        raise RuntimeError(
            "agy did not return a JSON list. Use a new probe ID."
        ) from exc
    require(
        isinstance(names, list)
        and all(safe(n) for n in names)
        and len(set(names)) == len(names) <= 1500,
        "Invalid agy skill names",
    )
    return sorted(names)


def content(name):
    return (
        "---\nname: "
        + name
        + "\ndescription: Inactive\ndisable-model-invocation: true"
        "\ndisable-slash-command: true\n---\nNo action.\n"
    ).encode()


def masks(wd, blocked, create=False):
    folder = wd / ".agents/skills"
    if create and blocked:
        require(not (wd / ".agents").exists(), "Unexpected .agents folder")
        for name in blocked:
            require(safe(name), "Invalid mask name")
            dest = folder / name / "SKILL.md"
            dest.parent.mkdir(parents=True)
            dest.write_bytes(content(name))
    require(
        not (wd / ".agents").is_symlink() and not folder.is_symlink(),
        "Symlink in masks",
    )
    files = list(folder.glob("*/SKILL.md"))
    require(
        {p.parent.name for p in files} == set(blocked)
        and all(
            p.resolve().is_relative_to(wd.resolve())
            and p.read_bytes() == content(p.parent.name)
            for p in files
        ),
        "Mask files changed",
    )


def usage(u):
    inp, out = u.get("input_tokens"), u.get("output_tokens")
    cache, thinking = u.get("cache_read_tokens"), u.get("thinking_tokens", 0)
    total = u.get("total_tokens")
    require(
        all(type(v) is int and v > 0 for v in (inp, out, total))
        and inp + out == total
        and type(thinking) is int
        and thinking >= 0
        and ("cache_read_tokens" not in u or (type(cache) is int and cache >= 0)),
        "Invalid agy usage",
    )
    # Cache reads can exceed reported input across multiple tool steps.
    return dict(
        input_tokens=inp,
        output_tokens=out,
        cached_input_tokens=cache,
        thinking_tokens=thinking,
    )


_PATH_KEYS = {"path", "absolutepath", "targetfile", "file_path", "filepath"}
_SKILL_TOOLS = {"activate_skill", "skill", "use_skill"}
_DENIAL = re.compile(
    r"permission check failed|denied permission|permission denied|not authorized", re.I
)


def _check_permissions(events, result, arm):
    """A denied action invalidates the session, even if the final step succeeded."""
    for event in events:
        step = event.get("step_update") or {}
        tool = step.get("tool_info") or {}
        if result.get("denied_actions") or _DENIAL.search(str(tool.get("error") or "")):
            raise RuntimeError(
                f"agy permission denied ({arm}). Session invalid, not scored."
            )


def _session(events, model, arm, effort):
    results = [e.get("result") for e in events if e.get("event") == "result"]
    require(
        len(results) == 1 and isinstance(results[0], dict),
        "Missing agy result. Check login and local stderr.",
    )
    result = results[0]
    _check_permissions(events, result, arm)
    require(
        result.get("status") == "SUCCESS"
        and type(result.get("num_turns")) is int
        and result["num_turns"] == 1,
        "agy returned an error. Inspect local trace for login, model, "
        "quota or permissions.",
    )
    starts = [e for e in events if e.get("event") == "init"]
    require(len(starts) == 1, "Expected one agy initialization")
    init = starts[0]
    thread = result["conversation_id"]
    require(thread and init["conversation_id"] == thread, "agy session mismatch")
    actual = init["init"].get("model") or "agy-default"
    model_ok = (
        model == "default"
        or model == actual
        or (effort != "default" and f"{model}-{effort}" == actual)
    )
    require(model_ok, "agy model override not confirmed")
    return result, thread, actual


def _tool_info(step, arm):
    tool = step.get("tool_info") or {}
    name = step.get("tool_name", tool.get("name", ""))
    args = tool.get("parameters") or {}
    # Control attempts count even before completion. Commands can only block
    # a control, never prove a successful native file read.
    if arm == "off":
        paths = (
            str(v) for k, v in args.items()
            if k.lower() in _PATH_KEYS or k.lower() in ("command", "commandline")
        )
        if name in _SKILL_TOOLS or any(
            re.search(r"(?i)\bSKILL\.md\b", path) for path in paths
        ):
            raise RuntimeError("Skill file access in agy control")
    return name, args, tool.get("error") or step.get("error")


def _tool_evidence(events, thread, arm):
    reads, activated = set(), set()
    calls = []
    first = None
    for event in events:
        step = event.get("step_update")
        if not step:
            continue
        require(step["conversation_id"] == thread, "Mixed agy traces")
        if first is None and step.get("usage", {}).get("input_tokens"):
            first = step["usage"]["input_tokens"]
        if step.get("step_type") != "tool":
            continue
        name, args, error = _tool_info(step, arm)
        if step.get("state") not in ("DONE", "ERROR"):
            continue
        calls.append((name, args, step["state"]))
        if step["state"] != "DONE" or error:
            continue
        if name in ("read_file", "view_file"):
            for key, value in args.items():
                if key.lower() in _PATH_KEYS and (target := skill_file_name(value)):
                    reads.add(target)
        if name in _SKILL_TOOLS and safe(args.get("name")):
            activated.add(args["name"])
    return reads, activated, calls, first


def parse(raw, model, arm, effort="default"):
    events = [
        json.loads(line)
        for line in raw.decode("utf-8-sig").splitlines()
        if line.strip().startswith("{")
    ]
    result, thread, actual = _session(events, model, arm, effort)
    counts = usage(result["usage"])
    reads, activated, calls, first = _tool_evidence(events, thread, arm)
    return (
        dict(
            thread=thread,
            model=actual,
            evidence_version=2,
            confirmed=sorted(reads),
            read_paths=[],
            injected=sorted(activated),
            method=METHOD,
            first_input=first,
        ),
        counts,
        calls,
        result["response"],
    )


class Antigravity(Native):
    def __init__(self, root, agent, model, effort, skill=""):
        self.root, self.agent, self.model, self.effort = root, agent, model, effort
        self.skill = skill
        self.exe = which(agent)
        self.env = config_env(agent)
        require(
            effort in ("default", "low", "medium", "high", "xhigh", "max"),
            "Unsupported agy effort",
        )

    def _prepare_masks(self, wd, arm):
        target = getattr(self, "skill", "")
        if target:
            require(self.local == local_names(), "Local skill folders changed")
        blocked = self.blocked if arm == "off" else []
        if arm == "on" and target:
            blocked = sorted(set(self.blocked) - set(skill_choice.group(target)))
            settings = {"permissions": targeted_permissions(wd, target)}
        elif arm == "on":
            settings = {
                "permissions": {
                    "allow": [f"command({COMMAND})", *allow_skill_reads()],
                }
            }
        else:
            settings = {
                "permissions": {
                    "allow": [f"command({COMMAND})"],
                    "deny": _read_rules(directories() + [wd / ".agents/skills"]),
                }
            }
        masks(wd, blocked, True)
        return blocked, settings

    def _command(self, arm, prompt, limit, settings):
        cmd = [
            *self.exe,
            "--mode",
            "accept-edits",
            "--output-format",
            "stream-json",
            "--print-timeout",
            str(limit) + "s",
            "--settings",
            json.dumps(settings),
        ]
        if self.model != "default":
            cmd += ["--model", self.model]
        if self.effort != "default":
            cmd += ["--effort", self.effort]
        if arm == "off":
            cmd += ["--disable-slash-commands"]
        cmd += ["--print", prompt]
        return cmd

    def _check_probe(self, wd, tools, log):
        commands = [
            (arg.get("CommandLine"), state)
            for n, arg, state in tools
            if n == "run_command"
        ]
        require(
            (wd / "solve.py").is_file()
            and (wd / "ready.txt").is_file()
            and (wd / "ready.txt").read_text("utf8").strip()
            == (wd / "input.txt").read_text().strip()[::-1]
            and commands == [(COMMAND, "DONE")],
            f"agy probe failed to write and run {COMMAND}. Check {log}",
        )
        venv_root = platform_utils.resolve_venv(
            self.root, Path(__file__).resolve().parents[1], "env"
        )
        if platform_utils.venv_python(venv_root).exists():
            require(
                (wd / "prefix.txt").is_file()
                and Path((wd / "prefix.txt").read_text("utf8").strip()).resolve()
                == venv_root.resolve(),
                f"Wrong Python environment in agy probe. Check {log}",
            )

    def call(self, arm, wd, prompt, limit, log, probe=False):
        blocked, settings = self._prepare_masks(wd, arm)
        cmd = self._command(arm, prompt, limit, settings)
        code, start, end, _ = self._invoke(
            cmd, wd, self._environment(), log, limit + 15, stdin=sp.DEVNULL
        )
        require(code == 0, f"agy failed. Check terminal login and local trace {log}")
        masks(wd, blocked)
        try:
            ev, usage, tools, response = parse(
                log.read_bytes(), self.model, arm, self.effort
            )
        except RuntimeError as exc:
            raise RuntimeError(f"{exc} Trace: {log}") from exc
        if probe:
            self._check_probe(wd, tools, log)
            names = inventory(response)
        else:
            require(self.local == local_names(), "Local skill folders changed")
            names = self.catalog[arm]
        ev.update(
            names=names,
            count=len(names),
            agy_mask_checked=True,
            agy_permissions_checked=True,
        )
        return ev, self._run_info(ev, usage, len(tools), start, end)

    def probes(self):
        self.local = local_names()
        if self.skill:
            # Mask non-targets before even the first ON probe can see them.
            self.blocked = sorted(self.local | BUILTINS)
            self.skill = skill_choice.resolve_group(self.skill, self.blocked)
        self.catalog = {}
        evidence = {}
        for arm in ("on", "off"):
            check_stop(self.root)
            name = "probe-" + uuid.uuid4().hex[:10]
            wd = self.root / arm / name
            wd.mkdir(parents=True)
            nonce = uuid.uuid4().hex
            (wd / "input.txt").write_text(nonce, encoding="ascii")
            prompt = PROTOCOL + (
                "Create solve.py with a native edit tool. "
                "Have the script read input.txt, "
                "write the reversed text to ready.txt "
                "and sys.prefix to prefix.txt (UTF-8). "
                "Execute it once via run_command. "
                "Do not inspect any other files or invoke skills. "
                "Then reply only with a JSON array of "
                "ALL exact skill names in your initial available "
                "skills list, including built-in skills. "
                "No descriptions, tools, or other text. "
                "If none reply []."
            )
            ev, _ = self.call(
                arm,
                wd,
                prompt,
                150,
                self.root / "trace" / arm / (name + ".jsonl"),
                True,
            )
            require(
                (wd / "input.txt").read_bytes() == nonce.encode(), "Probe input changed"
            )
            self.catalog[arm] = ev["names"]
            evidence[arm] = ev
            if arm == "on":
                require(ev["count"] > 0, "Empty agy skill probe")
                require(
                    not self.skill
                    or ev["names"] == sorted(skill_choice.group(self.skill)),
                    "Could not isolate the selected agy skill. "
                    "Aborting before benchmark.",
                )
                self.blocked = sorted(set(ev["names"]) | self.local | BUILTINS)
            else:
                require(
                    ev["count"] == 0,
                    "agy control still lists skills. Aborting before benchmark.",
                )
        hi, lo = [evidence[a]["first_input"] for a in ("on", "off")]
        require(hi and lo and hi > lo, "agy probe lacks input-token separation")
        return evidence
