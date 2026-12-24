"""Render control edits for the five field tasks, then run the production grader."""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))
import official
import papers


def render(key, src, wd, variant):
    env = src / "environment"
    ref = official.load(src / "verifier/rubric.json")
    out = wd / "edit.mp4"

    def ff(*args):
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-y",
                *map(str, args),
                "-threads",
                "2",
                str(out),
            ],
            check=True,
            timeout=90,
            cwd=wd,
        )

    if key == "field-rough":
        path = env / "takes.mp4"
        if variant == 2:
            shutil.copyfile(path, out)
            return
        cuts = []
        tags = []
        for i in ref["keep"][: -variant or None]:
            a, b, _ = ref["takes"][i]
            lo, hi = int((a - 0.16) * 20) / 20, int((b + 0.2) * 20) / 20
            for prefix, m in [("", "v"), ("a", "a")]:
                tags.append(f"[{m}{i}]")
                cuts.append(
                    f"[0:{m}]{prefix}trim=start={lo}:end={hi},{prefix}setpts=PTS-STARTPTS{tags[-1]}"
                )
        ff(
            "-i",
            path,
            "-filter_complex",
            ";".join(cuts) + ";" + "".join(tags) + f"concat=n={len(tags) // 2}:v=1:a=1",
        )
    elif key == "field-captions":
        if variant == 2:
            shutil.copyfile(env / "guide.mp4", out)
            return

        def stamp(t):
            ms = round(t * 1000)
            return f"00:00:{ms // 1000:02},{ms % 1000:03}"

        srt = wd / "edit.srt"
        srt.write_text(
            "\n\n".join(
                f"{i + 1}\n{stamp(a)} --> {stamp(b)}\n{line}"
                for i, (a, b, line) in enumerate(ref["lines"])
            ),
            encoding="utf8",
        )
        ff(
            "-i",
            env / "guide.mp4",
            "-i",
            env / "draft.srt" if variant else srt,
            "-map",
            "0:v",
            "-map",
            "0:a",
            "-map",
            "1:s",
            "-c",
            "copy",
            "-c:s",
            "mov_text",
        )
    elif key == "field-mix":
        if variant == 2:
            shutil.copyfile(env / "guide.mp4", out)
            return
        speech = "+".join(f"between(t,{a},{b})" for a, b, _ in ref["lines"])
        gain = "0.1" if variant else f"if({speech},0.09,0.44)"
        ff(
            "-i",
            env / "guide.mp4",
            "-i",
            env / "theme.wav",
            "-filter_complex",
            f"[1:a]asetnsamples=n=240,volume='{gain}':eval=frame,afade=out:st=27.85:d=1[m];[0:a][m]amix=inputs=2:normalize=0[a]",
            "-map",
            "0:v",
            "-map",
            "[a]",
            "-c:v",
            "copy",
            "-b:a",
            "160k",
        )
    elif key == "field-privacy":
        if variant == 2:
            shutil.copyfile(env / "demo.mp4", out)
            return
        filters = []
        for i in range(0, len(ref["boxes"]), 5):
            for j in range(2 - variant):
                boxes = [b[j] for b in ref["boxes"][i : i + 5] if len(b) > j]
                if not boxes:
                    continue
                x = min(b[0] for b in boxes) - 2
                y = min(b[1] for b in boxes) - 2
                w = max(b[0] + b[2] for b in boxes) - x + 2
                h = max(b[1] + b[3] for b in boxes) - y + 2
                filters.append(
                    f"drawbox={x}:{y}:{w}:{h}:black:t=fill:enable='between(n,{i},{i + 4})'"
                )
        ff("-i", env / "demo.mp4", "-vf", ",".join(filters), "-c:a", "copy", "-crf", 15)
    elif key == "field-story":
        order = ref["order"][:]
        if variant == 1:
            order[1], order[2] = order[2], order[1]
        if variant == 2:
            order = [1] * len(order)
        args = []
        cuts = []
        for i, (cam, a, b) in enumerate(zip(order, ref["cuts"], ref["cuts"][1:], strict=False)):
            args.extend(["-i", env / f"cam{cam}.mp4"])
            cuts.append(f"[{i}:v]trim=end_frame={b - a},setpts=PTS-STARTPTS[v{i}]")
        ff(
            *args,
            "-i",
            env / "narration.wav",
            "-filter_complex",
            ";".join(cuts)
            + ";"
            + "".join(f"[v{i}]" for i in range(len(order)))
            + f"concat=n={len(order)}:v=1:a=0[v]",
            "-map",
            "[v]",
            "-map",
            f"{len(order)}:a",
        )


def audit(key):
    with tempfile.TemporaryDirectory(prefix="Field test ") as folder:
        src = BASE / "source" / key
        scores = []
        for i in range(5):
            out = Path(folder) / str(i)
            wd = out / "work" / key
            wd.mkdir(parents=True)
            if i < 3:
                render(key, src, wd, i)
            if i == 3:
                shutil.copyfile(
                    Path(folder) / "0/work" / key / "edit.mp4", wd / "edit.mp4"
                )
            try:
                result = official.verify(
                    out, key, source=src / "verifier", python=sys.executable
                )
            except Exception:
                print((out / "checks" / key / "log.txt").read_text("utf8")[-1600:])
                raise
            print(key, i, result["field"], flush=True)
            scores.append(result["field"])
        a, b, c, repeat, missing = scores
        if not (
            a == repeat
            and a["points"] > 85
            and a["points"] > b["points"] > c["points"]
            and missing["points"] == 0
        ):
            raise ValueError(key)


if __name__ == "__main__":
    for key in sys.argv[1:] or papers.FIELD_TASKS:
        audit(key)
