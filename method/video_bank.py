"""Rebuild or audit the 27 synthetic video tasks. Run from the repository root."""

import argparse
import base64
import hashlib
import json
import shutil
import subprocess
import tempfile
import zlib
from pathlib import Path

import numpy as np
import video_checks

BASE = Path(__file__).resolve().parents[1]
OLD = ["video-silence-remover", "video-sequence", "video-reframe"]
LABELS = dict(
    zip(OLD, ["去片头和静音", "按脚本重排片段并同步音频", "横屏转竖屏与主体裁切"])
)
TASKS = {}


def add(key, label, brief, video="null", audio="anull", size=(320, 180), seconds=6):
    name = "video-" + key
    assert name not in TASKS
    LABELS[name] = label
    v = video if video.startswith("[") else "[0:v]" + video
    a = audio if audio.startswith("[") else "[0:a]" + audio
    TASKS[name] = (brief, v, a, size, seconds)


def cuts(spans, media):
    audio = media == "a"
    parts = []
    for i, (src, start, end) in enumerate(spans):
        parts.append(
            f"[{src}:{media}]{'atrim' if audio else 'trim'}=start={start}:end={end},"
            f"{'asetpts' if audio else 'setpts'}=PTS-STARTPTS[{media}{i}]"
        )
    return (
        ";".join(parts)
        + ";"
        + "".join(f"[{media}{i}]" for i in range(len(parts)))
        + (f"concat=n={len(parts)}:v={int(not audio)}:a={int(audio)}")
    )


switch = [(0, 0, 1.5), (1, 1.5, 3.25), (0, 3.25, 4.5), (1, 4.5, 6)]
add(
    "multicam",
    "双机位切换与主录音锁定",
    "Both cameras share timecode. Use camera A until 1.5s, B until 3.25s, A until 4.5s, then B. Keep A audio continuous throughout.",
    cuts(switch, "v"),
)
add(
    "duck",
    "对白闪避与双声道混音",
    "Mix A at gain 0.65 with B at gain 0.7. B is audible only in [1,2.5) and [4,5.5); during those intervals reduce A to gain 0.15. No automatic normalization.",
    audio="[0:a]asetnsamples=n=480,volume='if(between(t,1,2.499)+between(t,4,5.499),0.15,0.65)':eval=frame[bed];"
    "[1:a]asetnsamples=n=480,volume='if(between(t,1,2.499)+between(t,4,5.499),0.7,0)':eval=frame[voice];"
    "[bed][voice]amix=inputs=2:normalize=0",
)
add(
    "jump",
    "非整秒跳剪与音画对齐",
    "Keep these source intervals in order, for both tracks: [0.25,1.5), [2,3.75), [4.5,5.5). Join without gaps.",
    *[cuts([(0, 0.25, 1.5), (0, 2, 3.75), (0, 4.5, 5.5)], m) for m in "va"],
    seconds=4,
)
add(
    "pip",
    "画中画角落切换",
    "Overlay B resized to 128x72 on A at (8,8) for the first 3 seconds and (184,100) thereafter. Keep both cameras running at source time.",
    "[1:v]scale=128:72[small];[0:v][small]overlay=x='if(lt(t,3),8,184)':y='if(lt(t,3),8,100)'",
)
add(
    "channels",
    "分轨录音重组",
    "Build a stereo master with A right alone in output left at unity and B left alone in output right at gain 0.5.",
    audio="[0:a]pan=mono|c0=c1[l];[1:a]pan=mono|c0=0.5*c0[r];[l][r]join=inputs=2:channel_layout=stereo:map=0.0-FL|1.0-FR",
)
add(
    "pan",
    "关键帧横移与方形裁切",
    "Make a 180x180 crop, full height. For zero-based frame n, use left edge x=2*min(n,70,143-n). Do not resize.",
    "crop=180:180:'2*min(min(n,70),143-n)':0",
    size=(180, 180),
)
add(
    "dissolve",
    "交叉溶解与声音交叠",
    "Use [0,4) of A and [0,3) of B. Start B at output 3s. Dissolve linearly from A to B over that one second in YUV and apply a linear-amplitude audio crossfade over the same overlap.",
    "[0:v]trim=end=4,settb=AVTB[a];[1:v]trim=end=3,settb=AVTB[b];[a][b]xfade=transition=fade:duration=1:offset=3",
    "[0:a]atrim=end=4[a];[1:a]atrim=end=3[b];[a][b]acrossfade=d=1:c1=tri:c2=tri",
)
add(
    "freeze",
    "定帧插入与静音补位",
    "Insert one extra second after frame 47 (zero based) by repeating it 24 times. Insert silence at 2s for that second. Resume both tracks at source 2s, retaining the full original.",
    "[0:v]trim=end=2,tpad=stop=24:stop_mode=clone[p];[0:v]trim=start=2,setpts=PTS-STARTPTS[q];[p][q]concat=n=2:v=1:a=0",
    "[0:a]atrim=end=2,apad=pad_dur=1[p];[0:a]atrim=start=2,asetpts=PTS-STARTPTS[q];[p][q]concat=n=2:v=0:a=1",
    seconds=7,
)
add(
    "split",
    "左右分屏与独立声道",
    "Place the full A frame on the left and full B on the right without scaling. Route A left to left and B right to right.",
    "[0:v][1:v]hstack",
    "[0:a]pan=mono|c0=c0[l];[1:a]pan=mono|c0=c1[r];[l][r]join=inputs=2:channel_layout=stereo:map=0.0-FL|1.0-FR",
    (640, 180),
)
add(
    "jcut",
    "声音先入的 J 型剪辑",
    "Switch picture from A to B at 3.5s but switch the audio 0.75 seconds earlier. Use synchronized source clocks, no overlap.",
    cuts([(0, 0, 3.5), (1, 3.5, 6)], "v"),
    cuts([(0, 0, 2.75), (1, 2.75, 6)], "a"),
)
add(
    "reverse",
    "局部倒放与声音反转",
    "Reverse exactly [1,5) of A in both picture and sound. Keep the outer seconds in place.",
    *[
        ";".join(
            f"[0:{m}]{p}trim=start={s}:end={e},{p}setpts=PTS-STARTPTS{fx}[{m}{i}]"
            for i, (s, e, fx) in enumerate(
                [(0, 1, ""), (1, 5, "," + p + "reverse"), (5, 6, "")]
            )
        )
        + f";[{m}0][{m}1][{m}2]concat=n=3:v={v}:a={1 - v}"
        for m, p, v in [("v", "", 1), ("a", "a", 0)]
    ],
)
add(
    "speed",
    "变速抽帧与保调配音",
    "Compress the middle four seconds [1,5) to two seconds, retaining source frames 24,26,...,118. Keep the first and last seconds at normal speed. Preserve pitch while halving the duration of each middle tone.",
    "select='lt(n,24)+gte(n,120)+between(n,24,119)*not(mod(n,2))',setpts=N/(24*TB)",
    cuts(
        [(0, 0, 1), (0, 1, 1.5), (0, 2, 2.5), (0, 3, 3.5), (0, 4, 4.5), (0, 5, 6)], "a"
    ),
    seconds=4,
)
add(
    "redact",
    "移动遮挡与双区间消音",
    "Cover a 96x64 area with opaque black at y=52 on frames 24 through 119 inclusive. Its x starts at 16 and advances 2 pixels each frame. Mute both channels in [1,1.75) and [4.25,5).",
    "null[base];color=black:s=96x64:r=24:d=6[box];[base][box]overlay=x='16+2*(n-25)':y=52:enable='between(n,24,119)'",
    "asetnsamples=n=480,volume=0:enable='between(t,1,1.749)+between(t,4.25,4.999)'",
)
add(
    "wipe",
    "水平擦除与延后切声",
    "Reveal B from the left over synchronized A between 2 and 4s. At frame n replace the leftmost floor(320*(n-48)/48) pixels during the transition. Use all B from 4s. Switch audio at 4s.",
    "[0:v][1:v]blend=all_expr='if(lt(X,floor(W*(N-49)/48)),B,A)'",
    cuts([(0, 0, 4), (1, 4, 6)], "a"),
)
add(
    "mosaic",
    "四宫格与错时回放",
    "Tile four unscaled panels: top A then B, bottom horizontally mirrored A then B played in reverse. Use A audio.",
    "[0:v]split[a][c];[1:v]split[b][d];[c]hflip[e];[d]reverse[f];[a][b][e][f]xstack=inputs=4:layout=0_0|320_0|0_180|320_180",
    size=(640, 360),
)
add(
    "mono",
    "单声道修复与增益匹配",
    "Use A left until 2s, A right until 4s, then B left. Duplicate the chosen channel into both outputs with gain 0.8. Preserve source timing.",
    audio="[0:a]atrim=end=2,pan=stereo|c0=c0|c1=c0[a];[0:a]atrim=start=2:end=4,asetpts=PTS-STARTPTS,pan=stereo|c0=c1|c1=c1[b];[1:a]atrim=start=4,asetpts=PTS-STARTPTS,pan=stereo|c0=c0|c1=c0[c];[a][b][c]concat=n=3:v=0:a=1,volume=0.8",
)
add(
    "loop",
    "无缝重复与交替镜像",
    "Repeat [2,4) three times with matching audio. Horizontally flip only the second repetition.",
    "[0:v]trim=start=2:end=4,setpts=PTS-STARTPTS,loop=loop=2:size=48:start=0,hflip=enable='between(n,48,95)'",
    cuts([(0, 2, 4)] * 3, "a"),
)
add(
    "fade",
    "错峰淡入淡出",
    "Fade picture linearly from black over 48 frames from frame 0 and to black over 24 frames from frame 120. Fade sound in over 1s and out over the last 2s, linear amplitude.",
    "fade=in:s=0:n=48,fade=out:s=120:n=24",
    "afade=in:st=0:d=1,afade=out:st=4:d=2",
)
add(
    "vertical",
    "竖屏双层背景合成",
    "Make a 180x320 vertical cut. Background: crop center 180x180 from A, stretch to fill, desaturate completely. Foreground: resize the full color A frame to 180x102, center at y=109 (108 allowed).",
    "split[a][b];[a]crop=180:180:70:0,scale=180:320,hue=s=0[bg];[b]scale=180:102[fg];[bg][fg]overlay=0:108",
    size=(180, 320),
)

add(
    "delay",
    "单侧延时与尾部截断",
    "Keep the left channel untouched. Delay only the right channel by 375 ms, filling the head with silence and trimming overflow at the end.",
    audio="adelay=0|375,atrim=end=6",
)
add(
    "key",
    "亮度抠像与双轨叠加",
    "Composite synchronized A over B. At each pixel use A if A limited-range luma is at least 128, otherwise B. For subsampled chroma use the corresponding 2x2 average matte. Mix audio equally, gain 0.5 per source.",
    "[0:v]split[a][m];[m]lutyuv=y='if(gte(val,128),255,0)',geq=interpolation=nearest:lum='lum(X,Y)':cb='(lum(X*2,Y*2)+lum(X*2+1,Y*2)+lum(X*2,Y*2+1)+lum(X*2+1,Y*2+1))/4':cr='(lum(X*2,Y*2)+lum(X*2+1,Y*2)+lum(X*2,Y*2+1)+lum(X*2+1,Y*2+1))/4'[mask];[1:v][a][mask]maskedmerge",
    "[0:a][1:a]amix=inputs=2:normalize=1",
)
add(
    "frequency",
    "按音高筛选镜头",
    "Each second of A has one steady tone per channel. Keep only whole seconds where the left dominant frequency is between 500 and 1050 Hz inclusive, in chronological order. Keep both channels and matching picture.",
    "trim=start=1:end=4,setpts=PTS-STARTPTS",
    "atrim=start=1:end=4,asetpts=PTS-STARTPTS",
    seconds=3,
)
add(
    "patch",
    "备机补帧与局部录音修复",
    "Replace A frames 18–35 and 90–107 inclusive with corresponding B frames. Independently patch A right channel from B right during [2,4). Keep A left intact.",
    "[0:v][1:v]overlay=enable='between(n,18,35)+between(n,90,107)'",
    "[0:a]pan=mono|c0=c0[l];"
    + cuts([(0, 0, 2), (1, 2, 4), (0, 4, 6)], "a")
    + ",pan=mono|c0=c1[r];[l][r]join=inputs=2:channel_layout=stereo:map=0.0-FL|1.0-FR",
)
add(
    "grade",
    "分段调色与局部黑白",
    "In limited-range YUV, remove saturation completely during [0,2). During [2,4), invert luma around 125.5 (Y'=251-Y, clamp to byte range) without changing chroma. During [4,6), swap U and V without changing luma.",
    "hue=s=0:enable='lt(t,2)',lutyuv=y='251-val':enable='between(n,48,95)',swapuv=enable='gte(n,96)'",
)
add(
    "echo",
    "延时回声与干湿声比例",
    "Mix dry A with two delayed copies of itself. Use gains 0.55 at zero delay, 0.30 at 250 ms and 0.15 at 625 ms. Keep channels separate, truncate tails, do not normalize.",
    audio="asplit=3[d][e][f];[e]adelay=250:all=1[g];[f]adelay=625:all=1[h];[d][g][h]amix=inputs=3:weights='0.55 0.30 0.15':normalize=0,atrim=end=6",
)
edl = [(1, 3.5, 4.25), (0, 0, 1.25), (1, 1, 1.5), (0, 4.5, 6), (1, 2, 3)]
add(
    "conform",
    "按帧号套底与多源拼接",
    "Conform the edit list in cuts.csv. Use rows in file order. Frame references are zero-based, in inclusive, out exclusive. Cut both tracks at the indicated frame boundaries.",
    cuts(edl, "v"),
    cuts(edl, "a"),
    seconds=5,
)
add(
    "promo",
    "方形宣传片与片尾混音",
    "Create a square teaser. Center-crop A to 180x180 for 0–2s, use the rightmost 180x180 of synchronized B for 2–4s, then the mirrored leftmost 180x180 of A for 4–6s. Fade picture to black from frame 120 over 24 frames. Use continuous B audio at gain 0.4 plus A at gain 0.6 only during the middle two seconds. Fade the mix out linearly during the last second.",
    "[0:v]trim=end=2,crop=180:180:70:0[a];[1:v]trim=start=2:end=4,setpts=PTS-STARTPTS,crop=180:180:140:0[b];[0:v]trim=start=4,setpts=PTS-STARTPTS,crop=180:180:0:0,hflip[c];[a][b][c]concat=n=3:v=1:a=0,fade=out:s=120:n=24",
    "[0:a]asetnsamples=n=480,volume='if(between(t,2,3.999),0.6,0)':eval=frame[a];[1:a]volume=0.4[b];[a][b]amix=inputs=2:normalize=0,afade=out:st=5:d=1",
    (180, 180),
)


def ff(*args):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-nostdin", "-y", *map(str, args)],
        check=True,
        timeout=60,
    )


def media(folder):
    for i, name in enumerate(("raw.mp4", "b.mp4")):
        # Unique frequencies for every source, second and channel.
        tones = "|".join(
            f"0.24*sin(2*PI*({350 + 1600 * i + 100 * c}+200*floor(t))*t)"
            for c in range(2)
        )
        ff(
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=24:duration=6",
            "-f",
            "lavfi",
            "-i",
            f"aevalsrc={tones}:s=48000:d=6",
            "-vf",
            ("vflip,hflip,hue=H=2+t" if i else "hue=H=t/2"),
            "-c:v",
            "libx264",
            "-crf",
            12,
            "-threads",
            2,
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            folder / name,
        )


def render(folder, task, path, wrong=False, crf=12):
    brief, v, a, (w, h), seconds = TASKS[task]
    if wrong:
        # Same format and duration but source A without the requested edit.
        v = f"[0:v]scale={w}:{h},tpad=stop_mode=clone:stop_duration=1"
        a = "[0:a]apad=pad_dur=1"
    args = ["-i", folder / "raw.mp4"]
    if (folder / "b.mp4").exists():
        args.extend(["-i", folder / "b.mp4"])
    ff(
        *args,
        "-filter_complex",
        v + ",setsar=1,format=yuv420p[out];" + a + "[sound]",
        "-map",
        "[out]",
        "-map",
        "[sound]",
        "-t",
        seconds,
        "-c:v",
        "libx264",
        "-crf",
        crf,
        "-threads",
        2,
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        path,
    )


def generate(tmp, task):
    brief, v, a, size, seconds = TASKS[task]
    folder = BASE / "source" / task
    src = folder / "environment"
    checks = folder / "verifier"
    for p in (src, checks):
        p.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(tmp / "raw.mp4", src / "raw.mp4")
    inputs = "Camera A is raw.mp4."
    if "[1:" in v + a:
        shutil.copyfile(tmp / "b.mp4", src / "b.mp4")
        inputs += " Camera B is b.mp4."
    if task == "video-conform":
        (src / "cuts.csv").write_text(
            "camera,in,out\n"
            + "".join(f"{'AB'[i]},{int(s * 24)},{int(e * 24)}\n" for i, s, e in edl),
            encoding="utf8",
            newline="\n",
        )
    card = f"""---
author: ShuMaster
agent:
  timeout_sec: 600
---

{inputs} Inputs are 6 seconds long, 320x180 at 24 fps, with stereo sound. Frame numbers start at zero. Times are seconds and ranges exclude the end unless specified.

{brief}

Deliver edit.mp4 in the working directory. Duration {seconds} seconds, {size[0]}x{size[1]}, square pixels, constant 24 fps, H.264 yuv420p and stereo AAC at 48000 Hz. Exactly one video and one audio track, both starting at zero. Keep A picture and sound unchanged wherever no change is requested. Do not add transitions, normalize audio or change timing unless requested. Use high quality encoding (e.g. CRF 16 and AAC 192k). Preserve the sources. FFmpeg and ffprobe are available.
"""
    (BASE / "cards" / (task + ".md")).write_bytes(card.encode())
    gold = tmp / "edit.mp4"
    render(src, task, gold)
    frames, bands = video_checks.decode(gold, seconds)
    assert len(frames) == 24 * seconds
    data = json.dumps(
        dict(
            size=size,
            seconds=seconds,
            frames=base64.b64encode(zlib.compress(frames.tobytes(), 9)).decode(),
            bands=np.round(bands, 5).tolist(),
        ),
        separators=(",", ":"),
    ).encode()
    (checks / "reference.json").write_bytes(data)
    template = Path(__file__).with_name("video_checks.py").read_text("utf8")
    # Include inputs and task instructions in the comparison fingerprint.
    fingerprint = hashlib.sha256()
    for path in [BASE / "cards" / (task + ".md"), *sorted(src.iterdir())]:
        fingerprint.update(
            path.name.encode() + hashlib.sha256(path.read_bytes()).digest()
        )
    header = f"# Generated by method/video_bank.py. Inputs: {fingerprint.hexdigest()}\n"
    (checks / "test_outputs.py").write_bytes(
        (
            header
            + template
            + f'\nREFERENCE_HASH = "{hashlib.sha256(data).hexdigest()}"\n'
        ).encode()
    )


def write_forms():
    assert len(TASKS) == 27
    keys = list(TASKS)
    video = OLD + keys
    all_tasks = json.loads((BASE / "frozen.json").read_bytes())["chosen"] + video[1:]
    short = {"video-silence-remover", "video-duck", "video-promo"}
    quick = short | {
        "video-" + key
        for key in (
            "sequence",
            "reframe",
            "multicam",
            "pip",
            "pan",
            "dissolve",
            "speed",
        )
    }
    pro = quick | {
        "video-" + key
        for key in (
            "jump",
            "channels",
            "freeze",
            "split",
            "jcut",
            "redact",
            "mosaic",
            "mono",
            "frequency",
            "conform",
        )
    }
    for k, title, chosen, n in [
        ("video-screen", "极速", short, 3),
        ("video-quick", "快速", quick, 10),
        ("video-pro", "专业", pro, 20),
        ("video-all", "全题库", video, 30),
        ("all", "", all_tasks, 59),
    ]:
        assert len(chosen) == n
        ordered = [x for x in all_tasks if x in chosen]
        spec = dict(
            profile=k,
            title="视频剪辑 · " + title if title else "全题库",
            chosen=ordered,
            labels=[LABELS[x] for x in ordered] if title else [],
        )
        (BASE / "forms" / (k + ".json")).write_bytes(
            (json.dumps(spec, ensure_ascii=False, indent=2) + "\n").encode()
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--build", action="store_true")
    parser.add_argument("tasks", nargs="*")
    args = parser.parse_args()
    if args.build:
        with tempfile.TemporaryDirectory() as folder:
            tmp = Path(folder)
            media(tmp)
            for task in args.tasks or TASKS:
                print(task, flush=True)
                generate(tmp, task)
            write_forms()
