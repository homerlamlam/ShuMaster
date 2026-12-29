"""Discover Codex skills after the CLI has loaded its plugin marketplaces."""

import json
import re
import subprocess as sp
import threading
import time
from pathlib import Path

import platform_utils
import skill_choice


class InventoryPending(ValueError):
    """Plugin discovery failed to settle within one app-server session."""


def codex_exe():
    return platform_utils.client_path("codex")


def list_skills(cwd, flags):
    """Read metadata only. No thread or model turn is started."""
    with sp.Popen(
        [codex_exe(), "app-server", *flags],
        cwd=cwd,
        stdin=sp.PIPE,
        stdout=sp.PIPE,
        stderr=sp.DEVNULL,
    ) as proc:

        def request(method, params, ident=None):
            msg = {"method": method, "params": params}
            if ident is not None:
                msg["id"] = ident
            proc.stdin.write(json.dumps(msg).encode() + b"\n")
            proc.stdin.flush()
            if ident is None:
                return
            for line in proc.stdout:
                reply = json.loads(line)
                if reply.get("id") == ident:
                    if "error" in reply:
                        raise ValueError(f"Codex {method} failed: {reply['error']}")
                    return reply["result"]
            raise ValueError(f"Codex app-server stopped or timed out during {method}")

        timer = threading.Timer(60, proc.kill)
        timer.start()
        try:
            request(
                "initialize", {"clientInfo": {"name": "shumaster", "version": "1"}}, 1
            )
            request("initialized", {})
            dirs = [str(cwd)]
            # Without this barrier, skills/list can return only local/bundled skills.
            plugins = request("plugin/list", {"cwds": dirs}, 2)
            if plugins.get("marketplaceLoadErrors"):
                raise InventoryPending("Codex plugin marketplace load failed")
            previous = None
            stable = 0
            # Remote plugins may finish loading after plugin/list replies.
            for ident in range(3, 15):
                result = request(
                    "skills/list", {"cwds": dirs, "forceReload": True}, ident
                )
                (entry,) = result["data"]
                if Path(entry["cwd"]).resolve() != cwd.resolve():
                    raise ValueError("Unexpected Codex inventory directory")
                if entry["errors"]:
                    raise InventoryPending("Incomplete Codex skill inventory")
                skills = entry["skills"]
                current = sorted((s["path"], s["name"], s["enabled"]) for s in skills)
                stable = stable + 1 if current == previous else 1
                if stable >= 4:
                    return skills
                previous = current
                time.sleep(0.5)
            raise InventoryPending("Codex skill inventory did not stabilize")
        finally:
            timer.cancel()
            proc.kill()


def visible_paths(skills):
    paths = set()
    for item in skills:
        if not item["enabled"]:
            continue
        path = Path(item["path"])
        if not path.is_absolute() or path.name != "SKILL.md" or not path.is_file():
            raise ValueError(f"Invalid Codex skill path: {path}")
        # Explicit-only skills are enabled but absent from the developer prompt.
        policy = path.parent / "agents/openai.yaml"
        if policy.is_file() and re.search(
            r"(?m)^[ \t]+allow_implicit_invocation:[ \t]*false[ \t]*(?:#.*)?$",
            policy.read_text("utf-8-sig"),
        ):
            continue
        if path in paths:
            raise ValueError(f"Duplicate Codex skill path: {path}")
        paths.add(path)
    if not paths:
        raise ValueError("No visible Codex skills")
    return paths


def select_skill(skills, requested):
    """Resolve CLI names and the directory keys emitted by the audit dashboard."""
    key = requested.casefold()
    matches = []
    for item in skills:
        name = item["name"]
        folder = Path(item["path"]).parent.name
        aliases = {name.casefold(), name.split(":", 1)[-1].casefold()}
        if key in aliases or (":" not in key and key == folder.casefold()):
            matches.append((item, name if key in aliases else folder))
    if len(matches) != 1 or not skill_choice.valid(requested):
        raise ValueError("Selected Codex skill unavailable or ambiguous")
    item, resolved = matches[0]
    # A name override replaces the user's settings, so a hidden namesake
    # must never become enabled as a side effect of keeping this name.
    if (not item["enabled"] or not skill_choice.valid(item["name"])
            or sum(s["name"].casefold() == item["name"].casefold() for s in skills) != 1
            or Path(item["path"]) not in visible_paths(skills)):
        raise ValueError("Selected Codex skill disabled, ambiguous or not visible")
    target = {"name": item["name"], "path": item["path"]}
    if resolved != item["name"]:
        target["alias"] = resolved
    return target


def only_target(skills, target):
    """The CLI can enable additional explicit-only skills missing from the prompt."""
    enabled = sorted((s["name"], s["path"]) for s in skills if s["enabled"])
    return enabled == sorted((t["name"], t["path"]) for t in target)


def override(skills):
    # Qualified names keep Windows commands short and leave plugin tools intact.
    # Include already-disabled entries since the override replaces skills.config.
    names = sorted({item["name"] for item in skills})
    parts = [
        "{name=" + json.dumps(name, ensure_ascii=False) + ",enabled=false}"
        for name in names
    ]
    return ["-c", "skills.config=[" + ",".join(parts) + "]"]
