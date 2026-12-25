"""Stand-in desktop wallpapers for the demo video: waves in blue, teal and coral, by day (light) and by night (dark).

The app itself never paints a wallpaper. These only stand in for the desktop behind the
window and, in the previews, for the person's own wallpaper.
"""

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

W, H = 2880, 1620   # the recorder's canvas
rng = np.random.default_rng(7)


def lerp(a, b, t):
    return a + (b - a) * t


def hexrgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float64)


def backdrop(corners):
    """Four corner colours, blended across the canvas."""
    x, y = np.linspace(0, 1, W)[None, :, None], np.linspace(0, 1, H)[:, None, None]
    tl, tr, bl, br = (hexrgb(c) for c in corners)
    return lerp(lerp(tl, tr, x), lerp(bl, br, x), y)


def waves(img, layers):
    """Broad ribbons, from the back to the front: each has a colour that changes along it, a light crest and
    a soft shadow on the one behind it."""
    x = np.linspace(0, 1, W)
    yy = np.arange(H)[:, None]
    for L in layers:
        crest = np.full(W, L["base"])
        for amp, freq, phase in L["waves"]:
            crest += amp * np.sin((x * freq + phase) * 2 * np.pi)
        below = yy - crest[None, :] * H
        shadow = np.exp(-np.clip(-below, 0, None) / (0.045 * H)) * (below < 0) * L.get("shadow", 0.22)
        img = img * (1 - shadow[..., None])
        stops = np.linspace(0, 1, len(L["along"]))
        along = np.stack([np.interp(x, stops, [hexrgb(c)[i] for c in L["along"]]) for i in range(3)], axis=-1)[None]
        depth = 1 - np.exp(-np.clip(below, 0, None) / (L["fade"] * H))[..., None]
        col = lerp(along, hexrgb(L["deep"]), depth * 0.85)
        light_on = np.exp(-np.clip(below, 0, None) / (0.030 * H))[..., None] * L.get("rim", 0.35)
        col = lerp(col, hexrgb(L["crest"]), light_on)
        edge = np.clip(below / 1.6, 0, 1)[..., None]
        img = img * (1 - edge) + col * edge
    return img


def finish(img, out, grain=2.2):
    img = img + rng.normal(0, grain, img.shape)
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    im.save(out, quality=94)
    im.filter(ImageFilter.GaussianBlur(radius=84)).save(out.with_name(out.stem + "-blur.jpg"), quality=92)


SHAPES = [   # where the ribbons run, the same by day and by night
    dict(base=0.30, waves=[(0.13, 0.75, 0.02), (0.030, 1.9, 0.30)], fade=0.26),
    dict(base=0.46, waves=[(0.14, 0.70, 0.42), (0.025, 1.7, 0.10)], fade=0.24),
    dict(base=0.62, waves=[(0.12, 0.80, 0.86), (0.028, 2.0, 0.55)], fade=0.24),
    dict(base=0.80, waves=[(0.10, 0.85, 0.30), (0.022, 1.8, 0.80)], fade=0.26),
]


def light(out):
    img = backdrop(["#BFE3FF", "#FFE3D6", "#8CCBFA", "#FFC9B8"])
    colours = [
        dict(along=["#6FB7FF", "#58C9E8", "#7FE0D2"], deep="#3E8FEF", crest="#E6FAFF", shadow=0.10),
        dict(along=["#38C8C0", "#5FD6C6", "#A5EBC4"], deep="#1FA3B4", crest="#EFFFF8", shadow=0.12),
        dict(along=["#FF9D86", "#FF8576", "#FFB08C"], deep="#F0657A", crest="#FFEDE2", shadow=0.14),
        dict(along=["#2F7FF0", "#3A9BF2", "#35C4CC"], deep="#2360CF", crest="#CDEBFF", shadow=0.16),
    ]
    finish(waves(img, [s | c for s, c in zip(SHAPES, colours, strict=True)]), out)


def dark(out):
    img = backdrop(["#081230", "#1B1440", "#0A1E46", "#3A1A3C"])
    colours = [
        dict(along=["#1D4FB8", "#1A6FB4", "#1C8E98"], deep="#0C2464", crest="#7DB8FF", rim=0.40, shadow=0.35),
        dict(along=["#128A90", "#1E9C94", "#3FA98A"], deep="#07414F", crest="#86EFE0", rim=0.40, shadow=0.38),
        dict(along=["#D9604F", "#C64A5A", "#D8705A"], deep="#5E1F45", crest="#FFC2A8", rim=0.42, shadow=0.42),
        dict(along=["#17409E", "#1B5FB6", "#14808C"], deep="#081A48", crest="#7CC4FF", rim=0.38, shadow=0.48),
    ]
    finish(waves(img, [s | c for s, c in zip(SHAPES, colours, strict=True)]), out)


if __name__ == "__main__":
    d = Path(sys.argv[1])
    d.mkdir(parents=True, exist_ok=True)
    light(d / "wallpaper-light.jpg")
    dark(d / "wallpaper-dark.jpg")
