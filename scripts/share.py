"""Render a local, portable PNG from a report or a return archive."""

import json
import sys
import zipfile
from collections import Counter
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

import papers
import platform_utils

from local_io import atomic_path
from report_values import delta_label, direction, duration, percent_change, skill_records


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
    evidence = [skill_records(row["on"]) for row in rows]
    used = Counter(name for items in evidence for name in items)
    recorded = sum(bool(items) for items in evidence)
    paired = m["continuous"]
    diff = paired["delta"]
    delta = delta_label(diff)
    title = (
        papers.SPECIAL[profile]["title"]
        if profile in papers.SPECIAL
        else {"screen": "极速体检", "quick": "快速跑分", "pro": "专业测评"}[profile]
    )
    client = data.get("agent", "")
    client = {
        "agy": "Antigravity",
        "claude": "Claude Code",
        "gemini": "Gemini CLI",
        "codex": "Codex",
    }.get(client, client)
    model = label["model"].replace("gpt-", "GPT-").replace("-astra", " Astra")
    skill = data.get("skill")

    # Unified ShuMaster editorial palette
    paper, card_bg, card_line = "#f5f6f8", "#ffffff", "#dfe4ec"
    navy, navy_line, navy_track = "#182335", "#394559", "#354256"
    gold, sand, slate = "#ffdb5d", "#fff1c5", "#9eb0cb"
    muted, pale = "#53647c", "#c8d6ed"
    pos_fg, pos_bg = "#086a50", "#e2f6ee"
    neg_fg, neg_bg = "#ae3224", "#fdece9"
    neu_bg = "#eef2f7"
    amber_fg = "#864500"

    width, margin = 1080, 56
    inner = width - margin * 2

    fonts = {bold: platform_utils.find_cjk_font(bold=bold) for bold in (True, False)}

    @lru_cache(maxsize=48)
    def font(face, size):
        bold = "bd" in face.lower() or "bold" in face.lower()
        path = fonts[bold]
        if path is not None:
            return ImageFont.truetype(str(path), size)
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()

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

    model_lines = list(lines(model, 48, 860))
    mode = "由模型自主选择 Skill"
    ordered = sorted(used, key=lambda n: (-used[n], n))
    if skill:
        mode = "整卷指定同一项 Skill" if skill in used else "未检测到指定项的读取或注入记录"
        ordered = [skill] + [name for name in ordered if name != skill]
    if sum(used.values()) > recorded:
        mode += " · 同一题可记录多项 Skill"
    records = [
        (list(lines(("指定 · " if name == skill else "") + name, 30, inner - 240)), used[name])
        for name in ordered
    ]

    # Dynamic vertical layout so long names or many Skills never clip
    hero_y = 168
    model_h = 62 * len(model_lines)
    hero_verdict_y = hero_y + model_h + (104 if skill else 74)
    navy_y = hero_verdict_y + 320
    navy_h = 412
    card_y = navy_y + navy_h + 36
    rec_body_h = (
        78
        if not records
        else sum(42 * len(parts) + 34 for parts, _ in records)
    )
    card_h = 152 + rec_body_h + 26
    footer_y = card_y + card_h + 36
    height = footer_y + 112

    with closing(Image.new("RGB", (width, height), paper)) as im:
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, width, navy_y + 50), "#ffe176")

        def text(x, y, value, size, color=navy, face="msyhbd", limit=inner, anchor="lt"):
            while size > 16 and font(face, size).getlength(value) > limit:
                size -= 1
            d.text((x, y), value, fill=color, font=font(face, size), anchor=anchor)

        def pill(x, y, value, fg, bg, size=26, pad_x=18, pad_y=8, anchor="lt"):
            f = font("msyhbd", size)
            tw = f.getlength(value)
            bw = int(tw + pad_x * 2)
            bh = int(size * 1.25 + pad_y * 2)
            x1 = x - bw if anchor == "rt" else x
            y1 = y
            d.rounded_rectangle((x1, y1, x1 + bw, y1 + bh), bh // 2, fill=bg)
            d.text((x1 + bw / 2, y1 + bh / 2 - 1), value, fill=fg, font=f, anchor="mm")
            return x1, y1, x1 + bw, y1 + bh

        def outcomes(x, y):
            # Draw the paired outcomes to scale, including ties, without a raster asset.
            start = -90
            total = len(rows)
            for key, color in (("win", pos_fg), ("tie", "#fafbff"), ("loss", neg_fg)):
                end = start + 360 * paired[key] / total
                if end > start:
                    d.arc((x - 122, y - 122, x + 122, y + 122), start, end, fill=color, width=32)
                start = end
            text(x, y - 28, str(total), 62, navy, limit=138, anchor="mm")
            text(x, y + 36, "配对题目", 24, navy, limit=146, anchor="mm")

        # --- Section 1: Header ---
        for x, y in [(margin + 4, 52), (margin + 22, 44), (margin + 40, 52)]:
            d.rounded_rectangle((x, y, x + 12, 82), 3, "#d28b00")
        d.polygon([(margin, 72), (margin + 56, 72), (margin + 49, 110), (margin + 7, 110)], navy)
        text(margin + 74, 54, "薯大师", 44)
        pill(width - margin, 56, f"{title} · {len(rows)} 题", amber_fg, sand, size=28, pad_x=22, pad_y=9, anchor="rt")
        d.line((margin, 140, width - margin, 140), "#e6c44e", 2)

        # --- Section 2: Model & Hero Verdict ---
        outcomes(width - margin - 149, hero_verdict_y + 133)
        for i, line in enumerate(model_lines):
            text(margin, hero_y + 62 * i, line, 48, limit=860)
        meta = " · ".join(filter(None, (client, f"推理强度 {label['effort'].upper()}" if label.get("effort") else "")))
        text(margin, hero_y + model_h + 6, meta, 28, muted, limit=600)
        if skill:
            pill(margin, hero_y + model_h + 48, "指定 Skill", amber_fg, sand, size=22, pad_x=14, pad_y=5)

        delta_color = {"up": pos_fg, "down": neg_fg, "tie": navy}[direction(diff)]
        text(margin, hero_verdict_y, "开启 Skill 后的连续分变化", 32, muted)
        text(margin - 6, hero_verdict_y + 44, delta, 152, delta_color, "msyhbd", 620)

        px = margin
        py = hero_verdict_y + 244
        for label_txt, fg, bg in [
            (f"{paired['win']} 题上升", pos_fg if paired["win"] else muted, pos_bg if paired["win"] else neu_bg),
            (f"{paired['tie']} 题持平", muted, neu_bg),
            (f"{paired['loss']} 题下降", neg_fg if paired["loss"] else muted, neg_bg if paired["loss"] else neu_bg),
        ]:
            _, _, x2, _ = pill(px, py, label_txt, fg, bg, size=26, pad_x=18, pad_y=7)
            px = x2 + 14

        # Comparison bars and actual usage
        d.rounded_rectangle((margin, navy_y, width - margin, navy_y + navy_h), 24, fill=navy)
        bar_x1, bar_x2 = margin + 178, width - margin - 210
        bar_w = bar_x2 - bar_x1
        for idx, (arm, arm_label, fill_col, num_col) in enumerate([
            ("off", "关闭 Skill", slate, "#ffffff"),
            ("on", "开启 Skill", gold, gold),
        ]):
            ry = navy_y + 58 + idx * 96
            val = m[arm]["continuous"]
            pct = max(0.0, min(1.0, val / 100.0))
            text(margin + 36, ry + 12, arm_label, 28, pale)
            d.rounded_rectangle((bar_x1, ry + 16, bar_x2, ry + 42), 13, fill=navy_track)
            if pct > 0:
                fw = max(1, int(bar_w * pct))
                d.rounded_rectangle((bar_x1, ry + 16, bar_x1 + fw, ry + 42), min(13, fw // 2), fill=fill_col)
            text(width - margin - 36, ry - 4, f"{val:.2f}", 50, num_col, "msyhbd", 180, "rt")

        d.line((margin + 36, navy_y + 248, width - margin - 36, navy_y + 248), navy_line, 2)

        def fmt_tok(val):
            return f"{val:,}" if val is not None else "—"

        off_tot, on_tot = m["off"].get("total"), m["on"].get("total")
        tok_delta = f" ({percent_change(off_tot, on_tot)})"
        text(margin + 36, navy_y + 278, f"总 Token{tok_delta}", 25, pale)
        text(margin + 36, navy_y + 320, f"{fmt_tok(off_tot)} → {fmt_tok(on_tot)}", 30, "#ffffff", "msyhbd", 490)

        right_col = margin + 540
        d.line((right_col - 26, navy_y + 278, right_col - 26, navy_y + 368), navy_line, 2)
        text(right_col, navy_y + 278, "累计作答时间", 25, pale)
        text(
            right_col,
            navy_y + 320,
            f"{duration(m['off'].get('seconds'))}  →  {duration(m['on'].get('seconds'))}",
            30,
            "#ffffff",
            limit=width - margin - 36 - right_col,
        )

        # --- Section 4: White Card for Skill Records ---
        d.rounded_rectangle(
            (margin, card_y, width - margin, card_y + card_h),
            24,
            fill=card_bg,
            outline=card_line,
            width=2,
        )
        text(margin + 36, card_y + 34, "Skill 读取或激活记录", 36, navy)
        pill(
            width - margin - 36,
            card_y + 32,
            f"{recorded} / {len(rows)} 题",
            pos_fg if recorded else muted,
            pos_bg if recorded else neu_bg,
            size=26,
            pad_x=18,
            pad_y=7,
            anchor="rt",
        )
        text(margin + 36, card_y + 92, mode, 27, muted, limit=inner - 72)
        d.line((margin + 36, card_y + 138, width - margin - 36, card_y + 138), "#eee6d8", 2)

        y = card_y + 158
        if not records:
            text(margin + 36, y + 12, "本轮未检测到 Skill 读取或注入记录", 30, muted)
        else:
            total_tasks = max(1, len(rows))
            for parts, count in records:
                text(width - margin - 36, y + 2, f"{count} 题", 28, muted, anchor="rt")
                for part in parts:
                    text(margin + 36, y, part, 30, amber_fg if (skill and part.startswith("指定 · ")) else navy)
                    y += 42
                # Sleek frequency mini-bar
                mx1, mx2 = margin + 36, width - margin - 36
                mw = mx2 - mx1
                d.rounded_rectangle((mx1, y + 4, mx2, y + 12), 4, fill=sand)
                if count > 0:
                    fw = max(1, int(mw * min(1.0, count / total_tasks)))
                    d.rounded_rectangle((mx1, y + 4, mx1 + fw, y + 12), min(4, fw // 2), fill="#e9ac07")
                y += 34

        # --- Section 5: Footer ---
        text(margin, footer_y, "同轮配对，两组每题各答一次 · 分差按未舍入成绩计算，显示保留两位小数。", 25, muted)
        text(margin, footer_y + 42, "分差反映整套配置在本次试卷上的表现，不可直接归因于单个 Skill。", 25, muted)

        with atomic_path(Path(out)) as tmp:
            im.save(tmp, format="PNG", compress_level=6)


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
