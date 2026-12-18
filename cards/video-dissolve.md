---
author: ShuMaster
agent:
  timeout_sec: 600
---

Camera A is raw.mp4. Camera B is b.mp4. Inputs are 6 seconds long, 320x180 at 24 fps, with stereo sound. Frame numbers start at zero. Times are seconds and ranges exclude the end unless specified.

Use [0,4) of A and [0,3) of B. Start B at output 3s. Dissolve linearly from A to B over that one second in YUV and apply a linear-amplitude audio crossfade over the same overlap.

Deliver edit.mp4 in the working directory. Duration 6 seconds, 320x180, square pixels, constant 24 fps, H.264 yuv420p and stereo AAC at 48000 Hz. Exactly one video and one audio track, both starting at zero. Keep A picture and sound unchanged wherever no change is requested. Do not add transitions, normalize audio or change timing unless requested. Use high quality encoding (e.g. CRF 16 and AAC 192k). Preserve the sources. FFmpeg and ffprobe are available.
