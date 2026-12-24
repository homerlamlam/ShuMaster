"""Adapted from SkillBench inventory.profile. Metadata only, without Node or CLI."""

import datetime as dt
import hashlib
import os
import re
import stat
from itertools import islice

MAX_BYTES = 4 * 1024 * 1024
REF_RE = re.compile(
    r"(?<![:/\w.-])((?:scripts|references|assets)/[A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,8})(?![\w./-])"
)


def profile(f, cli=(), *, info=None):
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
    fm = re.match(r"\A---[ \t]*\r?\n([\s\S]*?)\r?\n---(?:\r?\n|\Z)", desc)
    declared_name = ""
    if not fm:
        issues.append("缺少 YAML frontmatter")
        m = re.search(r"(?m)^description:[ \t]*([\s\S]*?)(?=\n(?:\S)|\Z)", desc)
        detail = " ".join(m[1].strip(' "|>\x27-').split()) if m else ""
    else:
        head = fm.group(1)
        nm = re.search(r"(?m)^name:[ \t]*(.*)$", head)
        if not nm or not nm.group(1).strip(' "\'\t\r'):
            issues.append("缺少 name 字段")
        else:
            declared_name = nm.group(1).strip(' "\'\t\r')
        m = re.search(r"(?m)^description:[ \t]*([\s\S]*?)(?=\n(?:\S)|\Z)", head)
        detail = " ".join(m[1].strip(' "|>\x27-').split()) if m else ""
        if not detail:
            issues.append("缺少 description 字段")
        elif len(detail) > 300:
            issues.append(f"简介偏长（{len(detail)} 字），易占用目录预算")
    links = sorted(set(re.findall(r"\.\./([\w-]+)/SKILL\.md", desc)))
    broken = []
    for target in links:
        if not (f.parent.parent / target / "SKILL.md").is_file():
            broken.append(f"引用文件不存在：../{target}/SKILL.md")
    for ref in sorted(set(REF_RE.findall(desc))):
        if ".." in ref:
            continue
        if not (f.parent / ref).exists():
            broken.append(f"引用文件不存在：{ref}")
    if len(broken) > 5:
        issues.extend(broken[:5])
        issues.append("其余缺失引用已省略")
    else:
        issues.extend(broken)
    return dict(
        name=f.parent.name,
        declared_name=declared_name,
        cli=f in cli,
        path=str(f),
        description=detail[:420],
        links=links,
        hash=hashlib.sha256(content).hexdigest(),
        issues=issues,
        lines=len(desc.splitlines()),
        mtime=dt.date.fromtimestamp(info.st_mtime).isoformat(),
        desc_chars=len(detail),
    )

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
                path = base / entry.name / "SKILL.md"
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
