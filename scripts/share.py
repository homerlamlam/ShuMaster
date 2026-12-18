"""Render a local, portable PNG from a report or a return archive."""

import papers
import ast, json, os, sys, zipfile
from pathlib import Path
from collections import Counter
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont


def names(r):
    value = r.get("injected") or []
    if isinstance(value, str):
        value = ast.literal_eval(value)
    return {v.strip() for v in [*r["reads"].split(","), *value] if v.strip()}


def draw(data, out):
    rows = data["rows"]
    profile = data["selection"].get("profile", "pro")
    if (
        data["selection"] != papers.read(profile)
        or [r["task"] for r in rows] != data["selection"]["chosen"]
    ):
        raise ValueError("Mismatched form")
    m = data["summary"]
    label = rows[0]["on"]
    evidence = [names(row["on"]) for row in rows]
    used = Counter(name for items in evidence for name in items)
    recorded = sum(bool(items) for items in evidence)
    paired = m["continuous"]
    diff = paired["delta"]
    delta = f"{diff:+.2f}" if abs(diff) >= 0.005 else "0.00"
    title = (papers.SPECIAL[profile]["title"] if profile in papers.SPECIAL else
             {"screen": "极速体检", "quick": "快速跑分", "pro": "专业测评"}[profile])
    client = data.get("agent", "")
    client = {
        "agy": "Antigravity", "claude": "Claude Code",
        "gemini": "Gemini CLI", "codex": "Codex",
    }.get(client, client)
    model = label["model"].replace("gpt-", "GPT-").replace("-astra", " Astra")
    skill = data.get("skill")
    navy, gold, paper = "#102750", "#ffca36", "#fcf5e9"
    muted, pale = "#50617a", "#c8d6ed"
    width, margin = 1080, 64
    inner = width - margin * 2

    @lru_cache(None)
    def font(face, size):
        extension = ".ttc" if face.startswith("msyh") else ".ttf"
        path = Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts" / (face + extension)
        return ImageFont.truetype(str(path), size)

    def lines(value, size, limit=inner):
        """Wrap long IDs instead of reducing them to unreadable fine print."""
        face = font("msyhbd", size)
        while value:
            end = min(len(value), limit // max(1, size // 5))
            while end > 1 and face.getlength(value[:end]) > limit:
                end -= 1
            if end < len(value):
                split = max(value.rfind(char, 0, end) for char in "-_/ .") + 1
                if split >= end // 2:
                    end = split
            yield value[:end]
            value = value[end:]

    model_lines = list(lines(model, 52))
    mode = "由模型自主选择 Skill"
    ordered = sorted(used, key=lambda n: (-used[n], n))
    if skill:
        mode = "整卷指定同一项 Skill" if skill in used else "未检测到指定项的读取或注入记录"
        ordered = [skill] + [name for name in ordered if name != skill]
    if sum(used.values()) > recorded:
        mode += " · 同一题可记录多项 Skill"
    records = [
        (list(lines(("指定 · " if name == skill else "") + name, 34, inner - 152)), used[name])
        for name in ordered
    ]
    # Expand only for unusually long identifiers or many distinct Skill records.
    hero = 228 + 68 * len(model_lines)
    table = hero + 332
    footer = table + 436
    list_top = footer + 166
    height = list_top + max(78, sum(48 * len(parts) + 22 for parts, _ in records)) + 168
    im = Image.new("RGB", (width, height), paper)
    d = ImageDraw.Draw(im)

    def text(x, y, value, size, color=navy, face="msyhbd", limit=inner, anchor="lt"):
        while size > 16 and font(face, size).getlength(value) > limit:
            size -= 1
        d.text((x, y), value, fill=color, font=font(face, size), anchor=anchor)

    # Match the two-tone fries mark on the local dashboard.
    for x, y in [(68, 60), (87, 52), (106, 60)]:
        d.rounded_rectangle((x, y, x + 13, 91), 3, gold)
    d.polygon([(64, 80), (124, 80), (116, 121), (72, 121)], navy)
    text(144, 62, "薯大师", 48)
    text(1016, 73, f"{title} · {len(rows)} 题", 35, limit=650, anchor="rt")
    d.line((64, 155, 1016, 155), "#dad6ce", 2)
    for i, line in enumerate(model_lines):
        text(62, 189 + 68 * i, line, 52)
    meta = "   /   ".join(filter(None, (client, label["effort"].upper())))
    text(64, hero - 32, meta, 31, muted)

    # Use the bird from the right side of the original 3:1 brand banner.
    with Image.open(papers.BASE / "just-fries.png") as banner:
        bird = banner.crop((int(banner.width * .575), 0, banner.width, banner.height))
        bird.thumbnail((428, 332), Image.Resampling.LANCZOS)
        im.paste(bird, (width - bird.width, hero))
    text(64, hero + 52, "开启 Skill 后的连续分变化", 37)
    d.rounded_rectangle((66, hero + 259, 602, hero + 282), 10, gold)
    text(54, hero + 110, delta, 194, navy, "segoeuib", 570)

    d.rectangle((0, table, width, footer - 1), navy)
    for i, (key, name) in enumerate((("win", "上升"), ("tie", "持平"), ("loss", "下降"))):
        text(220 + 320 * i, table + 44, f"{paired[key]} 题{name}", 36, "white", anchor="mt")
    d.line((64, table + 121, 1016, table + 121), "#405579", 2)
    for y, caption in [(158, "Skill 状态"), (221, "连续分"), (301, "总 Token"), (366, "累计作答时间")]:
        text(64, table + y, caption, 33, pale)
    for arm, x, name in (("off", 628, "关闭"), ("on", 1016, "开启")):
        group = m[arm]
        text(x, table + 158, name, 33, pale, anchor="rt")
        text(x, table + 209, f"{group['continuous']:.2f}", 62,
             gold if arm == "on" else "white", "segoeuib", 310, "rt")
        total = group.get("total")
        tokens = f"{total:,}" if total is not None else "—"
        text(x, table + 298, tokens, 40, "white", "segoeuib", 310, "rt")
        seconds = group.get("seconds")
        duration = "—" if seconds is None else (
            f"{seconds / 60:.1f} 分钟" if seconds >= 60 else f"{seconds:.1f} 秒"
        )
        text(x, table + 363, duration, 36, "white", limit=310, anchor="rt")

    text(64, footer + 44, "Skill 读取或注入记录", 42)
    text(1016, footer + 47, f"{recorded} / {len(rows)} 题", 38, anchor="rt")
    text(64, footer + 106, mode, 32, muted)
    y = list_top
    if not records:
        text(64, y + 12, "本轮没有检测到读取或注入记录", 34)
    for parts, count in records:
        text(1016, y + 12, f"{count} 题", 32, muted, anchor="rt")
        for part in parts:
            text(64, y + 12, part, 34)
            y += 48
        y += 22
    d.line((64, height - 143, 1016, height - 143), "#dad6ce", 2)
    text(64, height - 113, "分差按未舍入的成绩计算，显示时保留两位小数。", 30, muted)
    text(64, height - 67, "同轮配对，两组每题各答一次。分差不能归因于单个 Skill。", 30, muted)
    im.save(out, optimize=True)


if __name__ == "__main__":
    p = Path(sys.argv[1])
    if p.suffix == ".zip":
        with zipfile.ZipFile(p) as z:
            raw = z.read("results.json")
    else:
        raw = p.read_bytes()
    draw(
        json.loads(raw),
        Path(sys.argv[2]) if len(sys.argv) > 2 else p.with_suffix(".png"),
    )
