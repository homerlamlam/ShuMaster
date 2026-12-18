"""Frame and stereo checks for the ShuMaster editing tasks."""

import base64
import hashlib
import json
import subprocess
import zlib
from pathlib import Path

import numpy as np
import pytest

OUTPUT = "/root/edit.mp4"


def decode(path, seconds):
    def run(*args):
        return subprocess.check_output(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-xerror",
                "-i",
                str(path),
                "-t",
                str(seconds + 0.1),
                *args,
                "-",
            ],
            timeout=45,
        )

    rgb = run(
        "-map",
        "0:v:0",
        "-vf",
        "scale=40:24:flags=area,format=rgb24",
        "-fps_mode",
        "passthrough",
        "-f",
        "rawvideo",
    )
    pcm = run("-map", "0:a:0", "-ac", "2", "-ar", "48000", "-f", "f32le")
    frames = np.frombuffer(rgb, np.uint8).reshape(-1, 24, 40, 3)
    # 125 ms bins, with both edges trimmed to avoid AAC boundary transients.
    samples = np.frombuffer(pcm, "<f4").reshape(-1, 2)[: seconds * 48000]
    windows = samples.reshape(seconds * 8, 6000, 2)[:, 600:-600]
    spectrum = abs(np.fft.rfft(windows * np.hanning(4800)[None, :, None], axis=1))
    # Compare energy by frequency band per channel, independent of phase.
    bands = np.sqrt((spectrum[:, :400].reshape(-1, 40, 10, 2) ** 2).sum(axis=2)) / 1470
    high = np.linalg.norm(spectrum[:, 400:], axis=1, keepdims=True) / 1470
    return frames, np.concatenate([bands, high], axis=1)


@pytest.fixture(scope="module")
def spec():
    data = Path(__file__).with_name("reference.json").read_bytes()
    assert hashlib.sha256(data).hexdigest() == REFERENCE_HASH
    return json.loads(data)


@pytest.fixture(scope="module")
def streams():
    raw = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            OUTPUT,
        ],
        timeout=20,
    )
    return json.loads(raw)


def test_delivery(spec, streams):
    tracks = streams["streams"]
    assert len(tracks) == 2
    (v,) = [s for s in tracks if s["codec_type"] == "video"]
    (a,) = [s for s in tracks if s["codec_type"] == "audio"]
    assert "mp4" in streams["format"]["format_name"].split(",")
    assert (v["codec_name"], v["width"], v["height"], v["pix_fmt"]) == (
        "h264",
        *spec["size"],
        "yuv420p",
    )
    assert v.get("sample_aspect_ratio", "1:1") in ("1:1", "N/A")
    assert not any(side.get("rotation") for side in v.get("side_data_list", []))
    assert (a["codec_name"], a["channels"], a["sample_rate"]) == ("aac", 2, "48000")


def test_timeline(spec, streams):
    for track in streams["streams"]:
        assert abs(float(track["start_time"])) < 0.025
        assert abs(float(track["duration"]) - spec["seconds"]) < 0.04
    pts = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_frames",
                "-show_entries",
                "frame=best_effort_timestamp_time",
                "-of",
                "json",
                OUTPUT,
            ],
            timeout=30,
        )
    )["frames"]
    assert len(pts) == 24 * spec["seconds"]
    assert all(
        abs(float(f["best_effort_timestamp_time"]) - i / 24) < 0.005
        for i, f in enumerate(pts)
    )


@pytest.fixture(scope="module")
def errors(spec):
    frames, audio = decode(OUTPUT, spec["seconds"])
    ref = np.frombuffer(zlib.decompress(base64.b64decode(spec["frames"])), np.uint8)
    assert len(frames) == 24 * spec["seconds"]
    diff = abs(frames.astype(float) - ref.reshape(frames.shape)).mean(axis=3)
    # Check both global fidelity and the most changed 10% of the image.
    picture = np.maximum(
        diff.mean(axis=(1, 2)) / 5,
        np.sort(diff.reshape(len(diff), -1))[:, -96:].mean(axis=1) / 17,
    )
    target = np.asarray(spec["bands"])
    rms = np.linalg.norm(target, axis=1)
    sound = np.linalg.norm(audio - target, axis=1) / np.maximum(0.004, 0.14 * rms)
    return picture, sound


@pytest.mark.parametrize("part", range(6))
def test_picture(errors, part):
    assert np.max(np.array_split(errors[0], 6)[part]) <= 1


@pytest.mark.parametrize("part", range(6))
def test_stereo(errors, part):
    assert np.max(np.array_split(errors[1], 6)[part]) <= 1


def test_complete_edit(errors):
    assert all(np.max(e) <= 1 for e in errors)
