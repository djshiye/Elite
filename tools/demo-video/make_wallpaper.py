"""Stand-in desktop wallpapers for the demo video: layered dunes at dawn (light) and dusk (dark).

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


def sky(stops):
    y = np.linspace(0, 1, H)[:, None]
    img = np.zeros((H, W, 3))
    for (p0, c0), (p1, c1) in zip(stops, stops[1:], strict=False):
        m = (y >= p0) & (y <= p1)
        t = np.clip((y - p0) / max(p1 - p0, 1e-6), 0, 1)
        t = t * t * (3 - 2 * t)
        col = lerp(hexrgb(c0), hexrgb(c1), t[..., None])
        img = np.where(m[..., None], np.broadcast_to(col, (H, W, 3)), img)
    return img


def glow(img, cx, cy, rx, ry, color, strength):
    y, x = np.mgrid[0:H, 0:W]
    d = ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2
    g = np.exp(-d)[..., None] * strength
    return img * (1 - g) + hexrgb(color) * g


def dunes(img, layers, light_dir=1.0):
    x = np.arange(W)
    yy = np.arange(H)[:, None]
    for L in layers:
        prof = np.full(W, L["base"] * H, dtype=np.float64)
        for amp, freq, phase in L["waves"]:
            prof += amp * H * np.sin(x / W * freq * 2 * np.pi + phase)
        slope = np.gradient(prof)
        k = np.exp(-np.linspace(-3, 3, 241) ** 2)
        slope = np.convolve(slope, k / k.sum(), mode="same")
        below = yy - prof[None, :]
        mask = below > 0
        depth = np.clip(below / (L["fade"] * H), 0, 1)
        top, bottom = hexrgb(L["top"]), hexrgb(L["bottom"])
        col = lerp(top, bottom, (depth ** 0.7)[..., None])
        shade = np.tanh(-slope * light_dir * 7.0)[None, :, None]
        near = np.exp(-np.clip(below, 0, None) / (0.10 * H))[..., None]
        hi = hexrgb(L["highlight"])
        col = col + (hi - col) * np.clip(shade, 0, 1) * 0.42 * near
        col = col * (1 + np.clip(shade, -1, 0) * 0.10 * near)
        crest = np.exp(-np.clip(below, 0, None) / (0.010 * H))[..., None]
        col = col + (hi - col) * crest * L.get("rim", 0.35)
        edge = np.clip(below / 1.6, 0, 1)[..., None]
        img = np.where(mask[..., None], img * (1 - edge) + col * edge, img)
    return img


def stars(img, n, seed):
    r = np.random.default_rng(seed)
    for _ in range(n):
        x, y = r.integers(0, W), r.integers(0, int(H * 0.5))
        b = r.uniform(0.25, 1.0) * (1 - y / (H * 0.5)) ** 0.6
        rad = r.choice([1, 1, 1, 2])
        ys, xs = slice(max(0, y - rad), y + rad), slice(max(0, x - rad), x + rad)
        img[ys, xs] = img[ys, xs] * (1 - b) + 255 * b
    return img


def finish(img, out, grain=2.2):
    img = img + rng.normal(0, grain, img.shape)
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    im.save(out, quality=94)
    im.filter(ImageFilter.GaussianBlur(radius=84)).save(out.with_name(out.stem + "-blur.jpg"), quality=92)


def light(out):
    img = sky([(0.0, "#8FB4E8"), (0.30, "#B9C9EE"), (0.50, "#EBD3E4"), (0.62, "#F8DCCB"), (1.0, "#F8DCCB")])
    img = glow(img, W * 0.70, H * 0.58, W * 0.32, H * 0.16, "#FFE9D2", 0.75)
    layers = [
        dict(base=0.58, waves=[(0.035, 1.3, 0.4), (0.015, 3.1, 1.2), (0.006, 7.0, 2.0)], fade=0.35,
             top="#D9C3E6", bottom="#BCA7DB", highlight="#FBE6E0", rim=0.25),
        dict(base=0.66, waves=[(0.045, 0.9, 2.2), (0.018, 2.6, 0.3), (0.007, 6.2, 1.1)], fade=0.4,
             top="#B79CD8", bottom="#9A84CC", highlight="#F6CFC4", rim=0.3),
        dict(base=0.75, waves=[(0.05, 0.7, 4.1), (0.022, 2.1, 1.7), (0.008, 5.3, 0.2)], fade=0.4,
             top="#9479C4", bottom="#7663B3", highlight="#F0B8AC", rim=0.32),
        dict(base=0.86, waves=[(0.055, 0.55, 1.0), (0.02, 1.8, 3.0), (0.008, 4.4, 2.4)], fade=0.35,
             top="#6E5AA8", bottom="#55488F", highlight="#E8A79C", rim=0.3),
    ]
    img = dunes(img, layers)
    finish(img, out)


def dark(out):
    img = sky([(0.0, "#070B22"), (0.32, "#10164A"), (0.55, "#2A2163"), (0.66, "#5B2F6E"), (1.0, "#5B2F6E")])
    img = stars(img, 900, 3)
    img = glow(img, W * 0.68, H * 0.62, W * 0.34, H * 0.14, "#C2587A", 0.55)
    layers = [
        dict(base=0.60, waves=[(0.035, 1.3, 0.4), (0.015, 3.1, 1.2), (0.006, 7.0, 2.0)], fade=0.35,
             top="#3A2C6C", bottom="#2A2258", highlight="#B5628E", rim=0.35),
        dict(base=0.68, waves=[(0.045, 0.9, 2.2), (0.018, 2.6, 0.3), (0.007, 6.2, 1.1)], fade=0.4,
             top="#2B2360", bottom="#1E1A4C", highlight="#9A5288", rim=0.35),
        dict(base=0.77, waves=[(0.05, 0.7, 4.1), (0.022, 2.1, 1.7), (0.008, 5.3, 0.2)], fade=0.4,
             top="#1F1A4E", bottom="#16143D", highlight="#7A4380", rim=0.35),
        dict(base=0.87, waves=[(0.055, 0.55, 1.0), (0.02, 1.8, 3.0), (0.008, 4.4, 2.4)], fade=0.35,
             top="#15123A", bottom="#0D0C28", highlight="#5E3570", rim=0.3),
    ]
    img = dunes(img, layers)
    finish(img, out)


if __name__ == "__main__":
    d = Path(sys.argv[1])
    d.mkdir(parents=True, exist_ok=True)
    light(d / "wallpaper-light.jpg")
    dark(d / "wallpaper-dark.jpg")
