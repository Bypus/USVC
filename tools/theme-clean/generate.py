#!/usr/bin/env python3
"""Generate the textures and skin files of the "Clean" theme.

The Clean theme derives from Modern (BaseTheme = Modern in Clean.ini) and only
replaces the textures that define the overall look: backgrounds, buttons,
bars and panels. Every other texture is referenced from ../Modern so nothing
is duplicated.

Requires Pillow (pip install pillow). Run from anywhere:
    python tools/theme-clean/generate.py
"""

import random
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
THEMES = ROOT / "game" / "themes"
OUT = THEMES / "Clean"
BASE_SKIN = THEMES / "Modern" / "Blue.ini"

# Supersampling factor used to get smooth anti-aliased rounded corners.
SS = 4

# Skins: name -> (system color used for ColorDark/Light/Lightest, glow colors)
SKINS = {
    "Midnight": ("Blue", [(40, 110, 220), (20, 170, 190)]),
    "Aurora":   ("Violet", [(140, 60, 220), (220, 60, 150)]),
    "Forest":   ("Green", [(30, 150, 90), (20, 140, 160)]),
    "Ember":    ("Orange", [(220, 100, 40), (200, 50, 70)]),
}

BG_BASE_TOP = (13, 16, 24)
BG_BASE_BOTTOM = (20, 24, 36)


def rounded_rect(size, radius, fill=(255, 255, 255, 255), outline=None, width=0):
    """Return an anti-aliased RGBA rounded rectangle of the given size."""
    w, h = size
    big = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    d.rounded_rectangle(
        (0, 0, w * SS - 1, h * SS - 1),
        radius=radius * SS,
        fill=fill,
        outline=outline,
        width=width * SS,
    )
    return big.resize((w, h), Image.LANCZOS)


def vertical_gradient(size, top, bottom):
    w, h = size
    col = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / max(1, h - 1)
        col.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    return col.resize((w, h))


def background(glows, size=(1920, 1080), seed=1):
    """Dark background with two large, very soft colored glows and fine grain."""
    w, h = size
    img = vertical_gradient(size, BG_BASE_TOP, BG_BASE_BOTTOM).convert("RGBA")

    glow = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(glow)
    spots = [(0.05, -0.05, 0.28, 60), (0.98, 1.08, 0.32, 45)]
    for (cx, cy, r, alpha), color in zip(spots, glows):
        rr = int(r * w)
        d.ellipse(
            (int(cx * w) - rr, int(cy * h) - rr, int(cx * w) + rr, int(cy * h) + rr),
            fill=color + (alpha,),
        )
    glow = glow.filter(ImageFilter.GaussianBlur(w // 10))
    img = Image.alpha_composite(img, glow)

    # Grain prevents visible banding of the gradients once JPEG-compressed.
    rnd = random.Random(seed)
    noise = Image.new("L", (w // 2, h // 2))
    noise.putdata([rnd.randint(118, 138) for _ in range((w // 2) * (h // 2))])
    noise = noise.resize(size).convert("RGBA")
    noise.putalpha(10)
    img = Image.alpha_composite(img, noise)
    return img.convert("RGB")


def translucent_panel(size, radius, alpha):
    return rounded_rect(size, radius, fill=(255, 255, 255, alpha))


def write_textures():
    OUT.mkdir(parents=True, exist_ok=True)

    for name, (_, glows) in SKINS.items():
        background(glows).save(OUT / f"[bg-main]{name.lower()}.jpg", quality=92)

    # Colorized (white) shapes. Sizes are 2x the on-screen size of the
    # 800x600 grid so they stay sharp on 1080p and above.
    rounded_rect((300, 100), 18).save(OUT / "[main]button.png")
    rounded_rect((300, 300), 24).save(OUT / "[helper]buttonFade.png")
    rounded_rect((1320, 70), 16).save(OUT / "[main]mainBar.png")
    rounded_rect((800, 80), 18).save(OUT / "[main]selectbg.png")

    # Bottom bar: an accent pill on the left, a discreet dark strip elsewhere.
    rounded_rect((500, 60), 30, fill=(40, 120, 230, 255)).save(OUT / "[special]bar1.png")
    Image.new("RGBA", (1100, 60), (255, 255, 255, 40)).save(OUT / "[special]bar2.png")

    # Song selection: info card under the cover (rounded bottom corners only,
    # so it joins the square cover) and the left/right arrows.
    card = rounded_rect((400, 360), 24)
    card.paste(Image.new("RGBA", (400, 40), (255, 255, 255, 255)), (0, 0))
    card.save(OUT / "[main]songSelection2.png")

    arrows = Image.new("RGBA", (488, 400), (0, 0, 0, 0))
    for x0, pts in [(0, [(26, 14), (14, 0), (26, -14)]), (440, [(22, 14), (34, 0), (22, -14)])]:
        knob = rounded_rect((48, 72), 24, fill=(40, 120, 230, 255))
        d = ImageDraw.Draw(knob)
        d.polygon([(px, 36 + py) for px, py in pts], fill=(255, 255, 255, 255))
        arrows.alpha_composite(knob, (x0, 164))
    arrows.save(OUT / "[main]songSelection1.png")

    # Popup menus (song menu, jump-to): dark panel and rounded highlight.
    # rectangle.png replaces Modern's rectangle.jpg (saturated so that the
    # Colorized type turns it into the accent color).
    rounded_rect((540, 50), 12, fill=(40, 120, 230, 255)).save(OUT / "[helper]rectangle.png")
    for fname, size in [
        ("[interface]dialog_backgroundtop.png", (800, 400)),
        ("[interface]dialog_backgroundtop2.png", (800, 320)),
    ]:
        rounded_rect(size, 24, fill=(24, 28, 38, 245),
                     outline=(70, 80, 100, 255), width=2).save(OUT / fname)

    # Dialogs and popups: dark panels with a thin border. These are drawn with
    # Color = White / Type = Transparent, so the baked-in color is what shows.
    for fname, size in [
        ("[interface]dialog_background.png", (800, 400)),
        ("[interface]dialog_background2.png", (800, 400)),
        ("[menu]PopUpFg.png", (600, 400)),
    ]:
        rounded_rect(size, 28, fill=(24, 28, 38, 245),
                     outline=(70, 80, 100, 255), width=2).save(OUT / fname)

    # Sing screen: dark translucent lyrics bars and time bar.
    rounded_rect((1560, 170), 22, fill=(14, 17, 24, 200)).save(OUT / "[sing]textBar.png")
    rounded_rect((1560, 170), 22, fill=(14, 17, 24, 200)).save(OUT / "[sing]textBarDuet.png")
    rounded_rect((1560, 40), 20, fill=(38, 44, 58, 255)).save(OUT / "[sing]timeBarBG.png")


def write_skins():
    base = BASE_SKIN.read_text(encoding="utf-8")
    generated = {p.name for p in OUT.glob("[[]*")}

    def remap(match):
        key, value = match.group(1), match.group(2).strip()
        if value in generated:
            return f"{key}= {value}"
        as_png = value.rsplit(".", 1)[0] + ".png"
        if as_png in generated:
            return f"{key}= {as_png}"
        return f"{key}= ../Modern/{value}"

    textures = re.sub(r"^([^\s#/*;\[][^=]*?)=\s*(\[[^\n]*)$", remap, base, flags=re.M)

    for name, (color, _) in SKINS.items():
        bg = f"[bg-main]{name.lower()}.jpg"
        text = re.sub(r"\[bg-(main|load)\]blue\.jpg", bg, textures)
        text = re.sub(r"(= )\.\./Modern/(\[bg-main\]\w+\.jpg)", r"\1" + bg, text)
        text = re.sub(r"^\[Skin\][^\[]*", "", text, count=1, flags=re.S)
        header = f"[Skin]\nTheme=Clean\nName={name}\nColor={color}\nCreator=USVC\n\n"
        (OUT / f"{name}.ini").write_text(header + text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    write_textures()
    write_skins()
    print(f"Clean theme assets written to {OUT}")
