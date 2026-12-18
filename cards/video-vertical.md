---
author: ShuMaster
agent:
  timeout_sec: 600
---

Camera A is raw.mp4. Inputs are 6 seconds long, 320x180 at 24 fps, with stereo sound. Frame numbers start at zero. Times are seconds and ranges exclude the end unless specified.

Make a 180x320 vertical cut. Background: crop center 180x180 from A, stretch to fill, desaturate completely. Foreground: resize the full color A frame to 180x102, center at y=109 (108 allowed).

Deliver edit.mp4 in the working directory. Duration 6 seconds, 180x320, square pixels, constant 24 fps, H.264 yuv420p and stereo AAC at 48000 Hz. Exactly one video and one audio track, both starting at zero. Keep A picture and sound unchanged wherever no change is requested. Do not add transitions, normalize audio or change timing unless requested. Use high quality encoding (e.g. CRF 16 and AAC 192k). Preserve the sources. FFmpeg and ffprobe are available.
