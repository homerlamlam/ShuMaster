"""Only expose model names and supported choices, never raw CLI output."""

import json
import os
import re
import subprocess
from pathlib import Path

import native
import platform_utils

CONFIG = Path(__file__).resolve().parents[1] / "assets/models.json"
COMMANDS = {"codex": ["debug", "models"], "agy": ["models"]}
TOKEN = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,119}")
# Some native clients expose provider/model IDs. Never treat IDs as paths.
MODEL_ID = re.compile(r"(?=.{1,120}\Z)(?:[A-Za-z0-9][A-Za-z0-9_.-]*/)?[A-Za-z0-9][A-Za-z0-9_.-]*")
FAMILIES = {
    "GPT": r"gpt|o[1-9]\b|chatgpt",
    "Gemini": r"gemini",
    "Claude": r"claude",
    "DeepSeek": r"deep[-_ ]?seek|深度求索",
    "MiniMax": r"mini[-_ ]?max|海螺",
    "GLM": r"(?:chat)?glm|智谱|zhipu|z\.ai\b",
    "Qwen": r"qwen|qwq|qvq|千问|通义",
    "Kimi": r"kimi|moonshot|月之暗面",
    "豆包": r"doubao|豆包|seed[-_ ]?(?:code|\d)",
    "混元": r"hunyuan|混元|hy[-_ ]?\d",
    "文心": r"ernie|文心",
    "MiMo": r"mimo|小米",
    "讯飞星火": r"sparkdesk|spark[-_ ]?(?:max|pro|lite|x|4)|讯飞|星火",
    "阶跃星辰": r"stepfun|step[-_ ]?\d|阶跃",
    "百川": r"baichuan|百川",
    "零一万物": r"yi[-_ ](?:\d|lightning|large|medium)|零一万物",
    "商汤日日新": r"sensenova|sensechat|日日新",
    "京东言犀": r"joyai|言犀",
    "快手快意": r"kwai[-_ ]?kat|kat[-_ ]?coder|快意",
    "Grok": r"grok",
    "Llama": r"llama",
    "Mistral": r"mistral|mixtral|codestral|devstral|ministral",
    "Gemma": r"gemma",
    "Cohere": r"cohere|command[-_ ](?:a|r)",
    "Amazon Nova": r"(?:amazon[. _-])?nova[-_ ](?:pro|lite|micro|premier|\d)",
    "Phi": r"phi[-_ ]?\d",
}


def family(key, label):
    # Prefer the model's own ID over its namespace or a marketing label.
    for value in (key.split("/")[-1], label, key):
        for name, pattern in FAMILIES.items():
            if re.search(r"(?<![a-z0-9])(?:" + pattern + ")", value, re.I):
                return name
    return "其他"


VARIANT = re.compile(r"(.+)-(none|minimal|low|medium|high|xhigh|max|ultra)")


def choices(agent, rows):
    models = {}
    for key, label, levels in rows:
        if not MODEL_ID.fullmatch(key) or not label or len(label) > 120:
            continue
        options = {}
        if agent != "agy" or not levels:
            options["default"] = [key, "default"]
        for level in levels.split():
            if not TOKEN.fullmatch(level) or level == "default":
                continue
            pair = [key + "-" + level, "default"] if agent == "agy" else [key, level]
            if MODEL_ID.fullmatch(pair[0]):
                options[level] = pair
        if options:
            models[key] = dict(label=label, family=family(key, label), options=options)
    if not models:
        raise ValueError("Empty model list")
    if agent != "agy":
        models["default"] = dict(label="客户端默认模型", options={"default": ["default", "default"]})
    return models


def presets():
    return {k: choices(k, v) for k, v in json.loads(CONFIG.read_bytes()).items()}


def claude_models():
    """Read only model IDs from an explicitly configured compatible client."""
    names = ["ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL",
             "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_HAIKU_MODEL"]
    raw_cfg = {}
    config = {}
    path = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"
    if path.is_file():
        try:
            loaded = json.loads(path.read_text("utf-8-sig"))
            if isinstance(loaded, dict):
                raw_cfg = loaded
                config = loaded.get("env", {})
        except (OSError, ValueError, AttributeError):
            raw_cfg = {}
            config = {}
    if not isinstance(config, dict):
        config = {}
    if not os.environ.get("ANTHROPIC_BASE_URL", config.get("ANTHROPIC_BASE_URL")):
        return presets()["claude"]
    ids = [os.environ.get(k, config.get(k)) for k in names]
    if isinstance(raw_cfg.get("model"), str):
        ids.append(raw_cfg["model"])
    seen = set()
    rows = []
    for m in ids:
        if (
            isinstance(m, str)
            and m not in seen
            and MODEL_ID.fullmatch(m)
            and not m.lower().startswith(("sk-", "api-", "token-"))
        ):
            seen.add(m)
            rows.append((m, m, ""))
    if rows:
        return choices("claude", rows)
    return {"default": dict(label="客户端默认模型", options={"default": ["default", "default"]})}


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
        if not sep or not MODEL_ID.fullmatch(key):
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
        creationflags=platform_utils.no_window_flags(),
    )
    return parse(agent, result.stdout.decode("utf8"))
