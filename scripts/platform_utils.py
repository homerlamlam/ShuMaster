"""Cross-platform path, font, subprocess, and shared virtual environment helpers."""

import hashlib
import os
import subprocess
import shutil
import sys
from pathlib import Path
from urllib.parse import quote


def is_windows() -> bool:
    return os.name == "nt"


def scan_path(path) -> Path:
    """Allow long local/UNC scan inputs without changing Windows system settings."""
    path = Path(path)
    if not is_windows():
        return path
    raw = str(path)
    if raw.startswith(("\\\\?\\", "\\\\.\\")):
        return path
    if not path.is_absolute():
        raw = os.path.abspath(raw)
    # Leave space for a child file or a directory search wildcard.
    if len(raw.encode("utf-16-le", "surrogatepass")) < 480:
        return path
    raw = os.path.normpath(raw)
    if raw.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + raw[2:])
    return Path("\\\\?\\" + raw)


def sqlite_snapshot_uri(path):
    """Keep the authority empty for Windows device paths, including long UNC paths."""
    absolute = scan_path(path).absolute()
    raw = absolute.as_posix()
    uri = "file://" + quote(raw, safe="/:") if raw.startswith("//") else absolute.as_uri()
    return uri + "?mode=ro&immutable=1"


def workspace_roots(ws):
    """Scan only the supplied root unless a repository bounds the ancestor walk."""
    yield ws
    parents = []
    for base in (ws, *ws.parents):
        if base != ws:
            parents.append(base)
        for marker in (".git", ".jj"):
            try:
                (base / marker).stat()
            except (FileNotFoundError, NotADirectoryError):
                continue
            yield from parents
            return


def user_cache_dir() -> Path:
    if is_windows():
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "ShuMaster"
    if sys.platform == "darwin":
        return Path.home() / "Library/Caches/ShuMaster"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "ShuMaster"


def client_path(name, home=None):
    """Resolve CLI presence across PATH and common installer directories without launching."""
    path = shutil.which(name)
    if path:
        return path
    if home is not None:
        root = Path(home)
    else:
        try:
            root = Path.home()
        except RuntimeError:
            return None
    candidates = []
    if is_windows():
        local = (
            Path(os.environ.get("LOCALAPPDATA", root / "AppData/Local"))
            if home is None
            else root / "AppData/Local"
        )
        appdata = (
            Path(os.environ.get("APPDATA", root / "AppData/Roaming"))
            if home is None
            else root / "AppData/Roaming"
        )
        if name == "agy":
            candidates.append(local / "agy/bin/agy.exe")
        if name == "codex":
            candidates.extend([
                local / "Programs/codex/codex.exe",
                local / "Microsoft/WinGet/Links/codex.exe",
            ])
        candidates.extend([
            appdata / "npm" / f"{name}.cmd",
            appdata / "npm" / f"{name}.exe",
            root / ".local/bin" / f"{name}.exe",
            root / ".cargo/bin" / f"{name}.exe",
        ])
    else:
        candidates.append(root / ".local/bin" / name)
        if home is None:
            candidates.extend([
                Path("/opt/homebrew/bin") / name,
                Path("/usr/local/bin") / name,
            ])
        candidates.extend([
            root / ".npm-global/bin" / name,
            root / ".bun/bin" / name,
            root / ".cargo/bin" / name,
        ])
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    if name == "codex":
        exe_name = "codex.exe" if is_windows() else "codex"
        ext_matches = []
        for ext_dir in (
            ".vscode/extensions",
            ".vscode-insiders/extensions",
            ".cursor/extensions",
            ".windsurf/extensions",
        ):
            base = root / ext_dir
            if base.is_dir():
                ext_matches.extend(
                    p for p in base.glob(f"openai.chatgpt-*/bin/*/{exe_name}") if p.is_file()
                )
        if ext_matches:
            newest = max(ext_matches, key=lambda p: (p.stat().st_mtime, str(p)))
            return str(newest)
    return None


def _cursor_detected(home):
    root = Path(home) if home is not None else Path.home()
    try:
        if home is None and (client_path("cursor") or client_path("cursor-agent")):
            return True
        for directory in ("skills", "skills-cursor"):
            folder = root / ".cursor" / directory
            if any(p.is_file() for p in folder.glob("*/SKILL.md")):
                return True
    except OSError:
        pass
    return False


def environment_traces(home=None) -> list[str]:
    """Residual directories alone do not establish a working client."""
    root = Path(home) if home is not None else Path.home()
    try:
        if (root / ".cursor").is_dir() and not _cursor_detected(home):
            return ["Cursor"]
    except OSError:
        pass
    return []


def detect_ecosystem(home=None) -> list[str]:
    """Detect skill environments. This does not prove a session loaded them."""
    if __package__:
        from .health_desktop import desktop_agents
    else:
        from health_desktop import desktop_agents

    root = Path(home) if home is not None else Path.home()
    xdg = Path(os.environ.get("XDG_CONFIG_HOME") or root / ".config") if home is None else root / ".config"
    cod = Path(os.environ.get("CODEX_HOME") or root / ".codex") if home is None else root / ".codex"
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or root / ".claude") if home is None else root / ".claude"
    # Gemini CLI replaces homedir(), not its .gemini child. Antigravity is independent.
    gem_home = Path(os.environ.get("GEMINI_CLI_HOME") or root) if home is None else root
    gem = gem_home / ".gemini"
    agy = root / ".gemini"
    checks = [
        ("Codex", (cod,)),
        ("Claude Code", (claude,)),
        ("Gemini CLI", (gem / "skills", gem / "tmp", gem_home / ".cache/.gemini/tmp")),
        ("Antigravity", (agy / "antigravity", agy / "antigravity-cli", agy / "config/skills", agy / "config/plugins")),
        ("Windsurf", (root / ".codeium/windsurf", root / ".windsurf")),
        ("OpenCode", (xdg / "opencode",)),
        ("Qwen Code", (root / ".qwen",)),
        ("Kimi CLI", (root / ".kimi",)),
        ("Cline", (root / ".cline",)),
        ("Roo Code", (root / ".roo",)),
        ("GitHub Copilot", (root / ".copilot",)),
        ("Trae", (root / ".trae",)),
        ("Kiro", (root / ".kiro",)),
        ("Amp", (xdg / "amp",)),
        ("Goose", (xdg / "goose",)),
    ]
    def available(path):
        try:
            return scan_path(path).is_dir()
        except OSError:
            return False

    found = [label for label, paths in checks if any(available(p) for p in paths)]
    if _cursor_detected(home):
        found.append("Cursor")
    found.extend(desktop_agents(home))
    if home is None:
        cli_map = {"codex": "Codex", "claude": "Claude Code", "gemini": "Gemini CLI", "agy": "Antigravity"}
        for cli, label in cli_map.items():
            try:
                if label not in found and client_path(cli):
                    found.append(label)
            except OSError:
                continue
    return found


def venv_bin_dir(venv_root: Path) -> Path:
    return venv_root / ("Scripts" if is_windows() else "bin")


def venv_python(venv_root: Path) -> Path:
    return venv_bin_dir(venv_root) / ("python.exe" if is_windows() else "python")


def no_window_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def is_network_or_unc_path(value: str) -> bool:
    return value.startswith(("//", "\\\\"))


def requirements_digest(req_file: Path, py_ver: str = "3.12.14") -> str:
    h = hashlib.sha256()
    h.update(req_file.read_bytes())
    h.update(b"\0")
    h.update(py_ver.encode("utf-8"))
    h.update(b"\0")
    h.update(sys.platform.encode("utf-8"))
    return h.hexdigest()


def shared_venv_dir(base: Path, name: str, req_file: Path, py_ver: str = "3.12.14") -> Path:
    digest = requirements_digest(req_file, py_ver)
    return base / ".envs" / f"{name}-{digest[:12]}"


def resolve_venv(root: Path, base: Path, name: str) -> Path:
    local = root / name
    if local.exists():
        return local
    req_file = base / f"{name}.txt"
    if req_file.is_file():
        return shared_venv_dir(base, name, req_file)
    return local


def find_cjk_font(bold: bool = True) -> Path | None:
    if is_windows():
        fonts = Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts"
        candidates = (
            [fonts / "msyhbd.ttc", fonts / "msyh.ttc", fonts / "simhei.ttf", fonts / "segoeui.ttf"]
            if bold
            else [fonts / "msyh.ttc", fonts / "msyhbd.ttc", fonts / "simhei.ttf", fonts / "segoeui.ttf"]
        )
    elif sys.platform == "darwin":
        candidates = [
            Path("/System/Library/Fonts/PingFang.ttc"),
            Path("/System/Library/Fonts/Hiragino Sans GB.ttc"),
            Path("/System/Library/Fonts/STHeiti Medium.ttc"),
            Path("/Library/Fonts/Arial Unicode.ttf"),
        ]
    else:
        candidates = [
            Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
            Path("/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc"),
            Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
            Path("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"),
            Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        ]
    for path in candidates:
        if path.is_file():
            return path
    return None
