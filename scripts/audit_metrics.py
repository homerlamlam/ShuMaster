"""Pure attribution and coverage rules. File discovery alone never proves activation."""

import datetime as dt
import hashlib
import posixpath
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

if __package__:
    from .health_common import logical, norm
else:
    from health_common import logical, norm


def supported_sources(sources):
    clients = set(sources)
    if "共享" in clients:
        clients.update(("Codex", "Gemini CLI", "Antigravity"))
    return clients


def origin(row, clients):
    """Distinguish identically named plugins from separate markets and versions."""
    path = norm(row["path"])
    if "/plugins/cache/" in path:
        parts = path.split("/plugins/cache/", 1)[1].split("/")
        return " · ".join([*clients, *parts[:3]])
    # Use a stable discriminator without exposing the installation path in labels.
    base = (
        path.rsplit("/skills/", 1)[0] if "/skills/" in path else path.rsplit("/", 2)[0]
    )
    suffix = hashlib.sha256(base.encode("utf8", "surrogatepass")).hexdigest()[:12]
    return " · ".join([*clients, suffix])


def label_plugins(rows):
    labels = defaultdict(set)
    for r in rows:
        if r.get("plugin"):
            labels[r["plugin"]].add(origin(r, r["clients"]))
    for r in rows:
        name = r.get("plugin")
        if name and len(labels[name]) > 1:
            r["plugin_id"] = name
            r["plugin"] = name + " · " + origin(r, r["clients"])


def project_root(row, workspace):
    directory = Path(row["path"]).parent
    return next(
        (
            p.parent
            for p in directory.parents
            if p.name in (".agents", ".gemini", ".claude", ".codex")
        ),
        workspace,
    )


def in_project(cwd, root):
    if not cwd or not root:
        return False
    path = PurePosixPath(posixpath.normpath(norm(cwd)))
    return path.is_relative_to(norm(root))


def applicable_clients(audit, row, sources):
    """Shared discovery roots depend on the client's effective home."""
    clients = supported_sources(sources) - {"共享"}
    if (
        "共享" in sources
        and "Gemini CLI" not in sources
        and audit.gem_home != audit.home
        and row["group"] != "项目"
        and not Path(row["path"]).is_relative_to(audit.gem_home / ".agents/skills")
    ):
        clients.discard("Gemini CLI")
    return clients


def has_history(audit, row, clients, observed):
    covered = {
        c
        for c in clients
        if c in observed and observed[c]["state"] in ("observed", "observed_90d")
    }
    if row["group"] != "项目":
        return bool(covered)
    root = project_root(row, audit.workspace)
    return any(
        in_project(cwd, root) for client in covered for cwd in audit.client_cwds[client]
    )


def resolve_name(audit, client, target, cwd):
    candidates = {}
    label = target.casefold()
    for key in audit.byname.get(label, ()):
        for source, group, path in audit.name_origins[key, label]:
            entry = {"path": path, "group": group}
            if client not in applicable_clients(audit, entry, {source}):
                continue
            project = group == "项目"
            if project:
                if not cwd:
                    return None
                if not in_project(cwd, project_root(entry, audit.workspace)):
                    continue
            # Gemini gives workspace priority, then the shared alias in each tier.
            rank = (project, group != "插件", ".agents" in path.parts)
            if client != "Gemini CLI":
                rank = (False, False, False)
            candidates[key] = max(rank, candidates.get(key, ()))
    if not candidates:
        return None
    top = max(candidates.values())
    matches = [key for key, rank in candidates.items() if rank == top]
    return matches[0] if len(matches) == 1 else None


def _verified_wrappers(audit):
    """Resolve receipts only after discovery, including on warm cache hits.

    A JS invocation can contain several shell calls. If two requested copies
    share the same prefix, a successful output cannot identify which one ran.
    """
    matches = defaultdict(dict)
    for index, event in enumerate(audit.events):
        if len(event) != 8 or event[0] != "Codex" or event[4] != "读取线索":
            continue
        _, sid, _, target, _, _, proofs, cid = event
        if not isinstance(proofs, list) or type(cid) not in (str, int):
            continue
        key = audit.path_key(target)
        if key is None:
            continue
        digest = audit.files[key].get("_receipt_prefix")
        if digest and digest in proofs:
            matches[sid, cid, digest].setdefault(key, index)
    return {next(iter(keys.values())) for keys in matches.values() if len(keys) == 1}


def attribute(audit, today):
    hits, leads, unresolved = defaultdict(list), Counter(), Counter()
    verified = _verified_wrappers(audit)
    for index, event in enumerate(audit.events):
        client, _, date, target, kind, *extra = event
        is_path = "/" in target or "\\" in target
        key = audit.path_key(target) if is_path else None
        if index in verified:
            kind = "读取成功"
            event = (*event[:4], kind, extra[0])
        if key is None:
            if is_path:
                old = audit.versions.get(logical(target), ())
                if len(old) == 1:
                    key = next(iter(old))
                kind = "旧版线索"
            else:
                key = resolve_name(audit, client, target, extra[0] if extra else "")
        if key is None:
            unresolved[client] += 1
        elif kind.endswith("线索") or (date and date > today):
            leads[key] += 1
        else:
            hits[key].append(event)
    return hits, leads, unresolved


def coverage(audit, today, unresolved, days):
    """Conservative candidate gate, not a claim of complete log retention."""
    cutoff = dt.date.fromisoformat(today) - dt.timedelta(days=days)
    result = {}
    for client, stats in audit.stats.items():
        dates = sorted({d for d in audit.client_dates[client] if d and d <= today})
        complete = not (
            stats["errors"]
            or stats.get("unsupported")
            or unresolved[client]
            or audit.errors
        )
        if not complete:
            state = "partial"
        elif not stats["scanned"]:
            state = "missing"
        elif (
            dates
            and dates[0] <= cutoff.isoformat()
            and dates[-1] == today
            and all(
                (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days <= 7
                for a, b in zip(dates, dates[1:], strict=False)
                if b >= cutoff.isoformat()
            )
        ):
            state = "observed_90d"
        else:
            state = "observed"
        result[client] = dict(
            state=state,
            first=dates[0] if dates else None,
            latest=dates[-1] if dates else None,
            days=len(dates),
            unresolved=unresolved[client],
        )
    return result


def apply_profile_rules(row, clients):
    """Apply local format exceptions without changing the shared standard."""
    fallback = row.pop("fallback_description", "")
    if clients == ["Claude Code"]:
        allowed = {"missing_name", "missing_description", "missing_frontmatter"}
        if not row["description"]:
            row.update(description=fallback, desc_chars=len(fallback))
            row.pop("description_tokens", None)
    elif clients == ["Codex"]:
        allowed = {"missing_name"}
    else:
        return
    optional = {
        "missing_name": "缺少 name 字段",
        "missing_description": "缺少 description 字段",
        "missing_frontmatter": "缺少 YAML frontmatter",
    }
    row["issues"] = [
        s for s in row["issues"] if s not in {optional[k] for k in allowed}
    ]
    row["issue_codes"] = [s for s in row["issue_codes"] if s not in allowed]
