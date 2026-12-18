"""Only expose model names and supported choices, never raw CLI output."""

import json
import re
import subprocess
from pathlib import Path

import native

CONFIG = Path(__file__).resolve().parents[1] / "assets/models.json"
COMMANDS = {"codex": ["debug", "models"], "agy": ["models"]}
TOKEN = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,119}")
VARIANT = re.compile(r"(.+)-(none|minimal|low|medium|high|xhigh|max|ultra)")


def choices(agent, rows):
    models = {}
    for key, label, levels in rows:
        if not TOKEN.fullmatch(key) or not label or len(label) > 120:
            continue
        options = {}
        if agent != "agy" or not levels:
            options["default"] = [key, "default"]
        for level in levels.split():
            if not TOKEN.fullmatch(level) or level == "default":
                continue
            pair = [key + "-" + level, "default"] if agent == "agy" else [key, level]
            if TOKEN.fullmatch(pair[0]):
                options[level] = pair
        if options:
            models[key] = dict(label=label, options=options)
    if not models:
        raise ValueError("Empty model list")
    if agent != "agy":
        models["default"] = dict(label="客户端默认模型", options={"default": ["default", "default"]})
    return models


def presets():
    return {k: choices(k, v) for k, v in json.loads(CONFIG.read_bytes()).items()}


def parse(agent, raw):
    if agent == "codex":
        return choices(agent, (
            (m["slug"], m.get("display_name") or m["slug"],
             " ".join(v["effort"] for v in m.get("supported_reasoning_levels", [])))
            for m in json.loads(raw)["models"] if m.get("visibility") == "list"
        ))
    groups = {}
    for line in raw.splitlines():
        key, sep, label = line.partition("\t")
        if not sep or not TOKEN.fullmatch(key):
            continue
        match = VARIANT.fullmatch(key)
        if match and label.lower().endswith("(" + match[2] + ")"):
            base, level = match.groups()
            groups.setdefault(base, (label.rsplit("(", 1)[0].strip(), []))[1].append(level)
        else:
            groups[key] = (label.strip(), [])
    return choices(agent, ((k, name, " ".join(levels)) for k, (name, levels) in groups.items()))


def discover(agent):
    result = subprocess.run(
        [*native.which(agent), *COMMANDS[agent]], stdin=subprocess.DEVNULL,
        capture_output=True, timeout=18, check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return parse(agent, result.stdout.decode("utf8"))
