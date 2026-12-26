"""Use a verified local Python for compressed Codex files only."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent
# Isolate from the invoking project's PATH shims, PYTHONPATH and .pth hooks.
# Allow an already installed system backport without running site startup.
_BOOT = """
import sys, sysconfig
sys.path.insert(0, sys.argv[1])
sys.path.extend(sysconfig.get_path(k) for k in ('platlib', 'purelib'))
from rollout_io import zstd
if zstd is None or sys.version_info < (3, 11):
    sys.exit(1)
"""
_PROBE = _BOOT + """
import io
with zstd.open(io.BytesIO(zstd.compress(b'probe')), 'rb') as stream:
    if stream.read() != b'probe':
        sys.exit(1)
print('%d.%d.%d' % sys.version_info[:3])
"""
_WORKER = _BOOT + """
from rollout_runtime import _worker
_worker()
"""


def installations(home, platform, env):
    """Look in installer-owned directories, never in the workspace or logs."""
    def root(name, default):
        override = env.get(name)
        if override and Path(override).is_absolute():
            return Path(override)
        return default

    windows = platform == "win32"
    if windows:
        data = root("APPDATA", home / "AppData/Roaming")
        local = root("LOCALAPPDATA", home / "AppData/Local")
    else:
        data = root("XDG_DATA_HOME", home / ".local/share")
    uv = root("UV_PYTHON_INSTALL_DIR", data / "uv/python")
    binary = "python.exe" if windows else "bin/python3.[0-9][0-9]"
    patterns = [(uv, f"cpython-3.*/{binary}")]
    if windows:
        patterns.extend([
            (local / "Programs/Python", "Python3*/python.exe"),
            (local / "Python", "pythoncore-3.*/python.exe"),
            (root("ProgramFiles", Path("C:/Program Files")), "Python3*/python.exe"),
        ])
    else:
        patterns.extend([
            (Path("/usr/local"), binary),
            (Path("/usr"), binary),
            (home / ".local", binary),
            (root("PYENV_ROOT", home / ".pyenv") / "versions", f"3.*/{binary}"),
        ])
        if platform == "darwin":
            patterns.extend([
                (Path("/opt/homebrew"), binary),
                (Path("/Library/Frameworks/Python.framework/Versions"),
                 f"3.*/{binary}"),
            ])
    for directory, pattern in patterns:
        if not directory.is_absolute() or directory.as_posix().startswith("//"):
            continue
        try:
            yield from sorted(directory.glob(pattern), reverse=True)
        except (OSError, ValueError):
            continue


def candidates():
    try:
        home = Path.home()
    except RuntimeError:
        return
    seen = {Path(sys.executable).resolve()}
    for path in installations(home, sys.platform, os.environ):
        try:
            exe = path.resolve(strict=True)
            if (
                exe in seen or not exe.is_file()
                or exe.as_posix().startswith("//")
                or exe.is_relative_to(_SCRIPTS.parent)
                or not os.access(exe, os.X_OK)
            ):
                continue
        except (OSError, RuntimeError, ValueError):
            continue
        seen.add(exe)
        yield str(exe)


def _invoke(exe, code, data, timeout):
    cmd = [exe, "-I", "-S", "-B", "-X", "utf8", "-c", code, str(_SCRIPTS)]
    result = subprocess.run(
        cmd, input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=timeout, cwd=_SCRIPTS, check=True,
    )
    return result.stdout


def find_python():
    """Test the codec rather than assuming the version guarantees support."""
    for index, exe in enumerate(candidates()):
        if index >= 12:
            break
        try:
            version = _invoke(exe, _PROBE, b"", 3).decode("ascii").strip()
            if re.fullmatch(r"3\.\d+\.\d+", version):
                return exe, version
        except (subprocess.SubprocessError, OSError, ValueError):
            continue
    return None


def _worker():
    from concurrent.futures import ThreadPoolExecutor

    from health_codex import _parse_codex_file

    home, files = json.load(sys.stdin.buffer)
    with ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(
            lambda path: _parse_codex_file(Path(path), Path(home)), files
        ))
    json.dump(records, sys.stdout)


def parse(exe, paths, home):
    """Only metadata crosses the pipe. A failed helper must never imply zero use."""
    request = json.dumps([
        str(home.absolute()), [str(path.absolute()) for path in paths],
    ]).encode("ascii")
    try:
        results = json.loads(_invoke(exe, _WORKER, request, max(90, len(paths))))
        if not isinstance(results, list) or len(results) != len(paths):
            return None
        for rec in results:
            if not isinstance(rec, dict) or type(rec.get("ok")) is not bool:
                return None
            if rec["ok"] and not (rec.get("unsupported") or rec.get("excluded")):
                if not {"thread", "sid", "cwd", "day", "events"} <= rec.keys():
                    return None
        return results
    except (subprocess.SubprocessError, OSError, ValueError, RecursionError):
        return None
