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
    blocks = []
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


STYLE = """
*{box-sizing:border-box}body{margin:auto;padding:24px;max-width:1240px;background:#f4f7fb;color:#11203b;
font:16px/1.65 'Segoe UI','Microsoft YaHei',sans-serif;overflow-wrap:anywhere}
a,summary{color:#204ac1;cursor:pointer;font-weight:600}nav,h2{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
h1{font-size:26px}h2{font-size:21px;margin:0}h3{font-size:16px;margin:16px 0 6px}
section,article{padding:20px;background:white;border:1px solid #d9e2ef;border-radius:14px;min-width:0}
main{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:16px 0}
pre{font:inherit;white-space:pre-wrap;max-height:25em;overflow:auto;margin:4px 0}
details,div{padding:12px 0;border-top:1px solid #d9e2ef}details pre{background:#f4f7fb;padding:12px;font-size:14px}
video,img,audio{display:block;width:100%;max-height:390px;margin-bottom:8px;object-fit:contain}
small,p{color:#50617a}strong{color:#204ac1}article+article strong{color:#007054}
@media(max-width:740px){main{grid-template-columns:1fr}body{padding:12px}article,section{padding:14px}}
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
        body = card.read_text("utf8").split("---", 2)[-1].strip() if card.exists() else ""
        if not body or not all(body in p for p in prompts.values()):
            body = "当前题卡与记录无法核对，请以各组实际提示词为准。"
        same = r["off"]["prompt_hash"] == r["on"]["prompt_hash"]
        html = f"""<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} · 薯大师</title>
<style>{STYLE}</style>{nav}<h1>{title}</h1><section><h2>题目原文</h2><pre>{escape(body)}</pre>
<small>两组任务提示词哈希{"一致" if same else "不同"} · 下方展示发送给客户端的任务提示词，不含客户端内部系统指令。</small></section><main>"""
        for arm, label in (("off", "关闭组"), ("on", "开启组")):
            row = r[arm]
            answer = reply(root / "trace" / arm / (task + ".jsonl"))
            files = outputs(root, arm, task, dest, f"q{n}-{arm}-")
            reads = row.get("skill_records") or row.get("reads") or row.get("injected") or "无记录"
            html += f"""<article><h2>{label}<strong>{row['continuous']:.2f} 分</strong></h2>
<p>{row['seconds']:.1f} 秒 · {row['total']:,} Token<br>Skill 读取或注入 · {escape(reads)}</p>
<details><summary>查看完整任务提示词</summary><pre>{escape(prompts[arm])}</pre></details>
<h3>模型最终回复</h3><pre>{escape(answer)}</pre><h3>交付物与过程文件</h3>{files}</article>"""
        html += "</main><p>列出作答目录新增的常用媒体、文档和代码文件，不含原始输入。下载后请先检查内容。</p>" + nav + "</html>"
        (dest / f"q{n}.html").write_text(html, "utf8")
        links[task] = f'<br><a id="q{n}" href="{dest.name}/q{n}.html">查看明细 →</a>'
    return links
