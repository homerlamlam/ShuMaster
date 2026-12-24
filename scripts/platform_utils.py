"""Cross-platform path, font, subprocess, and shared virtual environment helpers."""

import hashlib
import os
import subprocess
import shutil
import sys
from pathlib import Path


def is_windows() -> bool:
    return os.name == "nt"


def client_path(name):
    """Resolve CLI presence without loading or launching a model client."""
    path = shutil.which(name)
    if name != "agy" or path:
        return path
    if is_windows():
        local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
        candidate = local / "agy/bin/agy.exe"
    else:
        candidate = Path.home() / ".local/bin/agy"
    return str(candidate) if candidate.is_file() else None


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
