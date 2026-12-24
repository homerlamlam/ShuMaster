"""Same-directory atomic writes and process locks for local artifacts."""

import hashlib
import json
import os
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

if os.name == "nt":
    from threading import Lock

    # A bounded number of locks covers both readers and the final rename.
    # Do not keep a lock or a reference for every file ever encountered.
    _gates = [Lock() for _ in range(32)]


def _file_access(target, operation, *args):
    if os.name != "nt":
        return operation(*args)
    gate = _gates[hash(target) % len(_gates)]
    deadline = time.monotonic() + 2
    delay = 0.0
    while True:
        try:
            with gate:
                return operation(*args)
        except PermissionError as exc:
            # Other processes can briefly deny replacement or opening a file.
            if (
                getattr(exc, "winerror", None) not in (None, 5, 32, 33)
                or time.monotonic() >= deadline
            ):
                raise
            time.sleep(delay)
            delay = min(0.01, delay * 2 + 0.0001)


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_bytes(path):
    return _file_access(path, path.read_bytes)


def read_json(path):
    return json.loads(read_bytes(path))


@contextmanager
def atomic_path(target):
    """Publish only after the producer has closed the complete file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=target.parent, prefix="." + target.name + "-")
    os.close(fd)
    temporary = Path(name)
    try:
        yield temporary
        _file_access(target, os.replace, temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def write_text(target, text):
    with atomic_path(target) as temporary:
        temporary.write_text(text, encoding="utf8", newline="\n")


def write_json(target, value):
    with atomic_path(target) as temporary, temporary.open("w", encoding="utf8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)


def record_chunks(data):
    """Encode reports one row at a time with the native JSON encoder."""
    encode = json.JSONEncoder(ensure_ascii=False, separators=(",", ":")).encode
    yield "{"
    for key, value in data.items():
        if key != "rows":
            yield encode(key) + ":" + encode(value) + ","
    yield '"rows":['
    for i, row in enumerate(data["rows"]):
        yield (",\n" if i else "\n") + encode(row)
    yield "\n]}\n"


def write_records(target, data):
    with (
        atomic_path(target) as tmp,
        tmp.open("w", encoding="utf8", newline="\n") as stream,
    ):
        stream.writelines(record_chunks(data))


@contextmanager
def exclusive(path, timeout=0):
    """Lock ownership follows the open handle, even if a worker crashes.

    Keep the inode in place. Unlinking it would let waiters lock different files.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt

            def acquire():
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            def acquire():
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)

        deadline = time.monotonic() + timeout
        while True:
            try:
                acquire()
                break
            except (PermissionError, BlockingIOError) as exc:
                if time.monotonic() >= deadline:
                    raise RuntimeError(
                        f"Another process holds the lock: {path.name}"
                    ) from exc
                time.sleep(0.1)
        yield
