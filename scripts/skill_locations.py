"""Skill roots and manifest filters, independent of session and audit state."""

import os
import stat
from itertools import groupby
from operator import itemgetter
from pathlib import Path

WORKSPACE_SKILL_DIRS = (
    (".agents/skills", "共享"),
    (".codex/skills", "Codex"),
    (".claude/skills", "Claude Code"),
    (".cursor/skills", "Cursor"),
    (".windsurf/skills", "Windsurf"),
    (".gemini/skills", "Gemini CLI"),
    (".github/skills", "GitHub Copilot"),
    (".qwen/skills", "Qwen Code"),
    (".kimi/skills", "Kimi CLI"),
    (".cline/skills", "Cline"),
    (".clinerules/skills", "Cline"),
    (".roo/skills", "Roo Code"),
    (".opencode/skills", "OpenCode"),
    (".trae/skills", "Trae"),
    (".kiro/skills", "Kiro"),
)


def personal_folders(home, xdg, codex, claude, gemini, agy_cli):
    """Read adjacent shared roots once, in discovery order, without resolving links."""
    ag = home / ".gemini"
    locations = [
        (home / ".agents/skills", "共享"),
        (xdg / "agents/skills", "Amp"),
        (xdg / "agents/skills", "Kimi CLI"),
        (xdg / "opencode/skills", "OpenCode"),
        (home / ".qwen/skills", "Qwen Code"),
        (home / ".kimi/skills", "Kimi CLI"),
        (home / ".cursor/skills", "Cursor"),
        (home / ".codeium/windsurf/skills", "Windsurf"),
        (home / ".windsurf/skills", "Windsurf"),
        (home / ".copilot/skills", "GitHub Copilot"),
        (home / ".trae/skills", "Trae"),
        (home / ".kiro/skills", "Kiro"),
        (xdg / "amp/skills", "Amp"),
        (xdg / "goose/skills", "Goose"),
        (home / ".cline/skills", "Cline"),
        (home / ".roo/skills", "Roo Code"),
        (codex / "skills", "Codex"),
        (claude / "skills", "Claude Code"),
        (gemini / "skills", "Gemini CLI"),
        (ag / "skills", "Antigravity"),
        (ag / "config/skills", "Antigravity"),
        (agy_cli / "skills", "Antigravity"),
        (ag / "antigravity/skills", "Antigravity"),
    ]
    for base, entries in groupby(locations, key=itemgetter(0)):
        yield base, tuple(client for _, client in entries)


def scan_subdir(path):
    """Don't recurse into parked skill trees or junctions (including Python 3.11)."""
    if path.name.lower().endswith("-disabled") or path.is_symlink():
        return False
    try:
        return (
            os.name != "nt"
            or not path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
        )
    except OSError:
        return False


def manifest_list(value):
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError("Invalid manifest filter")
    return value


def manifest_files(base, boundary, item, blocked):
    """Apply exclusions before opening a file. Never broaden an invalid filter."""
    raw = item["path"]
    if not isinstance(raw, str) or Path(raw).anchor or ".." in Path(raw).parts:
        raise ValueError("Invalid manifest path")
    folder = base / raw
    if not folder.resolve().is_relative_to(boundary):
        raise ValueError("Manifest path outside discovery root")
    only = item.get("include_only")
    if only is not None:
        manifest_list(only)
    excluded = blocked.union(manifest_list(item.get("exclude", [])))
    if folder.name == "SKILL.md":
        folder = folder.parent
    if (folder / "SKILL.md").is_file():
        names = ["."]
    elif only is not None:
        names = only
    else:
        names = [p.name for p in folder.iterdir() if p.is_dir()]
    for name in names:
        if Path(name).anchor or ".." in Path(name).parts:
            continue
        file = folder / name / "SKILL.md"
        if any(p.lower().endswith("-disabled") for p in file.relative_to(base).parts):
            continue
        if name in excluded or file.parent.name in excluded:
            continue
        if file.is_file() and file.resolve().is_relative_to(boundary):
            yield file
