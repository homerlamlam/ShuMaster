"""Stream only the supported Codex archive format. No shell or on-disk extraction."""

import io
from contextlib import contextmanager

if __package__:
    from .health_sessions import log_files
else:
    from health_sessions import log_files

try:
    from compression import zstd
except (ImportError, OSError):
    try:
        from backports import zstd
    except (ImportError, OSError):
        zstd = None


def compressed(path):
    return path.name.lower().endswith((".jsonl.zst", ".jsonl.zstd"))


def sources(root, stats):
    """Prefer a live copy, then an uncompressed copy of the same page."""
    paths = []
    archived = root / "archived_sessions"
    for directory in (root / "sessions", archived):
        group = []
        for path in log_files(
            directory, "**/*.jsonl*", stats, archive_filter=compressed
        ):
            if compressed(path):
                stats["compressed_found"] = stats.get("compressed_found", 0) + 1
                if zstd is None:
                    stats["compressed_unavailable"] = (
                        stats.get("compressed_unavailable", 0) + 1
                    )
                    stats["unsupported"] += 1
                    continue
            group.append(path)
        # Long Windows paths can gain a device prefix during enumeration.
        paths.extend(sorted(group, key=lambda p: (compressed(p), str(p))))
    return paths


class UnreadableRollout(Exception):
    """Unsupported, truncated or corrupt Zstandard stream."""


class _Lines:
    """Bound memory on a compressed stream with an unterminated record."""

    MAX_LINE = 64 * 1024 * 1024

    def __init__(self, stream):
        self.stream = stream

    def readline(self):
        line = self.stream.readline(self.MAX_LINE + 1)
        if len(line) > self.MAX_LINE:
            raise UnreadableRollout
        return line

    def __iter__(self):
        return iter(self.readline, b"")


@contextmanager
def open_rollout(path):
    if not compressed(path):
        with path.open("rb", buffering=128 * 1024) as stream:
            yield stream
        return
    if zstd is None:
        raise UnreadableRollout
    # ZstdFile streams concatenated frames. EOF errors can arrive after a valid
    # prefix, so the caller discards the entire provisional record on failure.
    try:
        with (
            zstd.open(path, "rb") as source,
            io.BufferedReader(source, 256 * 1024) as reader,
        ):
            yield _Lines(reader)
    except (EOFError, OSError, getattr(zstd, "ZstdError", OSError)) as exc:
        raise UnreadableRollout from exc
