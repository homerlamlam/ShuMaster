"""Adapted from SkillBench inventory.profile. Metadata only, without Node or CLI."""

import datetime as dt
import hashlib
import re

PERSONAL = []
REF_RE = re.compile(
    r"(?<![:/\w.-])((?:scripts|references|assets)/[A-Za-z0-9_./-]+\.[A-Za-z0-9]{1,8})(?![\w./-])"
)


def profile(f, cli=()):
    desc = f.read_text("utf-8-sig", errors="replace")
    stat = f.stat()
    issues = []
    fm = re.match(r"\A---[ \t]*\r?\n([\s\S]*?)\r?\n---(?:\r?\n|\Z)", desc)
    declared_name = ""
    if not fm:
        issues.append("缺少 YAML frontmatter")
        m = re.search(r"(?m)^description:\s*([\s\S]*?)(?=\n(?:\S)|\Z)", desc)
        detail = " ".join(m[1].strip(' "|>\x27-').split()) if m else ""
    else:
        head = fm.group(1)
        nm = re.search(r"(?m)^name:\s*(.+)$", head)
        if not nm or not nm.group(1).strip(' "\'\t\r'):
            issues.append("缺少 name 字段")
        else:
            declared_name = nm.group(1).strip(' "\'\t\r')
        m = re.search(r"(?m)^description:\s*([\s\S]*?)(?=\n(?:\S)|\Z)", head)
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
    group = (
        "个人"
        if f.parent.parent in PERSONAL
        else ("系统" if f.parent.parent.name == ".system" else "插件")
    )
    plugin = (
        f.parent.parents[2].name
        if group == "插件" and len(f.parent.parents) > 2
        else ""
    )
    return dict(
        name=f.parent.name,
        declared_name=declared_name,
        group=group,
        plugin=plugin,
        cli=f in cli,
        path=str(f),
        description=detail[:420],
        links=links,
        hash=hashlib.sha256(f.read_bytes()).hexdigest(),
        issues=issues,
        lines=len(desc.splitlines()),
        mtime=dt.date.fromtimestamp(stat.st_mtime).isoformat(),
        desc_chars=len(detail),
    )
