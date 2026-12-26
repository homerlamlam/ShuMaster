"""Build the data shared by audit-safe.json and index-safe.html, without local notes."""

import re


ISSUES = {
    "long_description": "简介偏长",
    "broken_reference": "引用文件不存在",
    "missing_frontmatter": "缺少 YAML frontmatter",
    "missing_name": "缺少 name 字段",
    "missing_description": "缺少 description 字段",
    "other": "文件异常，请在原报告核对",
}
ROW_FIELDS = (
    "group", "clients", "desktop", "reads", "sessions", "recent", "signals", "last",
    "visibility", "visibility_by_client", "history_status", "agy_sources", "suggestion",
    "evidence", "copies", "namesakes", "est_tokens", "body_tokens", "lines",
    "configuration_source", "configured_enabled", "conditional", "recent_reads",
    "recent_reads_by_client",
)
LABELS = {
    "group": ("个人", "项目", "系统", "插件"),
    "visibility": ("可见", "去简介可见", "被截断", "未在最近清单", "未知"),
    "history_status": ("confirmed", "lead", "no_trace", "unknown"),
    "suggestion": ("需核实", "按插件管理", "随项目管理", "系统内置", "建议保留",
                   "继续观察", "可停用观察", "需先修可见性"),
    "configuration_source": ("Claude Desktop 清单", "VS Code 工作区配置", "VS Code 默认配置"),
}
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _plain(value):
    return isinstance(value, str) and not re.search(r"[/\\\r\n]", value)


def _pick(record, keys):
    """Do not carry legacy objects such as full session lists into numeric slots."""
    result = {}
    for key in keys:
        if key not in record:
            continue
        value = record[key]
        if key in ("clients", "agy_sources") and isinstance(value, list):
            result[key] = [v for v in value if _plain(v)]
        elif key in ("evidence", "recent_reads_by_client") and isinstance(value, dict):
            result[key] = {k: n for k, n in value.items() if _plain(k) and type(n) is int}
        elif key == "visibility_by_client" and isinstance(value, dict):
            result[key] = {k: v for k, v in value.items() if _plain(k) and v in LABELS["visibility"]}
        elif key in LABELS:
            if value in LABELS[key]:
                result[key] = value
        elif key in ("date", "last"):
            if isinstance(value, str) and DAY.fullmatch(value):
                result[key] = value
        elif value is None or isinstance(value, (int, float)):
            result[key] = value
    return result


def _statistics(record):
    """Keep counters, nulls, calendar days and coverage states. No warning or log text."""
    result = {}
    for key, value in record.items():
        if not _plain(key):
            continue
        if isinstance(value, dict):
            result[key] = _statistics(value)
        elif value is None or isinstance(value, (int, float)):
            result[key] = value
        elif isinstance(value, str) and (
            DAY.fullmatch(value)
            or (key == "state" and value in ("missing", "partial", "observed", "observed_90d"))
        ):
            result[key] = value
    return result


def _issues(row):
    codes = row.get("issue_codes")
    if codes is None:  # A legacy warning may include a private filename.
        codes = [next((k for k, title in ISSUES.items() if text.startswith(title)), "other")
                 for text in row.get("issues", [])]
    return list(dict.fromkeys(k if k in ISSUES else "other" for k in codes))


def share_view(audit, home):
    """Project an inventory onto the fields needed to understand the offline report."""
    labels = {}
    paths = {}
    home = str(home).replace("\\", "/").casefold().rstrip("/") + "/"

    def label(value):
        if _plain(value):
            return value
        if not isinstance(value, str):
            return "已隐藏名称"
        return labels.setdefault(value, f"已隐藏名称 {len(labels) + 1}")

    # Disambiguated plugin labels include market directories, versions or path hashes.
    # Keep the distinction without sharing those identifiers, even in the summaries.
    sources = {}
    for row in audit["rows"]:
        plugin = row.get("plugin")
        if row.get("plugin_id") and isinstance(plugin, str) and plugin not in sources:
            sources[plugin] = f'{label(row["plugin_id"])} · 来源 {len(sources) + 1}'

    def plugin_label(value):
        if isinstance(value, str) and value in sources:
            return sources[value]
        return label(value)

    def named(row, keys):
        entry = _pick(row, keys)
        if "name" in row:
            entry["name"] = label(row["name"])
        if "plugin" in row:
            entry["plugin"] = plugin_label(row["plugin"])
        return entry

    # Only document numbers are shared. Never reconstruct the path from its suffix.
    for i, row in enumerate(audit["rows"], 1):
        path = row.get("path", "")
        personal = path.replace("\\", "/").casefold().startswith(home) or path.startswith("<USER_HOME>")
        prefix = "<USER_HOME> · " if personal else ""
        paths[path] = f"{prefix}条目 {i}"

    rows = []
    for row in audit["rows"]:
        item = named(row, ROW_FIELDS)
        item["path"] = paths[row.get("path", "")]
        codes = _issues(row)
        item.update(issue_codes=codes, issues=[ISSUES[k] for k in codes])
        if "shadow_peers" in row:
            item["shadow_peers"] = [
                dict(_pick(p, ("clients", "group", "hash_same", "lines")),
                     path=paths.get(p.get("path"), "路径已隐藏"))
                for p in row["shadow_peers"]
            ]
        rows.append(item)

    view = _pick(audit, ("date", "schema"))
    view["rows"] = rows
    for key in ("summary", "agent_metrics", "visibility", "history", "clients", "budget"):
        if key in audit:
            view[key] = _statistics(audit[key])
    view["plugins"] = {plugin_label(k): _statistics(v) for k, v in audit.get("plugins", {}).items()}
    for key in ("top_skills", "top_plugins"):
        if key in audit.get("budget", {}):
            view["budget"][key] = [named(r, ("group", "count", "used", "est_tokens", "reads", "recent"))
                                   for r in audit["budget"][key]]
    view["overlap_groups"] = [
        dict(_statistics(group), members=[named(m, ("group", "reads", "recent", "history_status"))
                                          for m in group["members"]])
        for group in audit.get("overlap_groups", [])
    ]
    unused = (audit.get("cleanup_plan") or {}).get("unused_plugins", [])
    view["cleanup_plan"] = dict(read_only=True, unused_plugins=[
        named(r, ("count", "est_tokens")) for r in unused
    ])
    return view
