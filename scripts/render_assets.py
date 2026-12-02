#!/usr/bin/env python3
"""Generate the SenOS artwork: wallpapers and the terminal logo.

Everything is original and procedural, so it can be rebuilt at any size:

    python3 scripts/render_assets.py

Needs ``rsvg-convert`` and Pillow. The generated files are committed, so
building the ISO does not require this script.
"""

from __future__ import annotations

import io
import random
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
SHARE = ROOT / "rootfs/common/usr/share/senos"

PETAL = "M0 0C-30-22-31-76 0-112C31-76 30-22 0 0Z"
WIDTH, HEIGHT, HORIZON = 3840, 2160, 1260


@dataclass(frozen=True)
class Theme:
    sky: tuple[str, str, str]
    glow: str
    water: tuple[str, str]
    sun: str
    ridge: tuple[str, str]
    bloom_opacity: float


THEMES = {
    "dawn": Theme(
        ("#06191f", "#0e3b42", "#6d5a6c"),
        "#f7a9a0",
        ("#17464a", "#041518"),
        "#f9dc8f",
        ("#123b40", "#0b2b30"),
        1.0,
    ),
    "night": Theme(
        ("#020b10", "#06202a", "#17414b"),
        "#4f8f9c",
        ("#0a2b33", "#010a0d"),
        "#cfe8e4",
        ("#0a2a30", "#061c21"),
        0.82,
    ),
}


def lotus(x: float, y: float, scale: float, opacity: float = 1.0) -> str:
    def petal(fill: str, angle: float, size: float) -> str:
        transform = f"rotate({angle}) scale({size})"
        return f'<path d="{PETAL}" fill="{fill}" transform="{transform}"/>'

    petals = "".join(
        [
            petal("#9c2f60", -94, 0.78),
            petal("#9c2f60", 94, 0.78),
            petal("#b93b70", -70, 0.98),
            petal("#b93b70", 70, 0.98),
            petal("url(#mid)", -40, 1.14),
            petal("url(#mid)", 40, 1.14),
            petal("url(#front)", -13, 1.22),
            petal("url(#front)", 13, 1.22),
            '<ellipse cy="-12" rx="30" ry="13" fill="#f5d06f"/>',
            petal("url(#front)", -62, 0.62),
            petal("url(#front)", 62, 0.62),
        ]
    )
    return f'<g transform="translate({x} {y}) scale({scale})" opacity="{opacity}">{petals}</g>'


def bud(x: float, y: float, scale: float, lean: float, opacity: float) -> str:
    return (
        f'<g transform="translate({x} {y}) rotate({lean}) scale({scale})" opacity="{opacity}">'
        f'<path d="{PETAL}" fill="#b93b70" transform="rotate(-16) scale(.92)"/>'
        f'<path d="{PETAL}" fill="#b93b70" transform="rotate(16) scale(.92)"/>'
        f'<path d="{PETAL}" fill="url(#mid)"/></g>'
    )


def stem(x1: float, y1: float, x2: float, y2: float, width: float) -> str:
    bend = (x1 + x2) / 2 + (y2 - y1) * 0.12
    return (
        f'<path d="M{x1} {y1}Q{bend} {(y1 + y2) / 2} {x2} {y2}" fill="none" '
        f'stroke="#2b6a52" stroke-width="{width}" stroke-linecap="round"/>'
    )


def pad(x: float, y: float, radius: float, turn: float, fill: str, opacity: float = 1.0) -> str:
    """A lily pad seen at a low angle: a flattened disc with a notch."""
    ry = radius * 0.26
    rim = (
        f"M0 0L{radius * 0.94:.1f} {-ry * 0.34:.1f}"
        f"A{radius} {ry} 0 1 1 {radius * 0.78:.1f} {-ry * 0.62:.1f}Z"
    )
    veins = "".join(
        f'<path d="M0 0L{dx * radius:.1f} {dy * ry:.1f}" stroke="#8fd6ae" '
        f'stroke-opacity=".16" stroke-width="{max(radius * 0.008, 1):.1f}"/>'
        for dx, dy in ((-0.9, 0.1), (-0.55, 0.72), (0.1, 0.9), (0.6, 0.66), (-0.5, -0.74))
    )
    return (
        f'<g transform="translate({x} {y}) rotate({turn})" opacity="{opacity}">'
        f'<path d="{rim}" fill="#031a17" opacity=".45" transform="translate(0 {ry * 0.16:.1f})"/>'
        f'<path d="{rim}" fill="{fill}"/>{veins}</g>'
    )


def ripples(theme: Theme, rng: random.Random) -> str:
    lines = []
    for index in range(150):
        depth = (index / 150) ** 1.5
        y = HORIZON + 14 + depth * (HEIGHT - HORIZON - 30) + rng.uniform(-6, 6)
        length = rng.uniform(60, 240) * (0.5 + depth * 2.2)
        x = rng.uniform(-100, WIDTH)
        lines.append(
            f'<rect x="{x:.0f}" y="{y:.0f}" width="{length:.0f}" height="{1.5 + depth * 4:.1f}" '
            f'rx="3" fill="#bfe6dc" opacity="{rng.uniform(0.03, 0.10):.3f}"/>'
        )
    sun_x = 1180
    for index in range(34):
        depth = index / 34
        y = HORIZON + 10 + depth**1.25 * 620
        length = (300 - depth * 190) * rng.uniform(0.55, 1.15)
        x = sun_x - length / 2 + rng.uniform(-36, 36)
        lines.append(
            f'<rect x="{x:.0f}" y="{y:.0f}" width="{length:.0f}" height="{4 + depth * 5:.1f}" '
            f'rx="4" fill="{theme.sun}" opacity="{0.42 * (1 - depth) + 0.04:.3f}"/>'
        )
    return "".join(lines)


def wallpaper(theme: Theme) -> str:
    rng = random.Random(7)
    top, middle, low = theme.sky
    ridge_far, ridge_near = theme.ridge
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
        f'viewBox="0 0 {WIDTH} {HEIGHT}">',
        "<defs>",
        '<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{top}"/><stop offset=".62" stop-color="{middle}"/>'
        f'<stop offset="1" stop-color="{low}"/></linearGradient>',
        '<linearGradient id="water" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{theme.water[0]}"/>'
        f'<stop offset="1" stop-color="{theme.water[1]}"/></linearGradient>',
        '<radialGradient id="glow">'
        f'<stop offset="0" stop-color="{theme.glow}" stop-opacity=".75"/>'
        f'<stop offset=".45" stop-color="{theme.glow}" stop-opacity=".22"/>'
        f'<stop offset="1" stop-color="{theme.glow}" stop-opacity="0"/></radialGradient>',
        '<linearGradient id="front" x1="0" y1="1" x2="0" y2="0">'
        '<stop offset="0" stop-color="#e4578d"/><stop offset=".55" stop-color="#f891b4"/>'
        '<stop offset="1" stop-color="#ffd3e1"/></linearGradient>',
        '<linearGradient id="mid" x1="0" y1="1" x2="0" y2="0">'
        '<stop offset="0" stop-color="#b93b70"/><stop offset="1" stop-color="#f27aa5"/>'
        "</linearGradient>",
        "</defs>",
        f'<rect width="{WIDTH}" height="{HORIZON}" fill="url(#sky)"/>',
        f'<ellipse cx="1180" cy="{HORIZON}" rx="1500" ry="620" fill="url(#glow)"/>',
        f'<circle cx="1180" cy="{HORIZON - 96}" r="92" fill="{theme.sun}"/>',
        # Distant banks
        f'<path d="M0 {HORIZON}V1150C260 1096 470 1190 760 1180'
        f'C1000 1172 1120 1222 1420 {HORIZON}Z" fill="{ridge_far}"/>',
        f'<path d="M1560 {HORIZON}C1900 1190 2140 1214 2420 1136C2760 1042 2990 1140 3250 1104'
        f'C3500 1070 3690 1110 3840 1078V{HORIZON}Z" fill="{ridge_far}"/>',
        f'<path d="M2300 {HORIZON}C2600 1222 2830 1240 3080 1196C3350 1150 3600 1210 3840 1182'
        f'V{HORIZON}Z" fill="{ridge_near}"/>',
        f'<rect y="{HORIZON}" width="{WIDTH}" height="{HEIGHT - HORIZON}" fill="url(#water)"/>',
        ripples(theme, rng),
    ]
    far = [(430, 1330, 74), (640, 1372, 52), (2140, 1318, 60), (2330, 1352, 90), (3480, 1334, 66)]
    # The reflection lies on the water, so the lily pads are painted over it.
    parts.append(
        f'<g transform="translate(0 3500) scale(1 -1)" opacity=".13">{lotus(2860, 1750, 3.3)}</g>'
    )
    parts += [pad(x, y, r, rng.uniform(-3, 3), "#1d5448", 0.85) for x, y, r in far]
    parts += [
        bud(2255, 1330, 0.5, 4, 0.8 * theme.bloom_opacity),
        pad(250, 1830, 360, -2, "#17503f"),
        pad(760, 2010, 250, 3, "#1f6a4e"),
        pad(1960, 1900, 190, -4, "#1b5b45"),
        pad(3420, 1940, 420, 2, "#1d6149"),
        pad(2520, 1800, 330, -1, "#24795a"),
        pad(3100, 1650, 210, 4, "#1c5a46"),
        stem(2880, 1850, 2860, 1590, 26),
        lotus(2860, 1600, 3.3, theme.bloom_opacity),
        stem(3390, 1930, 3470, 1520, 18),
        bud(3470, 1528, 1.45, 11, theme.bloom_opacity),
        stem(2390, 1800, 2350, 1668, 11),
        bud(2350, 1675, 0.8, -13, 0.95 * theme.bloom_opacity),
        pad(2900, 1965, 300, -3, "#2a8763"),
        "</svg>",
    ]
    return "".join(parts) + "\n"


def logo_lines(columns: int = 34) -> list[str]:
    """Draw the logo mark with half blocks, using fastfetch colour slots."""
    colours = {
        (253, 165, 195): 1,
        (228, 87, 141): 2,
        (185, 59, 112): 3,
        (245, 208, 111): 4,
        (76, 167, 122): 5,
    }
    hexes = {slot: "#{:02x}{:02x}{:02x}".format(*rgb) for rgb, slot in colours.items()}

    def petal(slot: int, transform: str) -> str:
        return f'<path d="{PETAL}" fill="{hexes[slot]}" transform="{transform}"/>'

    view_x, view_y, view_w, view_h = 36, 42, 184, 174
    rows = round(view_h / view_w * columns / 2)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view_x} {view_y} {view_w} {view_h}" '
        'shape-rendering="crispEdges">'
        f'<ellipse cx="128" cy="199" rx="88" ry="15" fill="{hexes[5]}"/>'
        '<g transform="translate(128 188)">'
        + petal(3, "rotate(-74)")
        + petal(3, "rotate(74)")
        + petal(2, "rotate(-40) scale(1.14)")
        + petal(2, "rotate(40) scale(1.14)")
        + petal(1, "scale(1.3)")
        + f'<ellipse cy="-9" rx="27" ry="13" fill="{hexes[4]}"/></g></svg>'
    )
    sample = 8
    png = subprocess.run(
        ["rsvg-convert", "-w", str(columns * sample), "-h", str(rows * 2 * sample), "-a"],
        input=svg.encode(),
        capture_output=True,
        check=True,
    ).stdout
    image = Image.open(io.BytesIO(png)).convert("RGBA")
    canvas = Image.new("RGBA", (columns * sample, rows * 2 * sample))
    canvas.paste(image, ((canvas.width - image.width) // 2, 0))

    def classify(column: int, row: int) -> int:
        counts: dict[int, int] = {}
        for x in range(column * sample, (column + 1) * sample):
            for y in range(row * sample, (row + 1) * sample):
                r, g, b, a = canvas.getpixel((x, y))
                if a < 128:
                    continue
                nearest = min(
                    colours,
                    key=lambda c: (c[0] - r) ** 2 + (c[1] - g) ** 2 + (c[2] - b) ** 2,
                )
                counts[colours[nearest]] = counts.get(colours[nearest], 0) + 1
        if sum(counts.values()) < sample * sample * 0.42:
            return 0
        return max(counts, key=counts.__getitem__)

    lines = []
    for row in range(rows):
        text, current = "", 0
        for column in range(columns):
            upper, lower = classify(column, row * 2), classify(column, row * 2 + 1)
            if upper and lower:
                glyph, slot = "█", upper if upper == lower else max(upper, lower)
            elif upper:
                glyph, slot = "▀", upper
            elif lower:
                glyph, slot = "▄", lower
            else:
                glyph, slot = " ", 0
            if slot and slot != current:
                text += f"${slot}"
                current = slot
            text += glyph
        lines.append(text.rstrip())
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return lines


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    wallpapers = SHARE / "wallpapers"
    wallpapers.mkdir(parents=True, exist_ok=True)
    for name, theme in THEMES.items():
        source = ASSETS / f"senos-{name}.svg"
        source.write_text(wallpaper(theme), encoding="utf-8")
        target = wallpapers / f"senos-{name}.png"
        subprocess.run(
            ["rsvg-convert", "-w", "2560", "-h", "1440", "-o", str(target), str(source)],
            check=True,
        )
        with Image.open(target) as image:
            image.convert("RGB").save(target, optimize=True)
        print(f"{target.relative_to(ROOT)}  {target.stat().st_size // 1024} KB")
    logo = SHARE / "fastfetch/logo.txt"
    logo.parent.mkdir(parents=True, exist_ok=True)
    logo.write_text("\n".join(logo_lines()) + "\n", encoding="utf-8")
    print(logo.relative_to(ROOT))


if __name__ == "__main__":
    main()
