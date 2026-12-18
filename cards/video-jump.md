---
author: ShuMaster
agent:
  timeout_sec: 600
---

Camera A is raw.mp4. Inputs are 6 seconds long, 320x180 at 24 fps, with stereo sound. Frame numbers start at zero. Times are seconds and ranges exclude the end unless specified.

Keep these source intervals in order, for both tracks: [0.25,1.5), [2,3.75), [4.5,5.5). Join without gaps.

Deliver edit.mp4 in the working directory. Duration 4 seconds, 320x180, square pixels, constant 24 fps, H.264 yuv420p and stereo AAC at 48000 Hz. Exactly one video and one audio track, both starting at zero. Keep A picture and sound unchanged wherever no change is requested. Do not add transitions, normalize audio or change timing unless requested. Use high quality encoding (e.g. CRF 16 and AAC 192k). Preserve the sources. FFmpeg and ffprobe are available.
