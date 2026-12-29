"""Assemble the self-contained public question browser without audit data."""

import json
from collections import Counter
from html import escape

if __package__:
    from . import papers, question_bank
    from .local_io import write_text
else:
    import papers
    import question_bank
    from local_io import write_text


def domains():
    counts = Counter(q["domain"] for q in question_bank.ITEMS.values())
    return [
        dict(id=k, name=papers.title(k), count=counts[k]) for k in papers.PUBLIC_DOMAINS
    ]


def source_html(key):
    item = question_bank.ITEMS.get(key)
    if not item:
        return ""
    origin = item["source"]
    text = escape(origin["name"] + " · " + origin["ref"])
    url = origin["url"]
    if url.startswith("https://"):
        text = (
            f'<a href="{escape(url)}" rel="noreferrer noopener" '
            f'target="_blank">{text}</a>（本地适配）'
        )
    return "来源　" + text


def build(path):
    assets = papers.BASE / "assets"
    rows = []
    for key in question_bank.ITEMS:
        row = question_bank.question(key, detail=True)
        row.update(
            media=papers.tasks_need_media([key]), network=key in papers.NETWORK_TASKS
        )
        rows.append(row)
    payload = json.dumps(dict(domains=domains(), rows=rows), ensure_ascii=False)
    template = (assets / "questions.html").read_text("utf8")
    template = template.replace("__THEME__", (assets / "theme.css").read_text("utf8"))
    write_text(path, template.replace("__BANK__", payload.replace("<", "\\u003c")))
