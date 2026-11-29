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

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
THEMES = ROOT / "game" / "themes"
OUT = THEMES / "Clean"
BASE_SKIN = THEMES / "Modern" / "Blue.ini"
FONT_BOLD = ROOT / "game" / "fonts" / "NotoSans" / "GoNotoKurrent-Bold.ttf"

# Supersampling factor used to get smooth anti-aliased rounded corners.
SS = 4

# Skins: name -> (system color used for ColorDark/Light/Lightest, glow colors)
SKINS = {
    "Midnight": ("Blue", [(40, 110, 220), (20, 170, 190)]),
    "Aurora":   ("Violet", [(140, 60, 220), (220, 60, 150)]),
    "Forest":   ("Green", [(30, 150, 90), (20, 140, 160)]),
    "Ember":    ("Orange", [(220, 100, 40), (200, 50, 70)]),
}

# skin keys that don't exist in Modern (legend key for "O: sort songs")
EXTRA_TEXTURES = {"ButtonO": "[button]o.png"}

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

    # Tiles, rows and select slides. These are drawn as 9-slice (theme keys
    # Slice = 8 / SliceTex = 16): the 16px corners keep a fixed size on screen
    # and only edges and center stretch. Slightly translucent fill with an
    # opaque 2px rim, multiplied by the tile color.
    tile = rounded_rect((64, 64), 16, fill=(255, 255, 255, 225),
                        outline=(255, 255, 255, 255), width=2)
    for fname in ["[main]button.png", "[helper]buttonFade.png",
                  "[main]mainBar.png", "[main]selectbg.png"]:
        tile.save(OUT / fname)

    # Bottom bar: one continuous translucent strip. bar1 (breadcrumb part)
    # ends with a 4px accent divider (Colorized, so the divider takes the
    # skin color); drawn as 9-slice with Slice = 2 / SliceTex = 4.
    bar1 = Image.new("RGBA", (64, 64), (255, 255, 255, 40))
    bar1.paste(Image.new("RGBA", (4, 64), (40, 120, 230, 255)), (60, 0))
    bar1.save(OUT / "[special]bar1.png")
    Image.new("RGBA", (64, 64), (255, 255, 255, 40)).save(OUT / "[special]bar2.png")

    # Song selection: info card under the cover (rounded bottom corners only,
    # so it joins the square cover), 9-slice like the tiles.
    card = rounded_rect((64, 64), 16)
    card.paste(Image.new("RGBA", (64, 32), (255, 255, 255, 255)), (0, 0))
    card.save(OUT / "[main]songSelection2.png")

    arrows = Image.new("RGBA", (488, 400), (0, 0, 0, 0))
    for x0, pts in [(0, [(26, 14), (14, 0), (26, -14)]), (440, [(22, 14), (34, 0), (22, -14)])]:
        knob = rounded_rect((48, 72), 24, fill=(40, 120, 230, 255))
        d = ImageDraw.Draw(knob)
        d.polygon([(px, 36 + py) for px, py in pts], fill=(255, 255, 255, 255))
        arrows.alpha_composite(knob, (x0, 164))
    arrows.save(OUT / "[main]songSelection1.png")

    # Song list rows (Colorized): selected row opaque, other rows faint.
    rounded_rect((64, 64), 16, fill=(40, 120, 230, 255)).save(OUT / "[main]songSelection5.png")
    rounded_rect((64, 64), 16, fill=(40, 120, 230, 70)).save(OUT / "[main]songSelection4.png")

    # Popup menus (song menu, jump-to): dark panel and rounded highlight.
    # rectangle.png replaces Modern's rectangle.jpg (saturated so that the
    # Colorized type turns it into the accent color).
    rounded_rect((64, 64), 16, fill=(40, 120, 230, 255)).save(OUT / "[helper]rectangle.png")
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
        ("[menu]popUpFG.png", (600, 400)),
    ]:
        rounded_rect(size, 28, fill=(24, 28, 38, 245),
                     outline=(70, 80, 100, 255), width=2).save(OUT / fname)

    # Sing screen: dark translucent lyrics bars and time bar.
    rounded_rect((1560, 170), 22, fill=(14, 17, 24, 200)).save(OUT / "[sing]textBar.png")
    rounded_rect((1560, 170), 22, fill=(14, 17, 24, 200)).save(OUT / "[sing]textBarDuet.png")
    rounded_rect((1560, 40), 20, fill=(38, 44, 58, 255)).save(OUT / "[sing]timeBarBG.png")


def capsule_parts(fill, outline, size=64):
    """Left cap, middle and right cap of a flat capsule (notes are drawn as
    left + stretched middle + right). Saturated colors are needed because
    note textures are Colorized (the hue is replaced by the player color)."""
    big = rounded_rect((size * 2, size), size // 2 - 4, fill=fill, outline=outline, width=3)
    # leave a small transparent margin above and below the note
    full = Image.new("RGBA", (size * 2, size), (0, 0, 0, 0))
    full.alpha_composite(big.resize((size * 2, size - 8)), (0, 4))
    half = size // 2
    left = full.crop((0, 0, half, size))
    right = full.crop((size * 2 - half, 0, size * 2, size))
    mid = full.crop((size - half, 0, size + half, size))
    return left, mid, right


def write_sing_textures():
    # notes to sing (player color) and already sung notes (lighter)
    for prefix, fill, outline in [
        ("notes", (40, 120, 230, 255), (20, 70, 160, 255)),
        ("notesPlain", (170, 180, 200, 255), (110, 120, 140, 255)),
    ]:
        left, mid, right = capsule_parts(fill, outline)
        left.save(OUT / f"[sing]{prefix}Left.png")
        mid.save(OUT / f"[sing]{prefix}Mid.png")
        right.save(OUT / f"[sing]{prefix}Right.png")

    # soft glow behind sung notes
    glow = Image.new("RGBA", (128, 64), (0, 0, 0, 0))
    ImageDraw.Draw(glow).rounded_rectangle((16, 14, 112, 50), radius=18, fill=(40, 120, 230, 150))
    glow = glow.filter(ImageFilter.GaussianBlur(6))
    glow.crop((0, 0, 32, 64)).save(OUT / "[sing]notesBgLeft.png")
    glow.crop((48, 0, 80, 64)).save(OUT / "[sing]notesBgMid.png")
    glow.crop((96, 0, 128, 64)).save(OUT / "[sing]notesBgRight.png")

    # score box and line rating popup ("great!", "awful!"): Colorized
    rounded_rect((256, 96), 16, fill=(40, 120, 230, 255)).save(OUT / "[sing]scoreBg.png")
    rounded_rect((256, 90), 22, fill=(40, 190, 90, 255)).save(OUT / "[sing]lineBonusPopUp.png")

    # rating meter under the score (drawn as is): dark track, thin frame
    rounded_rect((256, 32), 8, fill=(30, 35, 46, 255)).save(OUT / "[sing]singBarBack.png")
    rounded_rect((256, 32), 8, fill=(0, 0, 0, 0), outline=(255, 255, 255, 70), width=2).save(OUT / "[sing]singBarFront.png")

    # score screen: flat translucent column instead of the glass tube
    rounded_rect((256, 768), 28, fill=(255, 255, 255, 18),
                 outline=(255, 255, 255, 60), width=3).save(OUT / "[score]glass_box.png")


def write_score_textures():
    """Score screen bars and legend boxes (Colorized: the player color replaces
    the hue, the three shades are kept through saturation/value)."""
    shades = {"dark": (25, 80, 180, 255), "light": (45, 130, 235, 255),
              "lightest": (110, 185, 255, 255)}

    def top_rounded(size, radius, fill):
        img = rounded_rect(size, radius, fill=fill)
        w, h = size
        img.paste(Image.new("RGBA", (w, h - radius), fill), (0, radius))
        return img

    for name, fill in shades.items():
        Image.new("RGBA", (128, 32), fill).save(OUT / f"[score]level_{name}.png")
        top_rounded((128, 16), 8, fill).save(OUT / f"[score]level_{name}_round.png")
        rounded_rect((64, 64), 14, fill=fill).save(OUT / f"[score]bar_box_{name}.png")
    Image.new("RGBA", (128, 32), shades["light"]).save(OUT / "[score]level.png")
    top_rounded((128, 16), 8, shades["light"]).save(OUT / "[score]levelRound.png")
    top_rounded((128, 32), 12, shades["light"]).save(OUT / "[score]endcap.png")

    # player badge behind "P1".."P6" (Colorized) and the separator lines.
    # Modern's skin refers to "[score]line.png" while the file is "Line.png",
    # which only works on case-insensitive file systems: Clean ships its own.
    rounded_rect((64, 64), 14, fill=(40, 120, 230, 255)).save(OUT / "[sing]p.png")
    line = Image.new("RGBA", (256, 8), (255, 255, 255, 0))
    line.paste(Image.new("RGBA", (256, 2), (255, 255, 255, 200)), (0, 3))
    line.save(OUT / "[score]line.png")


def keycap(size, label=None, draw_glyph=None):
    """Flat outlined key used in the bottom legend (white, tinted by the theme)."""
    w, h = size
    img = rounded_rect((w, h), max(6, h // 5), fill=(255, 255, 255, 28),
                       outline=(255, 255, 255, 230), width=max(2, h // 22))
    d = ImageDraw.Draw(img)
    if label:
        font_size = int(h * (0.42 if len(label) <= 2 else 0.34))
        font = ImageFont.truetype(str(FONT_BOLD), font_size)
        d.text((w / 2, h / 2), label, font=font, fill=(255, 255, 255, 255), anchor="mm")
    if draw_glyph:
        draw_glyph(d, w, h)
    return img


def write_key_textures():
    labels = {"13": "1..3", "alt": "Alt", "az": "a..z", "c": "C", "del": "Del",
              "esc": "Esc", "ins": "Ins", "j": "J", "m": "M", "p": "P", "o": "O"}
    for name, label in labels.items():
        keycap((64, 60), label).save(OUT / f"[button]{name}.png")

    def enter_glyph(d, w, h):
        c = (255, 255, 255, 255)
        t = max(4, w // 18)
        d.line([(w * 0.68, h * 0.28), (w * 0.68, h * 0.62), (w * 0.32, h * 0.62)], fill=c, width=t)
        d.polygon([(w * 0.24, h * 0.62), (w * 0.38, h * 0.50), (w * 0.38, h * 0.74)], fill=c)

    def navi_glyph(d, w, h):
        c = (255, 255, 255, 255)
        cx, cy, a = w / 2, h / 2, h * 0.13
        for dx, dy in [(0, -1), (0, 1), (-1, 0), (1, 0)]:
            px, py = cx + dx * h * 0.25, cy + dy * h * 0.25
            if dx == 0:
                pts = [(px - a, py - dy * a * 0.7), (px + a, py - dy * a * 0.7), (px, py + dy * a * 0.9)]
            else:
                pts = [(px - dx * a * 0.7, py - a), (px - dx * a * 0.7, py + a), (px + dx * a * 0.9, py)]
            d.polygon(pts, fill=c)

    keycap((128, 120), draw_glyph=enter_glyph).save(OUT / "[button]enter.png")
    keycap((128, 120), draw_glyph=navi_glyph).save(OUT / "[button]navi.png")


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

    # textures Clean adds on top of Modern's skin keys
    extra = "".join(f"{k} = {v}\n" for k, v in EXTRA_TEXTURES.items())
    textures = textures.replace("[Textures]\n", "[Textures]\n" + extra, 1)

    for name, (color, _) in SKINS.items():
        bg = f"[bg-main]{name.lower()}.jpg"
        text = re.sub(r"\[bg-(main|load)\]blue\.jpg", bg, textures)
        text = re.sub(r"(= )\.\./Modern/(\[bg-main\]\w+\.jpg)", r"\1" + bg, text)
        text = re.sub(r"^\[Skin\][^\[]*", "", text, count=1, flags=re.S)
        header = f"[Skin]\nTheme=Clean\nName={name}\nColor={color}\nCreator=USVC\n\n"
        (OUT / f"{name}.ini").write_text(header + text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    write_textures()
    write_sing_textures()
    write_score_textures()
    write_key_textures()
    write_skins()
    print(f"Clean theme assets written to {OUT}")
