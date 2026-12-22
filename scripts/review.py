"""Private, offline task comparisons. Never include these pages in the return ZIP."""
import hashlib
import json
import os
import re
import shutil
import tempfile
from html import escape
from pathlib import Path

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
                item = e.get("item") or {}
                if (e.get("type") == "item.completed" and item.get("type") == "agent_message"
                        and item.get("phase") in (None, "final_answer")):
                    final = item.get("text")
                elif e.get("event") == "result" and isinstance(e.get("result"), dict):
                    final = e["result"].get("response")
                elif e.get("type") == "result" and isinstance(e.get("result"), str):
                    final = e["result"]
                elif e.get("type") == "message" and e.get("role") == "assistant":
                    chunks.append(e.get("content", ""))
    return final or "".join(chunks) or "未记录最终文字回复。"


def prompt(root, arm, task, row):
    path = root / "preflight" / arm / (task + ".json")
    if path.is_file():
        value = json.loads(path.read_bytes())["prompt"]
        if hashlib.sha256(value.encode()).hexdigest() == row["prompt_hash"]:
            return value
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
        link = (f'<a download="{escape(f.name)}" href="{target}">下载 {escape(name)}</a>'
                f' <small>{size / 1024:,.1f} KB</small>')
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
        blocks.append("<div>" + link + "</div>")
    return "".join(blocks) or "没有可展示的新增文件。"


STYLE = (Path(__file__).resolve().parents[1] / "assets/theme.css").read_text("utf8") + """
body {padding:0 28px 44px;max-width:1240px}
nav {display:flex;align-items:center;gap:14px;flex-wrap:wrap;font-size:14px;margin-left:auto;color:var(--muted)}
nav a,article a {display:inline-block;padding:8px 0}
h1 {font-size:26px;margin:4px 0 12px}
.summary-strip {display:flex;align-items:center;flex-wrap:wrap;gap:10px 18px;padding:14px 18px;background:var(--cream);border-radius:14px;margin-bottom:14px;font-size:14.5px}
.summary-strip b {font-family:var(--digits);font-size:16px;color:var(--ink)}
.pill {display:inline-block;font-size:12.5px;font-weight:700;padding:3px 10px;border-radius:999px;white-space:nowrap}
.pill.good {background:#e2f6ee;color:var(--positive)}
.pill.bad {background:#fdece9;color:var(--negative)}
.pill.warn {background:var(--sand);color:var(--amber)}
.pill.plain {background:var(--wash);color:var(--muted)}
.prompt-box {border:1px solid var(--line);border-radius:12px;padding:0 16px;background:var(--paper);margin-bottom:18px}
.prompt-box>summary {font-weight:600;color:var(--accent);padding:11px 0;min-height:42px}
.prompt-box pre {background:var(--wash);padding:14px;border-radius:10px;font-size:13.5px}
main {display:grid;grid-template-columns:1fr 1fr;gap:18px;margin:14px 0 16px}
article {padding:20px 22px;border-radius:16px;border:1px solid var(--line);min-width:0}
article.arm-off {background:var(--wash);border-top:4px solid #7b8ca4}
article.arm-on {background:var(--cream);border-top:4px solid var(--gold)}
article header-row,article h2 {display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap;font-size:18px;margin:0 0 12px}
article strong {font:800 28px/1.1 var(--digits);color:var(--ink)}
dl.kv {display:grid;grid-template-columns:96px minmax(0,1fr);gap:6px 12px;margin:0 0 12px;padding:10px 12px;background:rgba(255,255,255,.72);border-radius:10px;font-size:13.5px}
dl.kv dt {color:var(--muted);font-weight:600}
dl.kv dd {margin:0;color:var(--ink);overflow-wrap:anywhere}
h3 {font-size:14.5px;font-weight:700;color:var(--ink);margin:16px 0 6px}
.workbook {padding:10px 14px;background:var(--paper);border:1px solid var(--line);border-radius:10px;overflow-wrap:anywhere;font-size:13.5px}
pre {font:inherit;white-space:pre-wrap;max-height:22em;overflow:auto;margin:6px 0 10px;line-height:1.7;font-size:14px}
details,article .file-item {border-top:1px solid rgba(16,39,80,.10)}
details pre {background:var(--paper);padding:14px;font-size:13.5px;border-radius:10px;border:1px solid var(--line)}
.file-item {padding:8px 0}
video,img,audio {display:block;width:100%;max-height:390px;margin:10px 0 4px;object-fit:contain;border-radius:8px}
.foot-note {font-size:13px;color:var(--muted);margin:8px 0 14px}
body>nav {border-top:1px solid var(--line);padding-top:12px;margin-top:8px}
@media(max-width:740px){
 main {grid-template-columns:1fr}
 body {padding:0 14px 28px}
 article {padding:16px}
 dl.kv {grid-template-columns:1fr;gap:2px}
 nav {width:100%;gap:8px;margin-left:0}
 nav span {order:-1;width:100%}
}
"""


def build(root, rows, labels):
    root = root.resolve()
    dest = Path(tempfile.mkdtemp(prefix="review-", dir=root / "report"))
    links = {}
    for n, r in enumerate(rows, 1):
        task = r["task"]
        if not re.fullmatch(r"[\w-]+", task):
            raise ValueError(task)
        title = escape(labels.get(task, task))
        nav = '<nav><a href="../index.html#q%d">← 返回逐题成绩</a>' % n
        nav += f'<span>第 {n} / {len(rows)} 题 · 仅本机可见</span>'
        if n > 1:
            nav += f'<a href="q{n-1}.html">上一题</a>'
        if n < len(rows):
            nav += f'<a href="q{n+1}.html">下一题</a>'
        nav += '</nav>'
        prompts = {a: prompt(root, a, task, r[a]) for a in ("off", "on")}
        card = Path(__file__).resolve().parents[1] / "cards" / (task + ".md")
        from local_cards import read_card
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
        d_cls = "good" if dval > 0.0049 else ("bad" if dval < -0.0049 else "plain")
        hash_cls = "good" if same else "warn"
        hash_txt = "两组提示词一致" if same else "两组提示词不同"
        html = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} · 薯大师</title>
<style>{STYLE}</style><header><b class="brand">薯大师</b>{nav}</header><h1>{title}</h1>
<div class="summary-strip"><span>关闭组 <b>{off_sc:.2f} 分</b> → 开启组 <b>{on_sc:.2f} 分</b></span><span class="pill {d_cls}">{dval:+.2f}</span><span class="pill {hash_cls}">{hash_txt}</span></div>
<details class="prompt-box"><summary>查看题目原文</summary><pre>{escape(body)}</pre></details>
<main>"""
        for arm, label in (("off", "关闭组"), ("on", "开启组")):
            row = r[arm]
            answer = reply(root / "trace" / arm / (task + ".jsonl"))
            files = outputs(root, arm, task, dest, f"q{n}-{arm}-")
            reads = row.get("skill_records") or row.get("reads") or row.get("injected") or "无记录"
            html += f"""<article class="arm-{arm}"><h2>{label}<strong>{row['continuous']:.2f} 分</strong></h2>
<dl class="kv"><dt>耗时</dt><dd>{row['seconds']:.1f} 秒</dd><dt>Token</dt><dd>{row['total']:,}</dd><dt>Skill 记录</dt><dd>{escape(reads)}</dd></dl>
<details><summary>查看完整任务提示词（不含客户端系统指令）</summary><pre>{escape(prompts[arm])}</pre></details>
<h3>模型最终回复</h3><pre>{escape(answer)}</pre><h3>交付物与过程文件</h3>{files}</article>"""
        html += '</main><p class="foot-note">列出作答目录新增的常用媒体、文档和代码文件，不含原始输入。下载后请先检查内容。</p>' + nav + '</html>'
        (dest / f"q{n}.html").write_text(html, "utf8")
        links[task] = f'<br><a id="q{n}" href="{dest.name}/q{n}.html">查看明细 →</a>'
    return links
