"""Render a local, portable PNG from a report or a return archive."""

import json
import sys
import zipfile
from contextlib import closing
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import papers
import platform_utils
from local_io import atomic_path
from report_values import (
    delta_label,
    direction,
    duration,
    on_evidence,
    percent_change,
    token_label,
)

DEEP, INK, ACCENT = "#073e46", "#122f36", "#006c68"
GOLD, MINT, CORAL = "#ffcf54", "#87edcf", "#ffa98e"
PAPER, WASH, RULE, MUTED = "#ffffff", "#f3f7f6", "#dce6e4", "#4b6468"


def _harbour(image):
    """Draw the mark and lighthouse at double resolution, independent of report
    length."""
    with closing(Image.new("RGB", (2160, 960), DEEP)) as sky:
        art = ImageDraw.Draw(sky)

        def polygon(color, *points):
            art.polygon([(x * 2, y * 2) for x, y in points], color)

        def circle(x, y, radius, color):
            art.ellipse(((x - radius) * 2, (y - radius) * 2,
                         (x + radius) * 2, (y + radius) * 2), color)

        for x, y in ((59, 45), (76, 36), (93, 42)):
            art.rounded_rectangle((x * 2, y * 2, x * 2 + 22, 142), 5, GOLD)
        polygon(PAPER, (54, 62), (109, 62), (102, 99), (61, 99))
        polygon(DEEP, (60, 67), (103, 67), (98, 94), (65, 94))
        art.arc((141, 126, 185, 175), 30, 150, GOLD, width=7)

        # Beacon, moon and a distant sailing boat.
        circle(900, 287, 133, "#114e54")
        circle(900, 287, 112, "#205e60")
        circle(900, 287, 88, GOLD)
        polygon("#305e61", (849, 240), (620, 287), (620, 193))
        polygon("#658377", (849, 240), (718, 267), (718, 213))
        polygon("#bdb568", (849, 240), (787, 253), (787, 227))
        for x, y, r in ((695, 173, 6), (771, 198, 4), (1007, 171, 5), (1026, 238, 4)):
            polygon(MINT, (x, y - r), (x + 2, y - 2), (x + r, y), (x + 2, y + 2),
                    (x, y + r), (x - 2, y + 2), (x - r, y), (x - 2, y - 2))
        polygon("#1d6467", (750, 373), (973, 319), (1014, 335), (1080, 298),
                (1080, 388), (736, 388))
        polygon("#2c8985", (630, 355), (1080, 355), (1080, 480), (754, 444))
        polygon("#a3dfca", (754, 349), (727, 349), (754, 307))
        polygon(PAPER, (760, 349), (778, 349), (760, 318))
        polygon("#132f3b", (719, 355), (784, 355), (773, 366), (730, 366))
        # Striped tower and lantern room.
        polygon(INK, (837, 256), (837, 227), (858, 205), (879, 227), (879, 256))
        art.rectangle((1686, 461, 1744, 497), "#fff2b6")
        art.rectangle((1711, 461, 1718, 497), DEEP)
        for offset in (0, 34, 68):
            left, right = 838 - offset // 6, 878 + offset // 6
            polygon(PAPER if offset != 34 else "#ed7859",
                    (left, 255 + offset), (right, 255 + offset),
                    (right + 6, 290 + offset), (left - 6, 290 + offset))
        art.rounded_rectangle((1652, 504, 1780, 520), 5, INK)
        art.rounded_rectangle((1702, 656, 1730, 714), 12, INK)
        polygon("#0b343c", (778, 389), (812, 350), (876, 348), (905, 331),
                (945, 340), (976, 371), (1010, 397), (858, 407))
        polygon("#14636a", (690, 389), (797, 376), (945, 402), (1080, 370),
                (1080, 480), (798, 480))
        polygon(DEEP, (616, 348), (690, 401), (802, 431), (985, 410),
                (1080, 445), (1080, 480), (616, 480))
        for x, y, w in ((687, 367, 32), (735, 375, 26), (918, 416, 38),
                        (989, 392, 54), (1048, 366, 32), (1024, 410, 26)):
            art.rounded_rectangle((2 * x, 2 * y, 2 * (x + w), 2 * y + 6), 3, MINT)
        image.paste(sky.resize((1080, 480), Image.Resampling.LANCZOS))


WIDTH, MARGIN = 1080, 56
END = WIDTH - MARGIN
INNER = END - MARGIN
LINE_H, ROW_GAP = 46, 52
FOOTER_HEIGHT = 158


def _font_loader():
    """Use the same faces for measuring and painting, cached for one card."""
    fonts = {bold: platform_utils.find_cjk_font(bold=bold) for bold in (True, False)}

    @lru_cache(maxsize=48)
    def font(size, bold=True):
        path = fonts[bold]
        if path is not None:
            return ImageFont.truetype(str(path), size)
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()

    return font


def _wrap(value, size, font, limit=INNER, bold=True):
    """Wrap long IDs at punctuation where possible, keeping all characters."""
    face = font(size, bold)
    value = " ".join(value.splitlines())
    while value:
        cut = max(1, min(len(value), limit // max(1, size // 5)))
        while cut > 1 and face.getlength(value[:cut]) > limit:
            cut -= 1
        if cut < len(value):
            split = max(value.rfind(char, 0, cut) for char in "-_/ .") + 1
            if split and split >= cut // 2:
                cut = split
        yield value[:cut]
        value = value[cut:]


@dataclass(frozen=True)
class _Layout:
    target_lines: list[str]
    meta_lines: list[str]
    mode: str
    records: list[tuple[list[str], int]]

    @property
    def table_y(self):
        return 504 + 48 * len(self.target_lines) + 46 * len(self.meta_lines)

    @property
    def usage_y(self):
        return self.table_y + 407

    @property
    def records_y(self):
        return self.usage_y + 146

    @property
    def list_y(self):
        return self.records_y + 138

    @property
    def footer_y(self):
        if not self.records:
            return self.list_y + 80
        return self.list_y + sum(
            LINE_H * len(parts) + ROW_GAP for parts, _ in self.records
        )


def _metadata(agent, label):
    client = platform_utils.BENCHMARK_CLIENTS.get(agent, agent)
    model = label["model"].replace("gpt-", "GPT-").replace("-astra", " Astra")
    effort = f"推理强度 {label['effort']}" if label.get("effort") else ""
    return "  /  ".join(filter(None, (client, model, effort)))


def _layout(meta, skill, evidence, font):
    """Measure variable-length sections before allocating the canvas."""
    meta_lines = list(_wrap(meta, 31, font, bold=False))
    target_lines = list(_wrap(f"指定 Skill    {skill}", 34, font)) if skill else []
    used = evidence.counts
    mode = "由模型自主选择 Skill"
    ordered = sorted(used, key=lambda n: (-used[n], n))
    targets = skill.split(",") if skill else []
    if skill:
        mode = "整卷指定同一项 Skill" if len(targets) == 1 else "整卷限定同一组 Skill"
        if not evidence.for_target(skill):
            mode = "未检测到指定项的读取或注入记录"
        ordered = targets + [name for name in ordered if name not in targets]
    if used.total() > evidence.recorded:
        mode += "，同一题可记录多项 Skill"
    records = []
    for name in ordered:
        label = ("指定   " if name in targets else "") + name
        records.append((list(_wrap(label, 33, font, INNER - 230)), used[name]))
    return _Layout(target_lines, meta_lines, mode, records)


class _Card:
    def __init__(self, image, font):
        self.pen = ImageDraw.Draw(image)
        self.font = font

    def text(
        self, x, y, value, size, color=INK, *, limit=INNER, right=False, bold=True
    ):
        face = self.font(size, bold)
        while size > 18 and face.getlength(value) > limit:
            size -= 1
            face = self.font(size, bold)
        anchor = "rt" if right else "lt"
        self.pen.text((x, y), value, fill=color, font=face, anchor=anchor)

    def bar(self, x, y, length, fraction, color, h=14):
        self.pen.rounded_rectangle((x, y, x + length, y + h), h // 2, RULE)
        if fraction > 0:
            fill = max(1, round(length * min(fraction, 1)))
            self.pen.rounded_rectangle(
                (x, y, x + fill, y + h), min(h, fill) // 2, color
            )

    def header(self, title, count, paired):
        diff = paired["delta"]
        delta = delta_label(diff)
        self.text(125, 47, "薯大师", 42, PAPER)
        self.pen.line((279, 53, 279, 89), "#4c757b", 2)
        self.text(304, 55, "配对跑分", 31, "#c5e8e5")
        self.text(
            END, 55, f"{title}   /   {count} 题", 31, PAPER, right=True, limit=558
        )
        self.pen.line((MARGIN, 129, END, 129), "#346269", 2)
        self.text(MARGIN, 180, "开启 Skill 后的平均分差", 37, PAPER)
        tone = {"up": GOLD, "down": CORAL, "tie": PAPER}[direction(diff)]
        self.text(MARGIN - 6, 250, delta, 140, tone, limit=546)
        x = start = MARGIN
        n = 0
        for key, word, color in (
            ("win", "上升", MINT),
            ("tie", "持平", "#ccdfdf"),
            ("loss", "下降", CORAL),
        ):
            self.pen.ellipse((x, 406, x + 17, 423), color)
            self.text(x + 30, 400, f"{paired[key]} 题{word}", 30, PAPER, limit=163)
            x += 206
            n += paired[key]
            stop = MARGIN + round(556 * n / count)
            if stop > start:
                self.pen.rectangle((start, 450, stop - 1, 458), color)
            start = stop

    def metadata(self, layout):
        # Let long model and Skill names grow downwards, away from the artwork.
        self.pen.rectangle((0, 480, WIDTH, layout.table_y), DEEP)
        y = 484
        for line in layout.target_lines:
            self.text(MARGIN, y, line, 34, MINT)
            y += 48
        for line in layout.meta_lines:
            self.text(MARGIN, y, line, 31, "#c5e8e5", bold=False)
            y += 46

    def comparison(self, y, m):
        self.text(MARGIN, y + 48, "同卷对照", 38)
        self.text(
            END,
            y + 56,
            "逐题等权连续分，满分 100 分",
            29,
            MUTED,
            right=True,
            bold=False,
        )
        self.text(MARGIN, y + 130, "Skill", 29, MUTED)
        self.text(442, y + 130, "平均分", 29, MUTED, right=True)
        self.text(755, y + 130, "总 Token", 29, MUTED, right=True)
        self.text(END, y + 130, "累计作答时间", 29, MUTED, right=True)
        self.pen.line((MARGIN, y + 183, END, y + 183), RULE, 2)
        for i, (arm, name, color) in enumerate(
            (("off", "关闭", MUTED), ("on", "开启", ACCENT))
        ):
            top = y + 211 + 95 * i
            score = m[arm]["continuous"]
            tokens = m[arm].get("total")
            self.text(MARGIN, top + 6, name, 35, color)
            self.text(442, top - 6, f"{score:.2f}", 46, color, right=True)
            self.bar(208, top + 51, 234, score / 100, color)
            self.text(755, top + 5, token_label(tokens), 36, INK, limit=278, right=True)
            self.text(
                END,
                top + 5,
                duration(m[arm].get("seconds")),
                36,
                INK,
                limit=235,
                right=True,
            )

    def usage(self, y, m):
        off_total, on_total = m["off"].get("total"), m["on"].get("total")
        self.pen.rectangle((0, y, WIDTH, y + 86), WASH)
        self.text(
            MARGIN,
            y + 25,
            f"总 Token 变化   {percent_change(off_total, on_total)}",
            31,
            ACCENT,
            limit=540,
        )
        self.text(END, y + 27, "开启组相对关闭组", 29, MUTED, right=True, bold=False)

    def skills(self, layout, skill, recorded, size):
        y = layout.records_y
        self.text(
            MARGIN, y, "指定项读取或激活记录" if skill else "Skill 读取或激活记录", 38
        )
        self.text(END, y, f"{recorded} / {size} 题", 38, ACCENT, right=True)
        self.text(MARGIN, y + 62, layout.mode, 30, MUTED, bold=False)
        y = layout.list_y
        if not layout.records:
            self.text(MARGIN, y, "本轮未检测到 Skill 读取或注入记录", 33, MUTED)
        for parts, count in layout.records:
            for part in parts:
                self.text(MARGIN, y, part, 33)
                y += LINE_H
            self.text(END, y - LINE_H, f"{count} 题", 31, ACCENT, right=True)
            self.bar(MARGIN, y + 7, INNER, count / size, ACCENT, h=12)
            y += ROW_GAP

    def footer(self, y):
        self.pen.rectangle((0, y, WIDTH, y + FOOTER_HEIGHT), WASH)
        self.text(
            MARGIN,
            y + 33,
            "每组每题各答一次，分差按未舍入的成绩计算，显示两位小数。",
            29,
            MUTED,
            bold=False,
        )
        self.text(
            MARGIN,
            y + 83,
            "分差反映本轮整套配置的表现，不能直接归因于单个 Skill。",
            29,
            MUTED,
            bold=False,
        )


def draw(data, out):
    rows = data["rows"]
    profile = data["selection"].get("profile", "pro")
    if (
        data["selection"] != papers.read(profile)
        or [r["task"] for r in rows] != data["selection"]["chosen"]
    ):
        raise ValueError("Mismatched form")
    summary = data["summary"]
    skill = data.get("skill")
    evidence = on_evidence(rows)
    meta = _metadata(data.get("agent", ""), rows[0]["on"])
    font = _font_loader()
    layout = _layout(meta, skill, evidence, font)
    height = layout.footer_y + FOOTER_HEIGHT
    with closing(Image.new("RGB", (WIDTH, height), PAPER)) as image:
        _harbour(image)
        card = _Card(image, font)
        card.header(papers.title(profile), len(rows), summary["continuous"])
        card.metadata(layout)
        card.comparison(layout.table_y, summary)
        card.usage(layout.usage_y, summary)
        card.skills(layout, skill, evidence.for_target(skill), len(rows))
        card.footer(layout.footer_y)
        with atomic_path(Path(out)) as tmp:
            image.save(tmp, format="PNG", compress_level=6)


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
