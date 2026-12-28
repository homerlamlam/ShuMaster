"""Persistent incremental scan cache keyed by normalized path, size and mtime_ns."""

import json
import os
import time
import zlib
from pathlib import Path

if __package__:
    from . import platform_utils
    from .local_io import read_json, write_json
else:
    import platform_utils
    from local_io import read_json, write_json

CACHE_VERSION = 7  # Replaced Antigravity calls must not reuse earlier receipts.


def local_calendar():
    """Cached event days use the local zone, including its daylight rules."""
    return [os.getenv("TZ"), *time.tzname, time.timezone, time.altzone, time.daylight]


def _identity(info):
    # A file replaced by sync/rotation may preserve both size and mtime.
    return [getattr(info, key, None) for key in ("st_dev", "st_ino", "st_ctime_ns")]


def _checksum(data):
    """Detect damaged JSON entries before trusting their internal fields."""
    return zlib.crc32(json.dumps(data, sort_keys=True).encode("ascii"))


def _active_wal(path):
    return str(path).lower().endswith(".db") and any(
        Path(str(path) + suffix).is_file() for suffix in ("-wal", "-journal")
    )


def cache_path() -> Path:
    return platform_utils.user_cache_dir() / f"scan-cache-v{CACHE_VERSION}.json"


def _key(path) -> str:
    return os.path.normcase(str(path)).replace("\\", "/")


class ScanCache:
    """Best-effort JSON cache. Never breaks scanning on read-only or corrupt state."""

    def __init__(self, enabled: bool = True, path: Path | None = None):
        self.enabled = bool(enabled)
        self.calendar = local_calendar()
        self.path = Path(path) if path is not None else cache_path()
        self.entries: dict[str, dict] = {}
        self.dirty = False
        if self.enabled and self.path.is_file():
            try:
                raw = read_json(self.path)
                if (
                    isinstance(raw, dict)
                    and raw.get("version") == CACHE_VERSION
                    and raw.get("calendar") == self.calendar
                    and isinstance(raw.get("files"), dict)
                ):
                    self.entries = raw["files"]
            except (OSError, ValueError, TypeError):
                self.entries = {}

    def get(self, path, st=None):
        if not self.enabled or _active_wal(path):
            return None
        try:
            info = st if st is not None else Path(path).stat()
        except OSError:
            return None
        rec = self.entries.get(_key(path))
        if (
            isinstance(rec, dict)
            and rec.get("size") == info.st_size
            and rec.get("mtime_ns") == info.st_mtime_ns
            and rec.get("identity") == _identity(info)
            and isinstance(rec.get("data"), dict)
            and rec.get("checksum") == _checksum(rec["data"])
        ):
            return rec["data"]
        return None

    def put(self, path, st, data: dict):
        if not self.enabled or not isinstance(data, dict) or _active_wal(path):
            return
        self.entries[_key(path)] = {
            "size": st.st_size,
            "mtime_ns": st.st_mtime_ns,
            "identity": _identity(st),
            "checksum": _checksum(data),
            "data": data,
        }
        self.dirty = True

    def prune(self, seen_keys: set[str]):
        if not self.enabled:
            return
        stale = [k for k in self.entries if k not in seen_keys]
        if stale:
            for k in stale:
                self.entries.pop(k, None)
            self.dirty = True

    def save(self):
        if not self.enabled or not self.dirty:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            write_json(
                self.path,
                {
                    "version": CACHE_VERSION,
                    "calendar": self.calendar,
                    "files": self.entries,
                },
            )
            self.dirty = False
        except OSError:
            pass


def file_key(path) -> str:
    return _key(path)
