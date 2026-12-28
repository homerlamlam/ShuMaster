"""Public domain and quick-scenario selectors for the offline report and paired
runner."""

if __package__:
    from . import papers
else:
    import papers

PUBLIC_DOMAINS = papers.PUBLIC_DOMAINS
QUICK_FORMS = ("screen", "sheets", "office", "code", "video-screen")
QUICK_TITLES = {
    "sheets": "Excel 表格",
    "office": "文档与演示",
    "code": "编程与算法",
    "video-screen": "视频剪辑 · 极速",
}


def _entry(key, group):
    info = papers.details(key)
    est = info["estimate"]
    return dict(
        id=key,
        label=QUICK_TITLES.get(key, info["title"]),
        count=info["count"],
        group=group,
        est_minutes=est["minutes"],
        est_tokens_median=est["tokens_median"],
        est_is_scaled=est["estimated"],
        needs_media=info["needs_media"],
        needs_network=bool(info["network_count"]),
    )


def selector():
    for key in QUICK_FORMS:
        yield _entry(key, "quick")
    for key in papers.PUBLIC_FORMS:
        yield _entry(key, "domain")
