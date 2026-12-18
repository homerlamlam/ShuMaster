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
    used = Counter(n for r in rows for n in names(r["on"]))
    diff = m["continuous"]["delta"]
    W = 1080

    @lru_cache(None)
    def font(f, s):
        return ImageFont.truetype(
            str(
                Path(os.getenv("WINDIR", "C:/Windows"))
                / "Fonts"
                / (f + (".ttc" if f.startswith("msyh") else ".ttf"))
            ),
            s,
        )

    navy = "#071d50"
    gold = "#ffbf12"
    paper = "#fcf4e8"
    groups = []
    for n in sorted(used, key=lambda n: (-used[n], n)):
        for i, group in enumerate(groups):
            if font("segoeuib", 39).getlength(group + "  /  " + n) <= 936:
                groups[i] += "  /  " + n
                break
        else:
            groups.append(n)
    H = max(1350, 1114 + len(groups) * 66)
    im = Image.new("RGB", (W, H), paper)
    d = ImageDraw.Draw(im)

    def text(x, y, t, s, c, f="segoeuib", limit=948, anchor="lt"):
        while font(f, s).getlength(t) > limit and s > 11:
            s -= 1
        d.text((x, y), t, fill=c, font=font(f, s), anchor=anchor)

    def slash(x, y, w, h, offset, color):
        d.polygon(
            [(x, y + h), (x + offset, y), (x + offset + w, y), (x + w, y + h)], color
        )

    d.polygon([(0, 0), (W, 0), (W, 760), (0, 842)], navy)
    for j in range(3):
        slash(68 + j * 26, 66, 18, 50, 20, gold)
    text(180, 65, "薯大师", 50, paper, "msyhbd")
    client = data.get("agent", "")
    if client:
        text(
            360,
            79,
            {
                "agy": "Antigravity",
                "claude": "Claude Code",
                "gemini": "Gemini CLI",
                "codex": "Codex",
            }.get(client, client),
            33,
            paper,
            "segoeuib",
            323,
        )
    # Swept stripes point toward the performance figure.
    for j, c in enumerate(("#12326b", "#194382", gold)):
        slash(729 + j * 111, -5, 80, 125, 110, c)
    model = label["model"].replace("gpt-", "GPT-").replace("-astra", " Astra")
    effort = label["effort"].upper()
    badge = min(330, int(font("arialbi", 43).getlength(effort)) + 64)
    text(64, 200, model, 73, paper, "segoeuib", 913 - badge)
    slash(998 - badge, 193, badge, 75, 23, gold)
    text(1010 - badge / 2, 213, effort, 43, navy, "arialbi", badge - 35, "mt")
    t = f"{m['on']['continuous']:.2f}"
    text(524, 333, t, 358, gold, "arialbi", 936, "mt")
    delta = f"{diff:+.2f}" if abs(diff) >= 0.005 else "0.00"
    text(68, 660, "基准分", 42, "#cad9fc", "msyhbd")
    text(222, 651, f"{m['off']['continuous']:.2f}", 65, paper, "arialbi")
    text(
        996,
        632,
        delta,
        98,
        "#83f2c6" if diff >= 0.005 else "#ff9b80" if diff <= -0.005 else paper,
        "arialbi",
        415,
        "rt",
    )
    title = (papers.SPECIAL[profile]["title"] if profile in papers.SPECIAL else
             {"screen": "极速体检", "quick": "快速跑分", "pro": "专业测评"}[profile])
    tag = f"{title} · {len(rows)} 题"
    text(1005, 890, tag, 33, navy, "msyhbd", 420, "rt")
    text(72, 899, "SKILLS", 44, navy, "arialbi")
    if data.get("skill"):
        text(72, 939, "指定 " + data["skill"], 21, navy, "msyhbd", 890)
    d.line((254, 919, 624, 919), "#c7c4bd", 3)
    for i, t in enumerate(groups or ["未检测到调用"]):
        text(72, 978 + 66 * i, t, 39, navy, "segoeuib" if groups else "msyhbd", 936)
    banner = Image.open(Path(__file__).resolve().parents[1] / "just-fries.png")
    banner.thumbnail((339, 114), Image.Resampling.LANCZOS)
    im.paste(banner, (W - 58 - banner.width, H - 139))
    for j in range(3):
        slash(-40 + j * 66, H - 77, 45, 78, 65, [navy, "#174680", gold][j])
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
