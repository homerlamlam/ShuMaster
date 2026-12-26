"""Adapted from SkillBench inventory.profile. Metadata only, without Node or CLI."""

import datetime as dt
import hashlib
import json
import os
import re
import stat
from itertools import islice
from pathlib import Path

if __package__:
    from .codex_receipts import document_prefix
    from .platform_utils import scan_path
else:
    from codex_receipts import document_prefix
    from platform_utils import scan_path

MAX_BYTES = 4 * 1024 * 1024
REF_RE = re.compile(
    r"(?<![:/\w.-])((?:scripts|references|assets)/[A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,8})(?![\w./-])"
)
FENCE_RE = re.compile(r"(?ms)^[ \t]*(?:```|~~~).*?^[ \t]*(?:```|~~~)[ \t]*$")
TREE_LINE_RE = re.compile(r"(?m)^[ \t]*[├└│─]+[ \t]*.*$")
TABLE_EXAMPLE_RE = re.compile(
    r"(?i)(?:such as|for example|e\.g\.|example|例如|比如|示例|如)\s*[`\"'“「]?\s*$"
)
PLACEHOLDER_RE = re.compile(
    r"(?i)^(?:scripts|references|assets)/(?:tool\.(?:sh|js|py)|x\.mp4|foo\.[^/]+|bar\.[^/]+|example\.[^/]+|sample\.[^/]+|demo\.[^/]+|my-[^/]+)$"
)
CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
TRIGGER_CUE_RE = re.compile(
    r"(?i)\b(?:when|use when|use for|trigger|whenever|if the user)\b|提到|用于|适用|场景|何时|用来|帮你|帮助|在用户"
)


def est_text_tokens(text: str) -> int:
    cjk = len(CJK_CHAR_RE.findall(text))
    non_cjk = len(text) - cjk
    return max(0, int(round(cjk * 1.5 + non_cjk / 4.0)))


_est_text_tokens = est_text_tokens


def _strip_doc_examples(desc: str) -> str:
    cleaned = FENCE_RE.sub("", desc)
    return TREE_LINE_RE.sub("", cleaned)


def _is_example_ref(text: str, match: re.Match, ref: str) -> bool:
    if PLACEHOLDER_RE.match(ref):
        return True
    prefix = text[max(0, match.start() - 36) : match.start()]
    # Ignore inline code examples preceded by example cues like "such as `assets/logo.svg`".
    if prefix.endswith("`") and TABLE_EXAMPLE_RE.search(prefix[:-1]):
        return True
    if TABLE_EXAMPLE_RE.search(prefix):
        return True
    # Ignore prose mentions of placeholder-style bash/node invocations in markdown docs.
    if re.search(r"(?i)\b(?:bash|sh|node|python3?)\s+$", prefix):
        return True
    line_start = text.rfind("\n", 0, match.start()) + 1
    line_end = text.find("\n", match.end())
    line_prefix = text[line_start : match.start()]
    line = text[line_start : len(text) if line_end == -1 else line_end]
    # Ignore doc examples, downloaded output paths, and generated-artifact specifications.
    if re.search(
        r"(?i)(?:\bexamples?\b|such as|e\.g\.|for example|example\.com|generated directory contains|"
        r"(?:^|\s)(?:-o|--output|-OutFile)\s+[\"\']?$)",
        line_prefix,
    ):
        return True
    if re.search(r"(?i)example\.com|<name>", line):
        return True
    if re.search(r"(?i)(?:may justify|may need a|when the user chooses)", line):
        return True
    if re.search(
        r"(?i)\b(?:copy|save|write|move|export|generate|create)\b.*?\b(?:to|into|as|at)\b"
        r"|(?:写入|保存到|复制到|生成至|输出到|另存为)", line_prefix
    ):
        return True
    # Ignore table/path documentation lines mentioning optional files.
    if line.lstrip().startswith("|") and re.search(r"(?i)optional|such as|e\.g\.|例如|可选", line):
        return True
    return False


def profile(f, cli=(), *, info=None, single_file=False):
    info = info or f.stat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Not a regular Skill file")
    if info.st_size > MAX_BYTES:
        raise ValueError("Oversized Skill metadata")
    with f.open("rb") as stream:
        content = stream.read(info.st_size + 1)
    if len(content) != info.st_size:
        raise ValueError("Skill changed during scan")
    desc = content.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    issues = []
    issue_codes = []
    quality_tips = []
    fm = re.match(r"\A---[ \t]*\r?\n([\s\S]*?)\r?\n---(?:\r?\n|\Z)", desc)
    declared_name = ""
    if not fm:
        issues.append("缺少 YAML frontmatter")
        issue_codes.append("missing_frontmatter")
        m = re.search(r"(?m)^description:[ \t]*([\s\S]*?)(?=\n(?:\S)|\Z)", desc)
        detail = " ".join(m[1].strip(' "|>\x27-').split()) if m else ""
    else:
        head = fm.group(1)
        nm = re.search(r"(?m)^name:[ \t]*(.*)$", head)
        if not nm or not nm.group(1).strip(' "\'\t\r'):
            issues.append("缺少 name 字段")
            issue_codes.append("missing_name")
        else:
            declared_name = nm.group(1).strip(' "\'\t\r')
        m = re.search(r"(?m)^description:[ \t]*([\s\S]*?)(?=\n(?:\S)|\Z)", head)
        detail = " ".join(m[1].strip(' "|>\x27-').split()) if m else ""
        if not detail:
            issues.append("缺少 description 字段")
            issue_codes.append("missing_description")
        elif len(detail) > 300:
            issues.append(f"简介偏长（{len(detail)} 字），易占用目录预算")
            issue_codes.append("long_description")

    scan_text = _strip_doc_examples(desc)
    links = sorted(set(re.findall(r"\.\./([\w-]+)/SKILL\.md", scan_text)))
    broken = []
    for target in links:
        if not (f.parent.parent / target / "SKILL.md").is_file():
            broken.append(f"引用文件不存在：../{target}/SKILL.md")
    seen_refs = set()
    for match in REF_RE.finditer(scan_text):
        ref = match.group(1)
        if ".." in ref or ref in seen_refs or _is_example_ref(scan_text, match, ref):
            continue
        seen_refs.add(ref)
        if not (f.parent / ref).exists():
            broken.append(f"引用文件不存在：{ref}")
    broken.sort()
    if broken:
        issue_codes.append("broken_reference")
    if len(broken) > 5:
        issues.extend(broken[:5])
        issues.append("其余缺失引用已省略")
    else:
        issues.extend(broken)

    lines = len(desc.splitlines())
    body_tokens = _est_text_tokens(desc)
    desc_tokens = _est_text_tokens(detail)
    target_tokens = _est_text_tokens(detail[:160]) if len(detail) > 220 else desc_tokens
    savable_tokens = max(0, desc_tokens - target_tokens) if len(detail) > 220 else 0
    has_trigger_cue = bool(TRIGGER_CUE_RE.search(detail))

    if len(detail) > 300:
        quality_tips.append(
            f"说明偏长（{len(detail)} 字），建议精简至 160 字以内，全文估算可缩短约 {savable_tokens} Tokens，不代表实际回收量"
        )
    elif 0 < len(detail) < 20:
        quality_tips.append(
            f"说明较短（{len(detail)} 字），缺少触发场景描述，可核对触发条件"
        )
    if detail and not has_trigger_cue and len(detail) < 120:
        quality_tips.append(
            "说明缺少明确触发场景词（如「用于…/何时使用」），可核对适用范围"
        )
    source_name = f.stem if single_file else f.parent.name
    if declared_name and declared_name.casefold() != source_name.casefold():
        quality_tips.append(
            f"声明名 {declared_name} 与{'文件名' if single_file else '目录名'} {source_name} 不一致，显式调用时易混淆"
        )
    if lines > 500 or body_tokens > 4500:
        quality_tips.append(
            f"正文较长（{lines} 行，约 {body_tokens} Tokens），触发时占用大量上下文，建议将详细参考拆分至 references/"
        )

    return dict(
        name=source_name,
        single_file=single_file,
        declared_name=declared_name,
        cli=f in cli,
        path=str(f),
        description=detail[:420],
        description_tokens=desc_tokens,
        fallback_description=next((line.strip()[:420] for line in (desc[fm.end():] if fm else desc).splitlines() if line.strip()), ""),
        links=links,
        hash=hashlib.sha256(content).hexdigest(),
        _receipt_prefix=document_prefix(desc),
        issues=issues,
        issue_codes=issue_codes,
        lines=lines,
        mtime=dt.date.fromtimestamp(info.st_mtime).isoformat(),
        desc_chars=len(detail),
        body_tokens=body_tokens,
        has_trigger_cue=has_trigger_cue,
        quality_tips=quality_tips,
        savable_tokens=savable_tokens,
    )

def claude_installs(manifest):
    """Yield valid local plugin roots and signal errors per installation, not per file."""
    root = manifest.parent
    for plugin, specs in json.loads(manifest.read_bytes())["plugins"].items():
        if not isinstance(specs, list):
            yield None
            continue
        for spec in specs:
            try:
                folder = Path(spec["installPath"])
                if not folder.is_relative_to(root) or ".." in folder.parts:
                    continue
                if folder.resolve().is_relative_to(root.resolve()):
                    yield folder, plugin.split("@")[0]
            except (ValueError, KeyError, TypeError, OSError, RuntimeError):
                yield None


def _redirected(info):
    return stat.S_ISLNK(info.st_mode) or (
        os.name == "nt" and info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _locations(base):
    """Resolve the root once. Resolve redirected folders and files individually."""
    try:
        with os.scandir(base) as entries:
            root = base.resolve(strict=True)
            for entry in entries:
                try:
                    if not entry.is_dir():
                        continue
                    linked = (
                        _redirected(entry.stat(follow_symlinks=False))
                        if os.name == "nt" else entry.is_symlink()
                    )
                except (FileNotFoundError, NotADirectoryError):
                    continue
                except OSError:
                    # Still try the file so failures are counted per entry.
                    linked = True
                path = scan_path(base / entry.name / "SKILL.md")
                yield path, None if linked else root / entry.name / path.name
    except (FileNotFoundError, NotADirectoryError):
        return


def _read_batch(entries):
    rows = []
    for path, canonical in entries:
        try:
            info = path.lstat()
            if canonical is None or _redirected(info):
                canonical = path.resolve(strict=True)
                info = None
            rows.append((path, canonical, profile(path, info=info)))
        except (FileNotFoundError, NotADirectoryError):
            continue
        except (OSError, ValueError, RuntimeError, OverflowError):
            rows.append(None)
    return rows


def folder_profiles(base):
    """Bound queued work and return entries in discovery order, including errors."""
    paths = _locations(base)
    batch_size = 64
    workers = 4
    block_size = workers * batch_size
    block = list(islice(paths, block_size))
    if len(block) < block_size:
        yield from _read_batch(block)
        return

    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=workers) as pool:
        while block:
            batches = (block[i:i + batch_size] for i in range(0, len(block), batch_size))
            for rows in pool.map(_read_batch, batches):
                yield from rows
            block = list(islice(paths, block_size))
