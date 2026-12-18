"""Check the rendered edit against independent video samples and audio cues."""
import base64
import json
import subprocess
from array import array
from fractions import Fraction
from pathlib import Path

import pytest

OUTPUT = "/root/edit.mp4"
WIDTH, HEIGHT, SECONDS = 640, 360, 6
TONES = [880, 880, 440, 440, 660, 660]


def run(program, *args):
    return subprocess.check_output([program, "-v", "error", *args], timeout=30)


@pytest.fixture(scope="module")
def streams():
    info = json.loads(run("ffprobe", "-show_streams", "-of", "json", OUTPUT))
    return {s["codec_type"]: s for s in info["streams"]}


def test_delivery(streams):
    video = streams["video"]
    assert video["codec_name"] == "h264"
    assert (video["width"], video["height"]) == (WIDTH, HEIGHT)
    assert Fraction(video["avg_frame_rate"]) == 24
    assert streams["audio"]["codec_name"] == "aac"


@pytest.mark.parametrize("track", ["audio", "video"])
def test_timing(streams, track):
    assert abs(float(streams[track]["duration"]) - SECONDS) < 0.09
    assert abs(float(streams[track]["start_time"])) < 0.06


@pytest.fixture(scope="module")
def frames():
    return run("ffmpeg", "-i", OUTPUT, "-t", str(SECONDS), "-vf",
               "fps=4,scale=24:16:flags=area,format=rgb24", "-f", "rawvideo", "-")


@pytest.mark.parametrize("second", range(SECONDS))
def test_picture(frames, second):
    refs = json.loads(Path(__file__).with_name("frames.json").read_bytes())
    for i in range(second * 4, second * 4 + 4):
        ref = base64.b64decode(refs[i])
        got = frames[i * len(ref):(i + 1) * len(ref)]
        assert len(got) == len(ref)
        assert sum(abs(a - b) for a, b in zip(ref, got)) / len(ref) < 5


def test_audio_order():
    samples = array("h", run("ffmpeg", "-i", OUTPUT, "-t", str(SECONDS),
                             "-ac", "1", "-ar", "8000", "-f", "s16le", "-"))
    for i, tone in enumerate(TONES):
        segment = samples[i * 8000 + 400:i * 8000 + 7600]
        assert len(segment) == 7200 and max(segment) > 300
        cycles = sum(a < 0 <= b for a, b in zip(segment, segment[1:]))
        assert abs(cycles / 0.9 - tone) < 5
