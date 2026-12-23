#!/usr/bin/env python3
"""Make the README's pictures in docs/media from the Qt app's own screenshots.

    python3 -I tools/readme_art.py SHOTS ICONS OUT [NARROW]

SHOTS  folder with dark/ and light/ shots from app/tools/screenshot.py --up-to-date
       (ELITE_MODULES_DIR=modules ELITE_DEMO_STATES="extension-list=on", so versions are the pinned ones;
       ELITE_DEMO_VERSIONS for newer ones) and --size=1220x740 --wallpaper=FILE (tools/demo-video/make_wallpaper.py),
       on a 16:9 screen, which gives the Overview's map its shape
ICONS  folder with elite.png (the app icon at 512 px) and <module id>.png (each module's tile at 256 px)
OUT    docs/media
NARROW optional: dark/ and light/ shots of fedora-glass, dash-to-panel, search and updates taken the
       same way with --size=680x980 (the app's narrow layout), for the phone versions of the page shots

Needs Pillow, numpy and the Inter font (fonts-inter). Pictures are stripped of metadata.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = Path("/usr/share/fonts/opentype/inter")
W, H = 2560, 1120          # banner, drawn at 2x: shown about 830 px wide on github.com

SCHEMES = {
    "dark": {
        "base": (11, 13, 26), "blobs": [((0.12, 0.05), 0.55, (53, 132, 228), 0.55),
                                         ((0.55, 0.95), 0.60, (134, 69, 214), 0.50),
                                         ((0.98, 0.20), 0.45, (33, 144, 164), 0.35),
                                         ((0.30, 1.05), 0.35, (235, 90, 30), 0.22)],
        "title": (255, 255, 255), "text": (214, 219, 235), "muted": (150, 158, 184),
    },
    "light": {
        "base": (244, 246, 252), "blobs": [((0.12, 0.05), 0.55, (120, 175, 255), 0.45),
                                            ((0.55, 0.95), 0.60, (190, 150, 245), 0.40),
                                            ((0.98, 0.20), 0.45, (120, 215, 225), 0.35),
                                            ((0.30, 1.05), 0.35, (255, 170, 120), 0.30)],
        "title": (17, 19, 34), "text": (52, 58, 82), "muted": (96, 104, 130),
    },
}


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), size)


def aurora(scheme: dict, w: int, h: int) -> Image.Image:
    """Soft coloured light on a plain base, like a blurred wallpaper."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.zeros((h, w, 3), np.float32) + np.array(scheme["base"], np.float32)
    for (cx, cy), radius, colour, strength in scheme["blobs"]:
        d = np.hypot(x / w - cx, (y / h - cy) * h / w) / radius
        a = np.clip(1 - d, 0, 1) ** 2 * strength
        img = img * (1 - a[..., None]) + np.array(colour, np.float32) * a[..., None]
    noise = np.random.default_rng(7).normal(0, 1.6, (h, w, 1))   # a little grain, so gradients never band
    return Image.fromarray(np.clip(img + noise, 0, 255).astype(np.uint8), "RGB").convert("RGBA")


def rounded(im: Image.Image, radius: int) -> Image.Image:
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.width - 1, im.height - 1), radius, fill=255)
    out = im.copy()
    out.putalpha(Image.fromarray(np.minimum(np.array(im.getchannel("A")), np.array(mask))))
    return out


def shadow(size: tuple[int, int], box: tuple[int, int, int, int], radius: int, blur: int, alpha: int) -> Image.Image:
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle(box, radius, fill=(0, 0, 0, alpha))
    return layer.filter(ImageFilter.GaussianBlur(blur))


def window_card(shots: Path, name: str, width: int) -> Image.Image:
    """The whole overview window, with a soft shadow."""
    shot = Image.open(shots / name / ("overview.png" if name == "dark" else "overview-light.png")).convert("RGBA")
    card = rounded(shot.crop((40, 40, shot.width - 40, shot.height - 40)), 40)
    card = card.resize((width, round(card.height * width / card.width)), Image.LANCZOS)
    m = 60
    out = Image.new("RGBA", (card.width + 2 * m, card.height + 2 * m), (0, 0, 0, 0))
    out.alpha_composite(shadow(out.size, (m + 10, m + 24, m + card.width - 10, m + card.height + 10), 36, 30,
                               150 if name == "dark" else 60))
    out.alpha_composite(card, (m, m))
    return out


def phone_banner(name: str, shots: Path, icons: Path) -> Image.Image:
    """The hero for narrow screens: everything stacked, text large enough to read at 360 px."""
    s = SCHEMES[name]
    pw, ph = 1200, 1560
    img = aurora(s, pw, ph)
    d = ImageDraw.Draw(img)
    icon = Image.open(icons / "elite.png").convert("RGBA").resize((150, 150), Image.LANCZOS)
    img.alpha_composite(icon, (90, 90))
    d.text((268, 165), "Elite", font=font("InterDisplay-ExtraBold.otf", 136), fill=s["title"], anchor="lm")
    tag = font("InterDisplay-Bold.otf", 88)
    d.text((92, 300), "Ten GNOME", font=tag, fill=s["title"])
    d.text((92, 400), "extensions.", font=tag, fill=s["title"])
    d.text((92, 500), "One beautiful app.", font=tag, fill=s["title"])
    order = ["fedora-glass", "just-perfection", "dash-to-panel", "spawn", "trayicons",
             "clipperino", "deja-window", "wheelguard", "extension-list", "soundmix"]
    size, gap = 86, 19
    for i, mid in enumerate(order):
        tile = Image.open(icons / f"{mid}.png").convert("RGBA").resize((size, size), Image.LANCZOS)
        img.alpha_composite(tile, (92 + i * (size + gap), 660))
    img.alpha_composite(window_card(shots, name, 1080), (0, 780))
    return rounded(img, 40)


def banner(name: str, shots: Path, icons: Path) -> Image.Image:
    s = SCHEMES[name]
    img = aurora(s, W, H)

    card = window_card(shots, name, 1340)
    img.alpha_composite(card, (1110, (H - card.height) // 2))

    d = ImageDraw.Draw(img)
    icon = Image.open(icons / "elite.png").convert("RGBA").resize((176, 176), Image.LANCZOS)
    img.alpha_composite(icon, (128, 212))
    d.text((330, 300), "Elite", font=font("InterDisplay-ExtraBold.otf", 150), fill=s["title"], anchor="lm")
    tag = font("InterDisplay-SemiBold.otf", 76)
    d.text((132, 520), "Ten GNOME extensions.", font=tag, fill=s["title"])
    d.text((132, 612), "One beautiful app.", font=tag, fill=s["title"])
    body = font("Inter-Medium.otf", 40)
    d.text((134, 750), "A finished desktop the moment you log in.", font=body, fill=s["text"])
    d.text((134, 806), "Change anything. Keep it all up to date.", font=body, fill=s["text"])

    # The ten module tiles in a row: what's inside, at a glance.
    order = ["fedora-glass", "just-perfection", "dash-to-panel", "spawn", "trayicons",
             "clipperino", "deja-window", "wheelguard", "extension-list", "soundmix"]
    tx, size, gap = 134, 76, 22
    for i, mid in enumerate(order):
        tile = Image.open(icons / f"{mid}.png").convert("RGBA").resize((size, size), Image.LANCZOS)
        img.alpha_composite(tile, (tx + i * (size + gap), 920))
    return rounded(img, 36)


# Where each page shot ends (2x px from the window top): on a row edge, so no row is cut through.
PANE_END = {"fedora-glass": 1070, "dash-to-panel": 1215, "search": 1125, "updates": 1229}


def pane(src: Path, page: str) -> Image.Image:
    """The page beside the sidebar, cut from a window screenshot, as a rounded card with a soft shadow.

    The sidebar is left out so the page's text stays readable at the README's width; the hero
    already shows the whole window. Screenshots are 2x: the window starts at (40, 40), the
    sidebar ends at x = 536, page content runs from about x = 600 to 2336.
    """
    im = Image.open(src).convert("RGBA")
    card = rounded(im.crop((560, 40, 2376, 40 + PANE_END[page])), 28)
    m = 48
    out = Image.new("RGBA", (card.width + 2 * m, card.height + 2 * m), (0, 0, 0, 0))
    out.alpha_composite(shadow(out.size, (m, m + 10, m + card.width, m + card.height + 6), 28, 18, 70))
    out.alpha_composite(card, (m, m))
    return out


# Phone page shots from the narrow window (2x px, top and bottom in the screenshot), on row edges.
# Dash to Panel has none: phones get its wide shot, whose taskbar preview reads fine scaled down.
PHONE_CROP = {"fedora-glass": (40, 1125), "search": (40, 1333), "updates": (40, 1781)}


def phone_pane(src: Path, page: str) -> Image.Image:
    top, bottom = PHONE_CROP[page]
    card = rounded(Image.open(src).convert("RGBA").crop((40, top, 1320, bottom)), 28)
    m = 36
    out = Image.new("RGBA", (card.width + 2 * m, card.height + 2 * m), (0, 0, 0, 0))
    out.alpha_composite(shadow(out.size, (m, m + 8, m + card.width, m + card.height + 4), 28, 14, 70))
    out.alpha_composite(card, (m, m))
    return out


def save(im: Image.Image, path: Path) -> None:
    # No metadata: Pillow writes none unless asked.
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".webp":
        im.save(path, quality=90, alpha_quality=100, method=6)
    else:
        im.save(path, optimize=True)
    print(f"{path} {im.width}x{im.height} {path.stat().st_size // 1024} KB")


def main() -> int:
    shots, icons, out = (Path(a) for a in sys.argv[1:4])
    narrow = Path(sys.argv[4]) if len(sys.argv) > 4 else None
    for name in ("dark", "light"):
        save(banner(name, shots, icons), out / f"hero-{name}.webp")
        save(phone_banner(name, shots, icons), out / f"hero-phone-{name}.webp")
    pages = ["fedora-glass", "dash-to-panel", "search", "updates"]
    for page in pages:
        save(pane(shots / "dark" / f"{page}.png", page), out / f"{page}-dark.png")
        save(pane(shots / "light" / f"{page}-light.png", page), out / f"{page}-light.png")
        if narrow and page in PHONE_CROP:
            save(phone_pane(narrow / "dark" / f"{page}.png", page), out / f"{page}-phone-dark.png")
            save(phone_pane(narrow / "light" / f"{page}-light.png", page), out / f"{page}-phone-light.png")
    for icon in sorted(icons.glob("*.png")):
        if icon.stem != "elite":
            save(Image.open(icon).convert("RGBA").resize((96, 96), Image.LANCZOS), out / "icons" / icon.name)
    save(Image.open(icons / "elite.png").convert("RGBA").resize((256, 256), Image.LANCZOS), out / "icons" / "elite.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
