"""Adapted from SkillBench inventory.profile. Metadata only, without Node or CLI."""

import re, hashlib

PERSONAL = []


def profile(f, cli=()):
    desc = f.read_text("utf-8-sig", errors="replace")
    m = re.search(r"(?m)^description:\s*([\s\S]*?)(?=\n(?:\S)|\Z)", desc)
    detail = " ".join(m[1].strip(' "|>\x27-').split()) if m else ""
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
        group=group,
        plugin=plugin,
        cli=f in cli,
        path=str(f),
        description=detail[:420],
        links=sorted(set(re.findall(r"\.\./([\w-]+)/SKILL\.md", desc))),
        hash=hashlib.sha256(f.read_bytes()).hexdigest(),
    )
