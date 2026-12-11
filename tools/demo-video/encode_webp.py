#!/usr/bin/env python3
"""Encode the README loop as an animated WebP from numbered PNG frames.

    python3 -I encode_webp.py FRAMES_DIR OUT.webp

Uses libwebp's own animation encoder (through Pillow). ffmpeg's libwebp_anim encoder wrote frames
whose partial updates decoded as stray blocks in libwebp and in the GitHub mobile app, so it is not
used. Frames are 25 fps; repeated frames are merged into longer ones by the encoder. No metadata.
"""

import sys
from pathlib import Path

from PIL import Image

frames = [Image.open(f).convert("RGB") for f in sorted(Path(sys.argv[1]).glob("*.png"))]
frames[0].save(sys.argv[2], save_all=True, append_images=frames[1:], duration=40, loop=0,
               quality=78, method=6, lossless=False, kmin=5, kmax=9)
