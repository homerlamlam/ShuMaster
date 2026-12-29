"""Private, offline task comparisons. Never include these pages in the return ZIP."""
import hashlib
import json
import os
import re
import shutil
import tempfile
from html import escape
from pathlib import Path

if __package__:
    from .local_cards import read_card
    from .local_io import read_json
    from .question_page import source_html
    from .report_values import delta_label, direction
else:
    from local_cards import read_card
    from local_io import read_json
    from question_page import source_html
    from report_values import delta_label, direction

MEDIA = {".mp4": "video/mp4", ".webm": "video/webm", ".mp3": "audio/mpeg",
         ".wav": "audio/wav", ".png": "image/png", ".jpg": "image/jpeg",
         ".jpeg": "image/jpeg", ".webp": "image/webp"}
TEXT = {".srt", ".vtt", ".txt", ".md", ".py", ".json", ".csv", ".html",
        ".js", ".css", ".xml", ".sql", ".ts", ".tsx", ".jsx", ".yaml"}
DOCS = {".pdf", ".xlsx", ".xls", ".docx", ".pptx", ".zip", ".parquet",
        ".mov", ".mkv", ".avi", ".m4a", ".flac", ".svg", ".tsv", ".dxf", ".gif"}


def reply(path):
    final, chunks = "", []
    if path.is_file():
        with path.open(encoding="utf-8-sig", errors="replace") as log:
            for line in log:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(e, dict):
                    continue
                item = e.get("item")
                if not isinstance(item, dict):
                    item = {}
                if (e.get("type") == "item.completed" and item.get("type") == "agent_message"
                        and item.get("phase") in (None, "final_answer")):
                    if isinstance(item.get("text"), str):
                        final = item["text"]
                elif e.get("event") == "result" and isinstance(e.get("result"), dict):
                    if isinstance(e["result"].get("response"), str):
                        final = e["result"]["response"]
                elif e.get("type") == "result" and isinstance(e.get("result"), str):
                    final = e["result"]
                elif e.get("type") == "message" and e.get("role") == "assistant":
                    if isinstance(e.get("content"), str):
                        chunks.append(e["content"])
    return final or "".join(chunks) or "未记录最终文字回复。"


def prompt(root, arm, task, row):
    path = root / "preflight" / arm / (task + ".json")
    if path.is_file():
        try:
            value = read_json(path)["prompt"]
            if isinstance(value, str) and hashlib.sha256(value.encode()).hexdigest() == row["prompt_hash"]:
                return value
        except (OSError, KeyError, TypeError, ValueError):
            pass
    return "提示词缺失或与运行记录不符。"


def workbook_note(root, arm, task, files):
    """Compare the actual grading copy, never the potentially edited work directory."""
    from grade30 import GRADED_BOOKS

    name = GRADED_BOOKS.get(task)
    if not name:
        return ""
    original = root / "source" / task / "environment" / name
    graded = root / "verify" / arm / "work" / task / name
    state = "缺少可读的原件或判分副本，无法核对。"
    try:
        if all(p.resolve(strict=True) == p and p.is_file() and p.stat().st_nlink == 1
               for p in (original, graded)):
            same = original.stat().st_size == graded.stat().st_size
            if same:
                with original.open("rb") as src, graded.open("rb") as copy:
                    for block in iter(lambda: src.read(65536), b""):
                        if block != copy.read(len(block)):
                            same = False
                            break
            if same:
                state = "判分副本与原始输入相同。"
                if any(f.suffix.lower() == ".xlsx" for _, _, _, f in files):
                    state += "还有另存的工作簿，请核对交付文件名。"
            else:
                state = "判分副本与原始输入不同。"
    except (OSError, RuntimeError):
        pass
    return f'<p class="workbook"><b>判分文件 · {escape(name)}</b><br>{state}</p>'


def outputs(root, arm, task, dest, prefix):
    work = root / arm / task
    src = root / "source" / task / "environment"
    files = []
    if not work.is_dir() or work.resolve() != root.resolve() / arm / task:
        return "未找到作答目录。"
    for folder, dirs, names in os.walk(work):
        base = Path(folder)
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in
                   ("node_modules", "__pycache__", "venv") and (base / d).resolve() == base / d]
        for name in names:
            f = base / name
            ext = f.suffix.lower()
            if (name.startswith(".") or ext not in MEDIA and ext not in TEXT | DOCS
                    or f.resolve() != f or not f.is_file() or f.stat().st_nlink != 1):
                continue
            rel = f.relative_to(work)
            original = src / rel
            if task == "lab-unit-harmonization" and rel.parts[0] == "environment":
                original = src.joinpath(*rel.parts[1:])
            if original.exists():
                continue
            files.append((ext not in MEDIA, ext not in (".mp4", ".webm"), rel.as_posix(), f))
    blocks = [workbook_note(root, arm, task, files)]
    for i, (_, _, name, f) in enumerate(sorted(files)):
        ext = f.suffix.lower()
        target = prefix + str(i) + (ext if ext in MEDIA else ".bin")
        shutil.copyfile(f, dest / target)
        size = f.stat().st_size
        display_size = f"{size} B" if size < 1024 else f"{size / 1024:,.1f} KB"
        link = (f'<a download="{escape(f.name)}" href="{target}">下载 {escape(name)}</a>'
                f' <small>{display_size}</small>')
        mime = MEDIA.get(ext, "")
        if mime.startswith(("audio/", "video/")):
            tag = mime.split("/")[0]
            link = f'<{tag} controls preload="metadata" src="{target}"></{tag}>' + link
        elif mime:
            link = f'<details><summary>预览图片</summary><img loading="lazy" src="{target}" alt="{escape(name)}"></details>' + link
        elif ext in TEXT:
            with f.open("rb") as stream:
                text = stream.read(32768).decode("utf-8-sig", "replace")
            link += '<details><summary>查看文本</summary><pre>' + escape(text) + (
                "…（仅预览前 32 KB）" if size > 32768 else "") + "</pre></details>"
        blocks.append('<div class="file-item">' + link + "</div>")
    return "".join(blocks) or "没有可展示的新增文件。"


ASSETS = Path(__file__).resolve().parents[1] / "assets"
STYLE = "\n".join((ASSETS / name).read_text("utf8") for name in ("theme.css", "review.css"))
ICONS = (ASSETS / "icons.html").read_text("utf8")


def build(root, rows, labels):
    root = root.resolve()
    dest = Path(tempfile.mkdtemp(prefix="review-", dir=root / "report"))
    try:
        return _pages(root, rows, labels, dest)
    except BaseException:
        # Only remove this unpublished directory, never an existing private review.
        if dest.resolve() == dest and dest.parent == root / "report":
            shutil.rmtree(dest, ignore_errors=True)
        raise


def _pages(root, rows, labels, dest):
    links = {}
    for n, r in enumerate(rows, 1):
        task = r["task"]
        if not re.fullmatch(r"[\w-]+", task):
            raise ValueError(task)
        title = escape(labels.get(task, task))
        nav = '<nav><a href="../index.html#q%d">返回逐题成绩</a>' % n
        if n > 1:
            nav += f'<a class="btn sm" rel="prev" href="q{n-1}.html">上一题</a>'
        if n < len(rows):
            nav += f'<a class="btn sm" rel="next" href="q{n+1}.html">下一题</a>'
        nav += '</nav>'
        prompts = {a: prompt(root, a, task, r[a]) for a in ("off", "on")}
        card = Path(__file__).resolve().parents[1] / "cards" / (task + ".md")
        try:
            stored = root / "source" / task / "prompt.txt"
            body = (stored.read_text("utf8").strip() if stored.is_file()
                    else read_card(card).split("---", 2)[-1].strip())
        except (OSError, ValueError):
            body = ""
        if not body or not all(body in p for p in prompts.values()):
            body = "当前题卡与记录无法核对，请以各组实际提示词为准。"
        same = r["off"]["prompt_hash"] == r["on"]["prompt_hash"]
        off_sc, on_sc = r["off"]["continuous"], r["on"]["continuous"]
        dval = on_sc - off_sc
        d_cls = {"up": "good", "down": "bad", "tie": "plain"}[direction(dval)]
        hash_txt = "两组提示词一致" if same else "两组提示词不同"
        html = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} · 薯大师</title>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file:; media-src 'self' file:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<style>{STYLE}</style>
<body class="frame">
{ICONS}
<header class="topbar"><b class="brand">薯大师<span class="brand-sub">逐题明细</span></b>{nav}</header>
<section class="summary-strip">
<div><div class="row context">第 {n} / {len(rows)} 题<span>仅本机可见</span></div><h1>{title}</h1></div>
<div class="difference"><span>开启 Skill 后的分差</span><strong class="{d_cls}">{delta_label(dval)} <small>分</small></strong>
<div class="jump"><a href="#off">关闭 {off_sc:.2f}</a><a href="#on">开启 {on_sc:.2f}</a></div></div>
</section>
<details class="prompt-box info-row"><summary>
<svg class="icon" aria-hidden="true"><use href="#i-lines"/></svg>
查看题目原文<span class="same">{hash_txt}</span></summary>
<p>{source_html(task)}</p><pre>{escape(body)}</pre></details>
<main>"""
        for arm, label in (("off", "关闭组"), ("on", "开启组")):
            row = r[arm]
            answer = reply(root / "trace" / arm / (task + ".jsonl"))
            files = outputs(root, arm, task, dest, f"q{n}-{arm}-")
            reads = row.get("skill_records") or row.get("reads") or row.get("injected") or "无记录"
            html += f"""<article class="sheet arm-{arm}" id="{arm}">
<header><h2>{label}<strong>{row['continuous']:.2f} <small>分</small></strong></h2>
<div class="track" aria-hidden="true"><i style="width:{max(0, min(100, row['continuous'])):.4f}%"></i></div></header>
<dl class="kv"><div><dt>耗时</dt><dd>{row['seconds']:.1f} 秒</dd></div><div><dt>Token</dt><dd>{row['total']:,}</dd></div><div><dt>Skill 记录</dt><dd>{escape(str(reads))}</dd></div></dl>
<details class="info-row"><summary>完整任务提示词（不含系统指令）</summary><pre>{escape(prompts[arm])}</pre></details>
<section><h3><svg class="icon" aria-hidden="true"><use href="#i-lines"/></svg>模型最终回复</h3><pre>{escape(answer)}</pre></section>
<section><h3><svg class="icon" aria-hidden="true"><use href="#i-layer"/></svg>交付物与过程文件</h3>{files}</section></article>"""
        html += '</main><p class="foot-note">列出作答目录新增的常用媒体、文档和代码文件，不含原始输入。下载后请先检查内容。</p>' + nav.replace("<nav>", '<nav class="page-nav">') + '</body></html>'
        (dest / f"q{n}.html").write_text(html, "utf8")
        links[task] = f'<br><a id="q{n}" href="{dest.name}/q{n}.html">查看明细</a>'
    return links
