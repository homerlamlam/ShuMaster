"""Record Codex auto-listing exceptions at scan time without starting a client."""

import re
import stat
from pathlib import Path

if __package__:
    from .local_profile import _redirected
else:
    from local_profile import _redirected

_POLICY = re.compile(r"""^(?:policy|'policy'|"policy")\s*:\s*(.*)$""")
_IMPLICIT = re.compile(
    r"""^(?:allow_implicit_invocation|['"]allow_implicit_invocation['"])\s*:\s*(.*)$"""
)
_LIMIT = 64 * 1024


def _explicit_policy(text):
    """Recognize only a direct boolean under one top-level policy mapping."""
    lines = []
    for raw in text.splitlines():
        line = re.sub(r"(^|\s)#.*", "", raw).rstrip()
        if line:
            lines.append(line)
    roots = [(i, m[1]) for i, line in enumerate(lines) if (m := _POLICY.match(line))]
    if len(roots) != 1:
        return False
    index, inline = roots[0]
    if inline:
        if not (inline.startswith("{") and inline.endswith("}")):
            return False
        fields = [inline[1:-1].strip().removesuffix(",").strip()]
    else:
        fields = []
        indent = None
        for line in lines[index + 1:]:
            spaces = len(line) - len(line.lstrip(" "))
            if not spaces:
                break
            if indent is None:
                indent = spaces
            if spaces < indent:
                return False
            if spaces == indent:
                fields.append(line[indent:])
    values = [m[1] for field in fields if (m := _IMPLICIT.match(field))]
    return len(values) == 1 and values[0] in {"false", "False", "FALSE"}


def _explicit_only(path):
    policy = path.parent / "agents" / "openai.yaml"
    try:
        if _redirected(policy.parent.lstat()):
            return False
        info = policy.lstat()
        if _redirected(info) or not stat.S_ISREG(info.st_mode) or info.st_size > _LIMIT:
            return False
        with policy.open("rb") as stream:
            raw = stream.read(_LIMIT + 1)
        return len(raw) <= _LIMIT and _explicit_policy(raw.decode("utf-8-sig"))
    except (OSError, UnicodeError, ValueError):
        return False


def _package(path, cache):
    """Only the configured Codex home can establish a marketplace and plugin."""
    if not path.is_relative_to(cache):
        return None
    parts = path.relative_to(cache).parts
    if (
        len(parts) != 6 or ".." in parts
        or parts[3] != "skills" or parts[-1].lower() != "skill.md"
    ):
        return None
    return parts[:2]


def annotate_codex_catalog(rows, cache, snapshot):
    """Preserve raw visibility. Add reasons only for absent, otherwise eligible rows."""
    listed = {key for path in snapshot if (key := _package(Path(path), cache))}
    markets = {market for market, _ in listed}
    # A remote directory on disk alone is not evidence. Mixed catalogs are ambiguous.
    remote = "openai-curated-remote" in markets and "openai-curated" not in markets
    for row in rows:
        row.pop("codex_catalog_exclusion", None)
        if (
            row["group"] not in ("插件", "个人")
            or row.get("configured_enabled") is False
            or row.get("conditional")
            or "Codex" not in row["applicable_clients"]
            or row["visibility_by_client"].get("Codex") != "未在最近清单"
        ):
            continue
        path = Path(row["path"])
        package = _package(path, cache) if row["group"] == "插件" else None
        if (
            package and remote and package[0] == "openai-curated"
            and row.get("configured_enabled") is True
        ):
            row["codex_catalog_exclusion"] = "local_curated"
        elif _explicit_only(path):
            row["codex_catalog_exclusion"] = "explicit_only"
        elif (
            package and package not in listed and row.get("configured_enabled") is None
        ):
            row["codex_catalog_exclusion"] = "unverified_cache"
