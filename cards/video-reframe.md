---
author: ShuMaster
agent:
  timeout_sec: 600
---

Create a four-second vertical excerpt from raw.mp4, starting at 1.000 and ending at 5.000 seconds. Crop a centered 198x352 rectangle (top left x=220, y=4) and resize to 270x480. Preserve the matching audio in sync, with no padding or overlays. Deliver edit.mp4 in the working directory with H.264 video at 24 fps and AAC audio. Use hard cuts, no effects or speed changes. Keep the input intact. FFmpeg and ffprobe are available.
