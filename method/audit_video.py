"""Offline integration checks. No agents, model calls or user run directories."""

import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from video_bank import BASE, OLD, TASKS, cuts, ff, render

sys.path.insert(0, str(BASE / "scripts"))
import official


def original(src, task, wd, wrong):
    if task == OLD[0]:
        raw = wd / "data/input_video.mp4"
        if wrong:
            shutil.copyfile(raw, wd / "compressed_video.mp4")
            return
        gt = official.load(src / "verifier/ground_truth.json")
        removed = gt["segments_to_remove"]
        duration = gt["video"]["original_duration_seconds"]
        kept = [
            (0, a, b)
            for a, b in zip(
                [0] + [s["end"] for s in removed],
                [s["start"] for s in removed] + [duration],
            )
            if b > a
        ]
        seconds = sum(b - a for _, a, b in kept)
        official.save(
            wd / "compression_report.json",
            dict(
                original_duration_seconds=duration,
                compressed_duration_seconds=seconds,
                removed_duration_seconds=duration - seconds,
                segments_removed=removed,
                compression_percentage=100 * (duration - seconds) / duration,
            ),
        )
        ff(
            "-i",
            raw,
            "-filter_complex",
            cuts(kept, "v") + "[v];" + cuts(kept, "a") + "[a]",
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-preset",
            "ultrafast",
            "-threads",
            3,
            wd / "compressed_video.mp4",
        )
    elif wrong:
        shutil.copyfile(wd / "raw.mp4", wd / "edit.mp4")
    elif task == OLD[1]:
        spans = [(0, 4, 6), (0, 0, 4)]
        ff(
            "-i",
            wd / "raw.mp4",
            "-filter_complex",
            cuts(spans, "v") + "[v];" + cuts(spans, "a") + "[a]",
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-crf",
            16,
            wd / "edit.mp4",
        )
    else:
        ff(
            "-i",
            wd / "raw.mp4",
            "-ss",
            1,
            "-t",
            4,
            "-vf",
            "crop=198:352:220:4,scale=270:480",
            "-crf",
            16,
            wd / "edit.mp4",
        )


def check_matte():
    import subprocess
    import numpy as np
    import base64, zlib, json

    src = BASE / "source/video-key"

    def planes(name):
        data = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(src / "environment" / name),
                "-pix_fmt",
                "yuv420p",
                "-f",
                "rawvideo",
                "-",
            ],
            timeout=30,
        )
        return np.frombuffer(data, np.uint8).reshape(144, -1)

    a, b = planes("raw.mp4"), planes("b.mp4")
    mask = a[:, :57600] >= 128
    chroma = mask.reshape(144, 90, 2, 160, 2).mean(axis=(2, 4)).reshape(144, -1)
    weights = np.column_stack((mask, chroma, chroma))
    oracle = (a * weights + b * (1 - weights)).round().astype(np.uint8)
    rgb = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-s",
            "320x180",
            "-pix_fmt",
            "yuv420p",
            "-i",
            "-",
            "-vf",
            "scale=40:24:flags=area,format=rgb24",
            "-f",
            "rawvideo",
            "-",
        ],
        input=oracle.tobytes(),
        timeout=30,
    )
    ref = json.loads((src / "verifier/reference.json").read_bytes())
    expected = np.frombuffer(zlib.decompress(base64.b64decode(ref["frames"])), np.uint8)
    delta = abs(expected.astype(float) - np.frombuffer(rgb, np.uint8)).reshape(144, -1)
    print("Matte error", delta.mean(axis=1).max())
    assert delta.mean(axis=1).max() < 2


def audit(task):
    if task == "video-key":
        check_matte()
    src = BASE / "source" / task
    with tempfile.TemporaryDirectory(prefix="shu video ") as folder:
        scores = []
        variants = ["valid", "wrong", "repeat"]
        if task in TASKS:
            variants.append("glitch")
        for variant in variants:
            out = Path(folder) / variant
            wd = out / "work" / task
            if variant == "glitch":
                wd.mkdir(parents=True)
                ff(
                    "-i",
                    Path(folder) / "valid" / "work" / task / "edit.mp4",
                    "-vf",
                    "drawbox=color=black:t=fill:enable='eq(n,17)'",
                    "-af",
                    "aeval='val(0)|if(between(t,0.5,0.875),0,val(1))':c=stereo,aformat=channel_layouts=stereo",
                    "-crf",
                    14,
                    "-b:a",
                    "192k",
                    wd / "edit.mp4",
                )
            elif variant == "repeat":
                shutil.copytree(Path(folder) / "valid" / "work" / task, wd)
            else:
                shutil.copytree(src / "environment", wd)
                if task in OLD:
                    original(src, task, wd, variant == "wrong")
                else:
                    render(wd, task, wd / "edit.mp4", wrong=variant == "wrong", crf=18)
            score = official.verify(
                out, task, source=src / "verifier", python=sys.executable
            )
            check = out / "checks" / task
            if variant in ("valid", "repeat") and not score["score"]:
                print(
                    task,
                    (check / "log.txt").read_text("utf8", errors="replace")[-900:],
                    flush=True,
                )
            import xml.etree.ElementTree as ET

            cases = [
                (x.get("name"), [c.tag for c in x])
                for x in ET.parse(check / "tests.xml").iter("testcase")
            ]
            scores.append((score["passed"], score["tests"], cases))
        good, bad, repeat, *rest = scores
        if rest:
            failed = {k for k, v in rest[0][2] if v}
            if (
                not any(k.startswith("test_picture") for k in failed)
                or not any(k.startswith("test_stereo") for k in failed)
                or failed & {"test_timeline", "test_delivery"}
                or not bad[0] < rest[0][0] < good[0]
            ):
                print("Unexpected glitch result", task, failed)
                return task
        if (
            good != repeat
            or good[0] != good[1]
            or bad[0] >= good[0]
            or bad[1] != good[1]
        ):
            return task
        if task in TASKS and any(
            v for k, v in bad[2] if k in ("test_delivery", "test_timeline")
        ):
            return task
        return None


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        failed = list(filter(None, pool.map(audit, sys.argv[1:] or [*OLD, *TASKS])))
    if failed:
        raise SystemExit("Failed: " + str(failed))
    print("All valid, wrong-edit and repeat checks passed.")
