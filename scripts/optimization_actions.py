"""Format read-only recommendations. Ranking and eligibility belong to optimize."""

from itertools import islice

_PREVIEW = "python -B -X utf8 doctor.py disable"


def _action(
    kind, priority, count, *, title, impact, items, prompt, preview="", savings=None
):
    return dict(
        priority=priority,
        kind=kind,
        title=title,
        impact=impact,
        count=count,
        savable_tokens=savings,
        items=list(islice(items, 8)),
        cli_preview=preview,
        ai_prompt=prompt,
    )


def plugins(rows, priority):
    names = [row["plugin"] for row in rows]
    return _action(
        "unused_plugins",
        priority,
        len(rows),
        title=f"核对 {len(rows)} 个观察期内无记录的插件",
        impact="核对作用域、日志覆盖与使用需求",
        items=names,
        prompt=(
            "请先核对以下暂无使用记录插件的用途与启用客户端，"
            "先列方案等我确认后再整体停用（不要单删内部文件）：\n" + "、".join(names)
        ),
    )


def duplicates(pairs, priority):
    return _action(
        "duplicates",
        priority,
        len(pairs),
        title=f"核对 {len(pairs)} 份同来源同文档候选",
        impact="先核对路径、策略和调用关系",
        items=(f"{row['name']}（保留 {keeper['path']}）" for row, keeper in pairs),
        preview=_PREVIEW + " --duplicates",
        prompt=(
            "请先核对以下重复个人 Skill 的来源与附属脚本差异，"
            "确认无独有脚本后用 doctor.py disable --duplicates 演练并等我确认后执行"
            "（可随时 restore 还原）：\n"
            + "\n".join(
                f"- 停用副本: {row['path']}（保留: {keeper['path']}）"
                for row, keeper in pairs[:12]
            )
        ),
    )


def stale(rows, priority):
    names = [row["name"] for row in rows]
    return _action(
        "stale_skills",
        priority,
        len(rows),
        title=f"核对 {len(rows)} 个超 90 天无记录的个人 Skill",
        impact="仅供人工核对，可逆移出",
        items=names,
        preview=_PREVIEW + " " + " ".join(f"--name {n}" for n in names[:5]),
        prompt=(
            "请先核对以下超 90 天无记录的个人 Skill，"
            "先运行 doctor.py disable 演练确认影响范围，"
            "等我确认后再加 --apply 可逆移出观察两周：\n" + "、".join(names)
        ),
    )


def descriptions(rows, priority):
    def label(row):
        return f"{row['name']}（{row.get('desc_chars', 0)} 字）"

    return _action(
        "long_descriptions",
        priority,
        len(rows),
        title=f"精简 {len(rows)} 个个人/项目 Skill 的超长说明",
        impact="仅影响展示简介的客户端，实际收益未测量",
        items=(label(r) for r in rows),
        prompt=(
            "请帮我把以下个人 Skill 的 YAML description 精简到 160 字以内，"
            "保留核心用途与触发场景词，改前先逐条给我看 diff，确认后再保存：\n"
            + "\n".join(f"- {label(r)}：{r.get('path')}" for r in rows[:12])
        ),
    )


def file_issues(rows, priority):
    return _action(
        "file_issues",
        priority,
        len(rows),
        title=f"修复 {len(rows)} 个个人/项目 Skill 的文件异常",
        impact="修复缺失 frontmatter 或断链，确保模型正常识别与执行",
        items=(r["name"] for r in rows),
        prompt=(
            "请检查并列出以下 Skill 的格式缺失或引用断链修复方案，确认后再修改：\n"
            + "\n".join(f"- {r['name']}：{r.get('path')}" for r in rows[:12])
        ),
        savings=0,
    )


def bodies(rows, priority):
    def tokens(row):
        return f"约 {row.get('body_tokens', 0):,} Tokens"

    return _action(
        "bloated_bodies",
        priority,
        len(rows),
        title=f"拆分 {len(rows)} 个正文过长的 Skill",
        impact="将详细参考移至 references/，降低触发时的上下文膨胀",
        items=(f"{r['name']}（{tokens(r)}）" for r in rows),
        prompt=(
            "请评估以下正文偏长的 Skill，建议将细枝末节拆到同级 references/ 目录"
            "并在 SKILL.md 保留索引，先给拆分方案等我确认后再改：\n"
            + "\n".join(
                f"- {r['name']}（{r.get('lines', 0)} 行，{tokens(r)}）：{r.get('path')}"
                for r in rows[:10]
            )
        ),
        savings=0,
    )


def summary(overflow, duplicates_count, file_count):
    parts = []
    if overflow:
        parts.append("最近一次 Codex 记录有目录预算告警")
    if duplicates_count:
        parts.append(f"{duplicates_count} 份同文档候选需核对")
    if file_count:
        parts.append(f"{file_count} 个个人或项目条目有待核对的格式或引用")
    parts.append("实际可回收量未知，不能由未显示简介或无记录推断")
    return "。".join(parts) + "。"
