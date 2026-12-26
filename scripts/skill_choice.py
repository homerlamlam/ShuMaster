"""Optional per-run instruction, independent of the selected paper."""

from collections import Counter
import re


def valid(name):
    return isinstance(name, str) and bool(re.fullmatch(r"[^\W_][\w.:-]{0,127}", name))


def choices(rows):
    names = Counter(row["name"] for row in rows if valid(row.get("name")))
    return sorted((name for name, n in names.items() if n == 1), key=str.casefold)


def resolve(name, inventory):
    if not name:
        return ""
    if not valid(name):
        raise ValueError("Selected skill unavailable or ambiguous")
    if inventory.count(name) == 1:
        return name
    folded = name.casefold()
    exact_ci = [x for x in inventory if x.casefold() == folded]
    if len(exact_ci) == 1:
        return exact_ci[0]
    if ":" in name:
        raise ValueError("Selected skill unavailable or ambiguous")
    bare_folded = folded
    by_suffix = [
        x for x in inventory
        if (x.partition(":")[2] if ":" in x else x).casefold() == bare_folded
    ]
    if len(by_suffix) == 1:
        return by_suffix[0]
    raise ValueError("Selected skill unavailable or ambiguous")


def check(name, inventory):
    resolve(name, inventory)


def instruction(name):
    if not name:
        return ""
    if not valid(name):
        raise ValueError("Invalid Skill name")
    return (
        f"\n\n本题指定使用 {name}。如果初始可用 Skill 清单中列出了它，"
        "请在开始制作前读取该 Skill 的完整 SKILL.md，并在本题中应用适用的本地工作流程。"
        "如清单中没有它，请直接完成任务，禁止搜索、访问或安装任何 Skill。"
        "两种情况下均不得选择其他 Skill。不得联网、安装依赖或改变交付要求。"
    )
