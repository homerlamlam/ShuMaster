"""Count confirmed usage under its reader, independently of installation source."""

from collections import Counter, defaultdict

if __package__:
    from .health_common import norm
else:
    from health_common import norm


def agy_origins(audit):
    """Track actual discovery roots before resolving links or merging mirrors."""
    roots = {
        "cli": norm(audit.agy) + "/",
        "desktop": norm(audit.agy.parent / "antigravity") + "/",
    }
    origins = defaultdict(set)
    for (key, _), entries in audit.name_origins.items():
        for client, kind, origin in entries:
            if client != "Antigravity":
                continue
            path = norm(origin)
            for surface, root in roots.items():
                if kind != "项目" and path.startswith(root):
                    origins[key].add(surface)
                    break
            else:
                # Common user settings and project manifests apply to both.
                origins[key].add(None)
    for key, sources in origins.items():
        if audit.files[key].get("builtin_mirror"):
            sources.update(roots)
        if "共享" in audit.sources[key]:
            sources.add(None)
    return origins


def exclusive_surface(origins, key):
    sources = origins.get(key, ())
    return next(iter(sources)) if len(sources) == 1 else None


def _counts(events, recent, available, *, inventory=None):
    unknown = not events and not available
    used, current, sessions = set(), set(), set()
    reads = 0
    for key, sid, day in events:
        used.add(key)
        if day and day >= recent:
            current.add(key)
            sessions.add(sid)
            reads += 1
    counts = {}
    if inventory is not None:
        counts["recent_external"] = None if unknown else len(current - inventory)
    counts.update(
        used=None if unknown else len(used),
        reads=None if unknown else len(events),
        recent=None if unknown else len(current),
        recent_reads=None if unknown else reads,
        recent_sessions=None if unknown else len(sessions),
    )
    return counts


def _by_client(audit, hits, recent, today):
    inventory = defaultdict(set)
    usage = defaultdict(list)
    surfaces = defaultdict(list)
    unmapped = Counter()
    for client, _, day, target, kind, *_ in audit.events:
        if (
            kind == "读取成功"
            and recent <= day <= today
            and ("/" in target or "\\" in target)
            and audit.path_key(target) is None
        ):
            unmapped[client] += 1
    for key, row in audit.files.items():
        for client in row["applicable_clients"]:
            inventory[client].add(key)
        for client, sid, day, *_ in hits.get(key, ()):
            usage[client].append((key, sid, day))
            if client == "Antigravity":
                surface, _, _ = str(sid).partition(":")
                if surface in ("desktop", "cli"):
                    surfaces[surface].append((key, sid, day))
    return inventory, usage, surfaces, unmapped


def _surface_counts(audit, keys, origins, snapshots, surfaces, recent):
    details = {}
    scanned_surfaces = getattr(audit, "agy_surface_sessions", {})
    only = Counter(exclusive_surface(origins, key) for key in keys)
    roots = {s for key in keys for s in origins.get(key, ()) if s}
    for source in sorted(
        snapshots.keys() | surfaces.keys() | scanned_surfaces.keys() | roots
    ):
        snapshot = snapshots.get(source, {})
        details[source] = dict(
            entries=only[None] + only[source],
            listed=snapshot.get("matched_entries"),
            **_counts(surfaces[source], recent, scanned_surfaces.get(source)),
        )
    return details


def client_metrics(audit, hits, recent, today, visibility, origins):
    """Report observed counts without exposing private session identifiers."""
    inventory, usage, surfaces, unmapped = _by_client(audit, hits, recent, today)
    observations = {
        "Codex": visibility["codex"],
        "Antigravity": visibility["antigravity"],
    }
    result = {}
    scanned = {name for name, stats in audit.stats.items() if stats["scanned"]}
    for client in sorted(inventory.keys() | usage.keys() | scanned):
        keys = inventory[client]
        candidates = [audit.files[k] for k in keys]
        events = usage[client]
        counts = _counts(events, recent, client in scanned, inventory=keys)
        seen = None
        if observations.get(client, {}).get("has_snapshot"):
            field = "desktop" if client == "Codex" else "agy_visible"
            seen = sum(bool(row.get(field)) for row in audit.files.values())
        by_config = client in ("Codex", "VS Code", "Claude Desktop")
        record = dict(
            entries=len(keys),
            listed=seen,
            enabled=sum(
                by_config and row.get("configured_enabled") is True
                for row in candidates
            ),
            disabled=sum(
                by_config and row.get("configured_enabled") is False
                for row in candidates
            ),
            conditional=sum(bool(row.get("conditional")) for row in candidates),
            recent_unmapped_reads=unmapped[client],
            **counts,
        )
        if client == "Antigravity":
            record["surfaces"] = _surface_counts(
                audit, keys, origins, observations[client]["sources"], surfaces, recent
            )
        result[client] = record
    # Session IDs are scoped to clients. Cross-client duplicates count separately.
    sessions = sum(v["recent_sessions"] or 0 for v in result.values())
    return result, sessions
