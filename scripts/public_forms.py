"""Public domain and quick-scenario selectors for the offline report and paired runner."""

import json
from pathlib import Path

PUBLIC_DOMAINS = ("sci", "med", "sec", "ind", "fin", "off", "dev", "mat")
QUICK_FORMS = ("screen", "sheets", "office", "code", "video-screen")
FORMS = Path(__file__).resolve().parents[1] / "forms"


def _entry(key, label, count, group):
    if __package__:
        from . import papers
    else:
        import papers
    est = papers.estimate(key)
    return dict(
        id=key,
        label=label,
        count=count,
        group=group,
        est_minutes=est["minutes"],
        est_tokens_median=est["tokens_median"],
        est_is_scaled=est["estimated"],
        needs_media=papers.needs_media(key),
        needs_network=papers.needs_network(key),
    )


def selector():
    if __package__:
        from . import papers
    else:
        import papers
    quick_titles = {
        "screen": papers.title("screen"),
        "sheets": "Excel 表格",
        "office": "文档与演示",
        "code": "编程与算法",
        "video-screen": "视频剪辑 · 极速",
    }
    for key in QUICK_FORMS:
        form = json.loads((FORMS / (key + ".json")).read_bytes())
        yield _entry(key, quick_titles.get(key) or form.get("title", key), len(form["chosen"]), "quick")
    for key in (*PUBLIC_DOMAINS, "domains-all"):
        form = json.loads((FORMS / (key + ".json")).read_bytes())
        yield _entry(key, form["title"], len(form["chosen"]), "domain")
