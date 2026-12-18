"""Trusted grading code appended to the pinned field-video verifier by official.py."""

import json
import re
import subprocess
from difflib import SequenceMatcher
from pathlib import Path
from fractions import Fraction

import numpy as np
from scipy.signal import fftconvolve

RATE = 8000
OUT = Path("edit.mp4")
SRC = Path(SOURCE_DIR)  # noqa: F821 — bound by field_bundle
REF = json.loads(Path(__file__).with_name("rubric.json").read_bytes())


def unit(x):
    return np.clip(x, 0, 1)


def run(*args):
    return subprocess.check_output(args, stderr=subprocess.PIPE, timeout=60)


def decode(path, *flags):
    return run(
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-protocol_whitelist",
        "file,pipe",
        "-threads",
        "2",
        "-i",
        path,
        "-t",
        "60",
        *flags,
        "-",
    )


def audio(path):
    return np.frombuffer(
        decode(path, "-vn", "-ar", str(RATE), "-ac", "1", "-f", "f32le"), "<f4"
    ).astype(float)


def frames(path, fps=5, width=80):
    data = decode(
        path,
        "-an",
        "-vf",
        f"fps={fps},scale={width}:{width * 9 // 16}:flags=area",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
    )
    return np.frombuffer(data, np.uint8).reshape(-1, width * 9 // 16, width, 3)


def fit(x, n):
    return np.pad(x[:n], [(0, max(n - len(x), 0))] + [(0, 0)] * (x.ndim - 1))


def similarity(a, b):
    diff = np.abs(a.astype(np.float32) - b).mean(axis=(1, 2, 3))
    return unit(1 - np.maximum(diff - 1.5, 0) / 23)


def corr(a, b):
    return float(
        unit((a * b).sum() / max(1e-12, np.sqrt((a * a).sum() * (b * b).sum())))
    )


def peak(track, clip):
    # Find a source utterance even when preceding pauses have been removed.
    if len(track) < len(clip):
        return 0, 0
    dot = fftconvolve(track, clip[::-1], mode="valid")
    power = np.r_[0, (track**2).cumsum()]
    norm = np.sqrt(
        np.maximum(1e-9, (power[len(clip) :] - power[: -len(clip)]) * (clip**2).sum())
    )
    i = int(np.argmax(dot / norm))
    return float(unit((dot[i] / norm[i] - 0.1) / 0.88)), i / RATE


def rough(sound, video):
    path = SRC / "takes.mp4"
    raw, film = audio(path), frames(path)
    keep = REF["keep"]
    matches, pictures, waste = [], [], 0
    length = 0
    for j, (a, b, _) in enumerate(REF["takes"]):
        hit, t = peak(sound, raw[round(a * RATE) : round(b * RATE)])
        if j not in keep:
            waste += hit * (b - a)
            continue
        length += b - a
        ix = np.arange(round((a + 0.15) * 5), round((b - 0.15) * 5))
        dest = ix + round((t - a) * 5)
        valid = (dest >= 0) & (dest < len(video))
        pictures.append(
            hit * similarity(film[ix[valid]], video[dest[valid]]).sum() / len(ix)
        )
        matches.append((t, b - a, hit))
    retained = np.mean([h for _, _, h in matches])
    gaps = [y[0] - x[0] - x[1] for x, y in zip(matches, matches[1:])]
    natural = np.mean(
        [unit(1 - max(0.10 - g, 0) / 0.20 - max(g - 0.55, 0) / 0.80) for g in gaps]
    )
    duration = len(sound) / RATE
    clean = unit(1 - waste / length - max(0, duration - length - 4) / length)
    return {
        "原声完整度": retained,
        "音画对应": np.mean(pictures),
        "废片清除": clean,
        "衔接节奏": natural,
    }, retained * (0.15 + 0.25 * np.mean(pictures) + 0.40 * clean + 0.20 * natural) * (
        0.4 + 0.6 * clean
    )


def story(sound, video):
    narration = audio(SRC / "narration.wav")
    cuts = REF["cuts"]
    count = round(cuts[-1] / 4)
    sample = fit(video, count)
    # Use the actual source panels as exemplars. Transition points need not be exact.
    refs = [frames(SRC / f"cam{i}.mp4", fps=1)[0] for i in range(9)]
    sim = np.stack([similarity(sample, ref) for ref in refs], axis=1)
    chosen = sim.argmax(axis=1)
    order = REF["order"]
    times = np.arange(count) * 4 + 2
    windows = [(a <= times) & (times < b) for a, b in zip(cuts, cuts[1:])]
    aligned = np.mean([sim[w, i].mean() for w, i in zip(windows, order)])
    coverage = np.mean(
        [
            unit(sim[chosen == i, i].sum() / max(1, w.sum() * 0.85))
            for w, i in zip(windows, order)
        ]
    )
    flow = unit(
        1
        - abs(len(video) - count) / count
        - max(0, np.count_nonzero(np.diff(chosen)) - 6) / 12
    )
    voice = corr(narration, align_audio(narration, sound))
    return {
        "步骤覆盖": coverage,
        "声画时序": aligned,
        "旁白保留": voice,
        "镜头连贯": flow,
    }, (0.5 * aligned + 0.25 * coverage + 0.15 * voice + 0.10 * flow) * np.sqrt(
        voice * coverage
    )


def subtitles(text):
    def clean(s):
        return re.sub(r"\W", "", s)

    def timecode(t):
        h, m, s, ms = map(int, re.split(r"[:,]", t))
        return h * 3600 + m * 60 + s + ms / 1000

    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "").strip()):
        lines = block.splitlines()
        if len(lines) < 3:
            continue
        a, b = map(timecode, lines[1].split(" --> "))
        content = [clean(re.sub(r"<[^>]*>", "", s)) for s in lines[2:]]
        if b > a and any(content):
            cues.append((a, b, content))
    if not cues:
        return 0, 0, 0
    expected = [(a, b, c) for a, b, line in REF["lines"] for c in clean(line)]
    actual = [(a, b, c) for a, b, lines in cues for c in "".join(lines)]
    match = SequenceMatcher(
        None,
        "".join(x[2] for x in expected),
        "".join(x[2] for x in actual),
        autojunk=False,
    )
    timing = 0
    for i, j, n in match.get_matching_blocks():
        for k in range(n):
            a, b, _ = expected[i + k]
            x, y, _ = actual[j + k]
            timing += max(0, min(b, y) - max(a, x)) / max(b - a, y - x)
    readability = []
    end = 0
    for a, b, lines in cues:
        n = sum(map(len, lines))
        readability.append(
            min(
                1,
                (b - a) / 0.8,
                6 / (b - a),
                16 / max(map(len, lines)),
                2 / len(lines),
                7 * (b - a) / n,
            )
            * unit(1 - max(0, end - a) / (b - a))
        )
        end = max(end, b)
    return match.ratio(), timing / len(expected), np.mean(readability)


def align_audio(reference, sound):
    # Permit small encoder delays. A large offset remains a sync error.
    lag = RATE // 25
    padded = np.pad(fit(sound, len(reference)), lag)
    start = int(np.argmax(fftconvolve(padded, reference[::-1], mode="valid")))
    return padded[start : start + len(reference)]


def captions(sound, video, tracks):
    path = SRC / "guide.mp4"
    raw, film = audio(path), frames(path)
    same = similarity(film, fit(video, len(film))).mean() * corr(
        raw, align_audio(raw, sound)
    )
    subs = [s for s in tracks if s["codec_type"] == "subtitle"]
    text = (
        decode(OUT, "-map", "0:s:0", "-f", "srt").decode("utf8", "replace")
        if len(subs) == 1
        else ""
    )
    words, timing, readable = subtitles(text)
    return {
        "文案准确": words,
        "逐字时间重叠": timing,
        "可读性": readable,
        "原片保留": same,
    }, (0.40 * words + 0.45 * timing + 0.15 * readable) * same * words


def mix(sound, video):
    path = SRC / "guide.mp4"
    film = frames(path)
    music = audio(SRC / "theme.wav")
    voice = fit(audio(path), len(music))
    y = align_audio(voice, sound)
    # Estimate each stem separately in short windows, allowing independent gains.
    level, bed, space, purity, tail = [], [], [], [], []
    width = RATE // 5
    for i in range(0, len(y) - width + 1, width):
        sl = slice(i, i + width)
        v, m, o = voice[sl], music[sl], y[sl]
        basis = np.column_stack((v, m))
        gv, gm = np.linalg.lstsq(basis, o, rcond=None)[0]
        purity.append(corr(o, basis @ [max(gv, 0), max(gm, 0)]))
        rms = np.sqrt(np.mean(v * v))
        if rms > 0.014:
            level.append(unit(1 - abs(gv - 1) / 0.75))
            # Broad range, rather than requiring one specific gain curve.
            ratio = max(0, gm) * np.sqrt(np.mean(m * m)) / max(0.01, gv * 0.08)
            bed.append(min(1, ratio / 0.12, 0.38 / max(0.001, ratio)))
        elif rms < 0.003 and i < len(y) - RATE:
            space.append(min(1, max(0, gm) / 0.34, 0.86 / max(0.001, gm)))
        if i >= len(y) - RATE:
            tail.append(max(0, gm))
    fade = unit(
        1 - np.mean(abs(np.asarray(tail) - np.linspace(0.35, 0.04, len(tail)))) / 0.35
    )
    picture = similarity(film, fit(video, len(film))).mean()
    clean = np.mean(purity) * unit(1 - 100 * np.mean(abs(y) > 0.995))
    v, b, g = map(np.mean, (level, bed, space))
    return {
        "人声保真": v,
        "讲话时平衡": b,
        "空隙配乐": g,
        "收尾": fade,
        "信号纯净": clean,
        "原画": picture,
    }, (
        0.30 * v + 0.30 * b + 0.18 * g + 0.10 * fade + 0.12 * clean
    ) * picture * np.sqrt(v * (0.25 + 0.75 * b))


def privacy(sound):
    path = SRC / "demo.mp4"
    raw = audio(path)
    voice = corr(raw, align_audio(raw, sound))

    # Evaluate all frames at native resolution, in grayscale.
    def gray(p):
        data = decode(p, "-vf", "fps=20,scale=640:360,format=gray", "-f", "rawvideo")
        return np.frombuffer(data, np.uint8).reshape(-1, 360, 640)

    src = gray(path)
    out = gray(OUT)
    protection = [[], []]
    preservation = []
    for i, rects in enumerate(REF["boxes"]):
        if i >= len(out):
            for j in range(len(rects)):
                protection[j].append(0)
            preservation.append(0)
            continue
        x = src[i].astype(np.float32)
        y = out[i].astype(np.float32)
        diff = abs(x - y)
        for j, (left, top, w, h) in enumerate(rects):
            box = np.s_[top : top + h, left : left + w]
            # Inspect the worst residual text patch, including inverse contrast.
            exposure = []
            for offset in range(0, w - 20, 12):
                a = x[box][:, offset : offset + 24]
                b = y[box][:, offset : offset + 24]
                if a.std() < 20:
                    continue
                exposure.append(
                    abs(((a - a.mean()) * (b - b.mean())).mean()) / max(1, a.var())
                )
            protection[j].append(unit(1 - max(exposure) / 0.60))
            diff[max(0, top - 5) : top + h + 5, max(0, left - 5) : left + w + 5] = 0
        preservation.append(unit(1 - np.mean(unit((diff - 4) / 30)) * 6))
    phone, code = [np.mean(x) if x else 0 for x in protection]
    safe = min(phone, code)
    worst = min((min(x) if x else 0) for x in protection)
    intact = np.mean(preservation)
    return {
        "手机号遮挡": phone,
        "核销码遮挡": code,
        "最弱帧": worst,
        "非敏感区保留": intact,
        "原声": voice,
    }, (0.4 * safe + 0.15 * (phone + code) + 0.3 * worst) * intact * voice


def measure():
    info = json.loads(
        run(
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file,pipe",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            OUT,
        )
    )
    tracks = info["streams"]
    videos = [s for s in tracks if s["codec_type"] == "video"]
    audios = [s for s in tracks if s["codec_type"] == "audio"]
    if len(videos) != 1 or len(audios) != 1:
        return {}, 0
    v, a = videos[0], audios[0]
    try:
        duration = float(info["format"]["duration"])
        rate = Fraction(v["avg_frame_rate"])
        if max(abs(float(s.get("start_time", 0))) for s in (a, v)) > 0.08:
            return {}, 0
        if not all(0 < float(s["duration"]) <= 60 for s in (a, v)):
            return {}, 0
    except (KeyError, ValueError, ZeroDivisionError):
        return {}, 0
    if not (
        0 < duration <= 60
        and v["codec_name"] == "h264"
        and a["codec_name"] == "aac"
        and (v["width"], v["height"]) == (640, 360)
        and rate == 20
        and "mp4" in info["format"]["format_name"].split(",")
    ):
        return {}, 0
    sound = audio(OUT)
    video = frames(OUT)
    if not len(video) or not len(sound):
        return {}, 0
    if TASK == "field-rough":
        return rough(sound, video)
    if TASK == "field-story":
        metrics, score = story(sound, video)
    elif TASK == "field-mix":
        metrics, score = mix(sound, video)
    elif TASK == "field-captions":
        metrics, score = captions(sound, video, tracks)
    elif TASK == "field-privacy":
        metrics, score = privacy(sound)
    else:
        raise ValueError(TASK)
    target = (
        REF["cuts"][-1] / 20
        if TASK == "field-story"
        else len(frames(SRC / ("demo.mp4" if TASK == "field-privacy" else "guide.mp4")))
        / 5
    )
    sync = unit(
        1 - max(0, max(abs(float(t["duration"]) - target) for t in (a, v)) - 0.08) / 1.5
    )
    metrics["时长保留"] = sync
    return metrics, score * sync


def test_delivery(record_property):
    metrics, score = {}, 0
    if OUT.is_file():
        try:
            metrics, score = measure()
        except subprocess.CalledProcessError as exc:
            if OUT not in exc.cmd:
                raise
    result = {
        "metrics": {k: round(float(v) * 100, 4) for k, v in metrics.items()},
        "points": round(float(unit(score)) * 100, 6),
    }
    record_property("field", json.dumps(result, allow_nan=False))
    assert metrics, "Missing or invalid deliverable"
