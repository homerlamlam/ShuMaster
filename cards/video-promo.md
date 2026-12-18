---
author: ShuMaster
agent:
  timeout_sec: 600
---

Camera A is raw.mp4. Camera B is b.mp4. Inputs are 6 seconds long, 320x180 at 24 fps, with stereo sound. Frame numbers start at zero. Times are seconds and ranges exclude the end unless specified.

Create a square teaser. Center-crop A to 180x180 for 0–2s, use the rightmost 180x180 of synchronized B for 2–4s, then the mirrored leftmost 180x180 of A for 4–6s. Fade picture to black from frame 120 over 24 frames. Use continuous B audio at gain 0.4 plus A at gain 0.6 only during the middle two seconds. Fade the mix out linearly during the last second.

Deliver edit.mp4 in the working directory. Duration 6 seconds, 180x180, square pixels, constant 24 fps, H.264 yuv420p and stereo AAC at 48000 Hz. Exactly one video and one audio track, both starting at zero. Keep A picture and sound unchanged wherever no change is requested. Do not add transitions, normalize audio or change timing unless requested. Use high quality encoding (e.g. CRF 16 and AAC 192k). Preserve the sources. FFmpeg and ffprobe are available.
