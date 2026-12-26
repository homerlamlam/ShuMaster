"""Read local Claude Desktop and VS Code declarations without loading either client."""

import json
import os
import re
import stat
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

if __package__:
    from .health_common import norm
    from .platform_utils import scan_path, sqlite_snapshot_uri
else:
    from health_common import norm
    from platform_utils import scan_path, sqlite_snapshot_uri


def _roots(home):
    root = Path.home() if home is None else Path(home)

    def configured(name, fallback):
        if home is None and os.getenv(name) and Path(os.environ[name]).is_absolute():
            return Path(os.environ[name])
        return fallback

    claude = []
    if sys.platform == "win32":
        config = configured("APPDATA", root / "AppData/Roaming")
        local = configured("LOCALAPPDATA", root / "AppData/Local")
        claude.extend(
            p / "LocalCache/Roaming/Claude"
            for p in (local / "Packages").glob("Claude_*")
        )
    elif sys.platform == "darwin":
        config = root / "Library/Application Support"
    else:
        config = configured("XDG_CONFIG_HOME", root / ".config")
    claude.append(config / "Claude")
    for folder in claude:
        base = folder / "local-agent-mode-sessions/skills-plugin"
        yield "Claude Desktop", base, None
    for folder, edition in (
        (".vscode", "Code"),
        (".vscode-insiders", "Code - Insiders"),
    ):
        yield "VS Code", root / folder / "extensions", config / edition / "User"


def _relative(root, name, *, single=False):
    """Only local descendants, even with Windows syntax on a POSIX scanner."""
    if not isinstance(name, str) or ":" in name or "\x00" in name:
        raise ValueError("Invalid declaration path")
    relative = PurePosixPath(name.replace("\\", "/"))
    if (
        relative.is_absolute()
        or not relative.parts
        or ".." in relative.parts
        or (single and len(relative.parts) != 1)
    ):
        raise ValueError("Invalid declaration path")
    p = root
    for part in relative.parts:
        if part.endswith((" ", ".")):
            raise ValueError("Invalid path component")
        p = scan_path(p / part)
        info = p.lstat()
        reparse = os.name == "nt" and (
            info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
        )
        if stat.S_ISLNK(info.st_mode) or reparse:
            raise ValueError("Link in declaration path")
    return p


def _json(path):
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > 8 * 1024 * 1024:
        raise ValueError("Invalid declaration file")
    return json.loads(path.read_text(encoding="utf-8-sig"))


_BAD = (OSError, ValueError, TypeError, AttributeError, KeyError, RecursionError)


def _folders(base, error):
    """Stop at a link before enumerating any descendants."""
    try:
        for item in base.iterdir():
            try:
                path = _relative(base, item.name, single=True)
                if path.is_dir():
                    yield path
            except _BAD:
                error()
    except (FileNotFoundError, NotADirectoryError):
        return
    except OSError:
        error()


def _claude(base, error):
    # No account IDs in labels or summaries. A missing switch remains unknown.
    accounts = (
        account
        for parent in _folders(base, error)
        for account in _folders(parent, error)
    )
    for account in accounts:
        try:
            path = _relative(account, "manifest.json")
            records = _json(path)["skills"]
            if not isinstance(records, list):
                raise ValueError
            if not records:
                continue
            folder = _relative(account, "skills")
        except _BAD:
            error()
            continue
        for item in records:
            try:
                entry = _relative(folder, item["name"], single=True)
                file = _relative(entry, "SKILL.md")
                enabled = item.get("enabled")
                yield (
                    file,
                    "Claude Desktop",
                    {
                        "configuration_source": "Claude Desktop 清单",
                        "configured_enabled": enabled
                        if isinstance(enabled, bool)
                        else None,
                    },
                )
            except _BAD:
                error()


def _extension_flags(folder, *, workspace=False):
    """Only explicit switches can establish a profile or workspace setting."""
    try:
        import sqlite3
    except ImportError:
        return {}

    try:
        db = _relative(folder, "state.vscdb")
        if not db.is_file():
            return {}
        for suffix in ("-wal", "-journal"):
            extra = db.with_name(db.name + suffix)
            if extra.exists() and extra.stat().st_size:
                return {}
        connection = sqlite3.connect(sqlite_snapshot_uri(db), uri=True)
        try:
            connection.execute("pragma query_only=on")
            connection.execute("pragma trusted_schema=off")
            result = {}
            labels = ("enabled", "disabled") if workspace else ("disabled",)
            for label in labels:
                row = connection.execute(
                    "SELECT value FROM ItemTable WHERE key=?",
                    ("extensionsIdentifiers/" + label,),
                ).fetchone()
                if row is None:
                    continue
                for setting in json.loads(row[0]):
                    result[setting["id"].casefold()] = label == "enabled"
            return result
        finally:
            connection.close()
    except (*_BAD, sqlite3.Error):
        return {}


def _workspace_flags(user, workspace):
    if workspace is None:
        return {}
    # A profile switch may have a narrower override in this exact workspace.
    for store in _folders(user / "workspaceStorage", lambda: None):
        try:
            file = _relative(store, "workspace.json")
            uri = urlsplit(_json(file)["folder"])
            if uri.scheme != "file" or uri.netloc:
                continue
            path = unquote(uri.path)
            if re.match(r"^/[A-Za-z]:/", path):
                path = path[1:]
            if norm(path.rstrip("/")) == norm(workspace):
                return _extension_flags(store, workspace=True)
        except _BAD:
            continue
    return {}


def _extension_folder(base, entry, name):
    """Resolve local registry entries without probing arbitrary URI paths."""
    location = entry.get("location", {})
    if (
        location.get("scheme", "file").casefold() != "file"
        or location.get("authority", "").casefold() not in ("", "localhost")
    ):
        return None
    # A portable installation can retain an absolute URI from its previous
    # machine. VS Code resolves relativeLocation against the current root.
    relative = entry.get("relativeLocation")
    if relative:
        return _relative(base, relative, single=True)
    if "path" in location:
        raw = location["path"]
        if not isinstance(raw, str):
            raise ValueError("Invalid extension location")
        for spelling in (raw, unquote(raw)):
            path = spelling.replace("\\", "/").rstrip("/")
            if re.match(r"^/[A-Za-z]:/", path):
                path = path[1:]
            parent, _, folder = path.rpartition("/")
            if folder and norm(parent) == norm(base):
                return _relative(base, folder, single=True)
        return None
    return _relative(base, name + "-" + entry["version"], single=True)


def _matches_package(package, name, version):
    """A stale registry record cannot supply another package's switches."""
    publisher, _, extension = name.partition(".")
    return (
        package.get("publisher", publisher).casefold() == publisher.casefold()
        and package.get("name", extension).casefold() == extension.casefold()
        and (version is None or package.get("version", version) == version)
    )


def _vscode(base, user, workspace, error):
    try:
        extensions = _json(_relative(base, "extensions.json"))
        if not isinstance(extensions, list):
            raise ValueError
    except FileNotFoundError:
        return
    except _BAD:
        error()
        return

    profile = _extension_flags(user / "globalStorage") if user else {}
    local = _workspace_flags(user, workspace) if user else {}
    for entry in extensions:
        try:
            name = entry["identifier"]["id"]
            if not isinstance(name, str) or not re.fullmatch(r"[\w.-]+", name):
                raise ValueError
            folder = _extension_folder(base, entry, name)
            if folder is None:
                continue
            package = _json(_relative(folder, "package.json"))
            skills = package.get("contributes", {}).get("chatSkills", [])
            if not isinstance(skills, list):
                raise ValueError
            if skills and not _matches_package(package, name, entry.get("version")):
                raise ValueError("Mismatched extension package")
        except (FileNotFoundError, NotADirectoryError):
            # The index can outlive an uninstalled version. No declaration
            # remains to load, even if an old skills directory is still present.
            continue
        except _BAD:
            error()
            continue
        key = name.casefold()
        scope = "VS Code 工作区配置" if key in local else "VS Code 默认配置"
        for item in skills:
            try:
                file = _relative(folder, item["path"])
                if file.is_dir():
                    file = _relative(file, "SKILL.md")
                if file.name != "SKILL.md":
                    if file.name.casefold() != "skill.md":
                        raise ValueError
                    canonical = _relative(file.parent, "SKILL.md")
                    if not file.samefile(canonical):
                        raise ValueError
                    file = canonical
                yield (
                    file,
                    name,
                    {
                        "configuration_source": scope,
                        "configured_enabled": local.get(key, profile.get(key)),
                        "conditional": bool(item.get("when")),
                    },
                )
            except _BAD:
                error()


def _declarations(home, audit=None):
    def error():
        if audit is not None:
            audit.errors += 1

    try:
        for client, base, user in _roots(home):
            try:
                if client == "Claude Desktop":
                    entries = _claude(base, error)
                else:
                    entries = _vscode(
                        base,
                        user if audit is not None else None,
                        getattr(audit, "workspace", None),
                        error,
                    )
                for file, plugin, info in entries:
                    if file.is_file():
                        yield client, file, plugin, info
                    else:
                        error()
            except _BAD:
                error()
    except _BAD:
        error()


def desktop_agents(home=None):
    return sorted({client for client, *_ in _declarations(home)})


def discover_desktop(audit):
    home = None if audit.scan_system_roots else audit.home
    for client, file, plugin, info in _declarations(home, audit):
        audit.add(file, "插件", client, plugin)
        key = audit.path_key(norm(file))
        if key is None or audit.sources[key] != {client}:
            continue
        row = audit.files[key]
        if (
            client == "VS Code"
            and row.get("declared_name")
            and row["declared_name"] != row["name"]
            and "vscode_name_mismatch" not in row["issue_codes"]
        ):
            row["issues"].append("VS Code 要求 name 与 Skill 目录名一致")
            row["issue_codes"].append("vscode_name_mismatch")
        if "conditional" in row:
            info["conditional"] &= row["conditional"]
        row.update({k: v for k, v in info.items() if v is not None})
