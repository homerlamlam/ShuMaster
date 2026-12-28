"""Stream only the supported Codex archive format. No shell or on-disk extraction."""

import io
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

if __package__:
    from .health_sessions import log_files
    from .scan_cache import file_key
else:
    from health_sessions import log_files
    from scan_cache import file_key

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
            group.append(path)
        # Long Windows paths can gain a device prefix during enumeration.
        paths.extend(sorted(group, key=lambda p: (compressed(p), str(p))))
    return paths


def iter_records(root, home, stats, cache, seen_keys, parser, *, runtime):
    """Read once per file, preserving precedence across runtimes and cache hits."""
    all_paths = sources(root, stats)
    helper = None
    if stats.get("compressed_found") and zstd is None:
        helper = runtime.find_python()
        if helper:
            stats["compressed_python"] = helper[1]
        else:
            stats["compressed_unavailable"] = stats["compressed_found"]
            stats["unsupported"] += stats["compressed_found"]
            all_paths = [p for p in all_paths if not compressed(p)]

    records = {}
    to_parse = []
    archives = []
    for path in all_paths:
        try:
            st = path.stat()
        except OSError:
            stats["errors"] += 1
            continue
        seen_keys.add(file_key(path))
        cached = cache.get(path, st)
        if cached is not None:
            records[path] = cached
        elif helper and compressed(path):
            archives.append((path, st))
        else:
            to_parse.append((path, st))

    if len(to_parse) > 32:
        with ThreadPoolExecutor(max_workers=4) as pool:
            parsed = list(
                pool.map(lambda item: parser(item[0], home), to_parse)
            )
    else:
        parsed = [parser(p, home) for p, _ in to_parse]

    # Bound the pipe payload and retain good batches on helper failure.
    missing = set()
    for start in range(0, len(archives), 512):
        group = archives[start:start + 512]
        batch = runtime.parse(helper[0], [p for p, _ in group], home)
        if batch is None:
            missing.update(p for p, _ in group)
            continue
        for entry, record in zip(group, batch, strict=True):
            if record is None:
                missing.add(entry[0])
            else:
                to_parse.append(entry)
                parsed.append(record)
    if missing:
        stats["compressed_unavailable"] = len(missing)
        stats["unsupported"] += len(missing)

    for (path, st), rec in zip(to_parse, parsed, strict=True):
        records[path] = rec
        if rec.get("ok") and not rec.get("unsupported"):
            cache.put(path, st, rec)

    for path in all_paths:
        if path in records:
            yield path, records[path]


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
