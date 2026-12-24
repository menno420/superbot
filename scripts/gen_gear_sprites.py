"""Draw the mining character, everything they can wear, and the backgrounds.

Output: ``disbot/assets/gear/``: ``base_character.png``, one sprite per piece of
gear, ``scene_0.png`` to ``scene_3.png`` (the mine, and one per Home level) and
``manifest.json``. Deterministic; rerun any time. A file with the same name
from another artist replaces a sprite without a code change.

Every piece is drawn on the doll itself (200 x 300 reference points) and then cut
out around its anchor, so it always fits the body.

Usage:  python3.10 scripts/gen_gear_sprites.py
"""

from __future__ import annotations

import json
import random
from collections.abc import Callable
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT_DIR = Path(__file__).resolve().parents[1] / "disbot" / "assets" / "gear"

RGB = tuple[int, int, int]
DOLL_SIZE = (200, 300)
SCENE_SIZE = (640, 400)
S = 8  # drawn this much larger, then shrunk: that gives smooth edges

TIERS: dict[str, RGB] = {
    "bronze": (190, 121, 62),
    "iron": (142, 150, 162),
    "silver": (205, 210, 220),
    "gold": (250, 200, 70),
    "diamond": (92, 222, 226),
}
STARTER: RGB = (150, 118, 86)
LINE: RGB = (38, 32, 40)
SKIN: RGB = (240, 196, 158)
HAIR: RGB = (110, 66, 40)
SHIRT: RGB = (196, 72, 60)
OVERALL: RGB = (62, 92, 148)
SHOE: RGB = (92, 62, 46)
WOOD: RGB = (140, 94, 56)


def _shade(color: RGB, factor: float) -> RGB:
    """Darker below 1, towards white above it."""
    if factor <= 1:
        return tuple(int(c * factor) for c in color)  # type: ignore[return-value]
    return tuple(int(c + (255 - c) * (factor - 1)) for c in color)  # type: ignore[return-value]


class Pen:
    """Draws in reference points on a large canvas."""

    def __init__(self) -> None:
        self.img = Image.new("RGBA", (DOLL_SIZE[0] * S, DOLL_SIZE[1] * S), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)

    @staticmethod
    def _p(points):
        return [(x * S, y * S) for x, y in points]

    def poly(self, points, fill: RGB, line: float = 2) -> None:
        pts = self._p(points)
        self.d.polygon(pts, fill=fill)
        if line:
            self.d.line(
                [*pts, pts[0], pts[1]], fill=LINE, width=int(line * S), joint="curve"
            )

    def oval(self, x0, y0, x1, y1, fill: RGB, line: float = 2) -> None:
        self.d.ellipse(
            (x0 * S, y0 * S, x1 * S, y1 * S),
            fill=fill,
            outline=LINE if line else None,
            width=int(line * S),
        )

    def box(
        self, x0, y0, x1, y1, fill: RGB, radius: float = 4, line: float = 2
    ) -> None:
        self.d.rounded_rectangle(
            (x0 * S, y0 * S, x1 * S, y1 * S),
            radius=radius * S,
            fill=fill,
            outline=LINE if line else None,
            width=int(line * S),
        )

    def limb(self, a, b, width: float, fill: RGB) -> None:
        """A thick line with round ends and an outline."""
        for w, color in ((width + 4, LINE), (width, fill)):
            self.d.line(self._p([a, b]), fill=color, width=int(w * S))
            for x, y in (a, b):
                r = w / 2
                self.oval(x - r, y - r, x + r, y + r, color, 0)

    def stroke(self, points, fill: RGB, width: float) -> None:
        self.d.line(self._p(points), fill=fill, width=int(width * S), joint="curve")

    def arc(self, x0, y0, x1, y1, start, end, fill: RGB, width: float) -> None:
        self.d.arc(
            (x0 * S, y0 * S, x1 * S, y1 * S),
            start,
            end,
            fill=fill,
            width=int(width * S),
        )


def draw_base(p: Pen) -> None:
    for x in (86, 114):
        p.limb((x, 180), (x, 246), 18, OVERALL)
        p.box(x - 14, 246, x + 14, 266, SHOE, 7)
    p.limb((76, 118), (54, 160), 15, SHIRT)
    p.limb((124, 118), (146, 160), 15, SHIRT)
    for x in (51, 149):
        p.oval(x - 9, 158, x + 9, 176, SKIN)
    p.box(72, 102, 128, 188, SHIRT, 14)
    p.box(80, 134, 120, 190, OVERALL, 6)
    for x in (84, 116):
        p.stroke([(x, 106), (x, 138)], OVERALL, 7)
        p.oval(x - 3, 137, x + 3, 143, TIERS["gold"], 1)
    p.box(90, 150, 110, 166, _shade(OVERALL, 0.8), 3, 1.5)
    p.oval(60, 28, 140, 108, SKIN)
    p.d.pieslice(
        (58 * S, 22 * S, 142 * S, 102 * S),
        182,
        358,
        fill=HAIR,
        outline=LINE,
        width=2 * S,
    )
    p.oval(64, 44, 100, 66, HAIR, 0)
    p.oval(98, 46, 136, 64, HAIR, 0)
    for x in (85, 115):
        p.oval(x - 5, 68, x + 5, 82, LINE, 0)
        p.oval(x - 3, 70, x + 1, 74, (255, 255, 255), 0)
        p.oval(
            x - 14 if x < 100 else x + 4,
            82,
            x - 4 if x < 100 else x + 14,
            88,
            (232, 160, 132),
            0,
        )
    p.arc(90, 78, 110, 94, 25, 155, LINE, 2.5)


# --- the characters (utils/characters.py) ----------------------------------
# A body, plus what a piece of gear replaces: ``hat`` goes when a helmet is worn,
# ``hand`` when a weapon is. ``back`` lies under everything.


def _face(p: Pen, *, brow: bool = False, eye: RGB = LINE) -> None:
    for x in (85, 115):
        p.oval(x - 5, 68, x + 5, 82, eye, 0)
        p.oval(x - 3, 70, x + 1, 74, (255, 255, 255), 0)
        cheek = x - 14 if x < 100 else x + 4
        p.oval(cheek, 82, cheek + 10, 88, (232, 160, 132), 0)
        if brow:
            left, right = (62, 65) if x < 100 else (65, 62)
            p.stroke([(x - 8, left), (x + 8, right)], LINE, 3)
    p.arc(90, 78, 110, 94, 25, 155, LINE, 2.5)


def _body(
    p: Pen,
    shirt: RGB,
    legs: RGB,
    shoe: RGB,
    *,
    wide: int = 0,
    robe: RGB | None = None,
) -> None:
    for x in (86, 114):
        p.limb((x, 180), (x, 246), 18, legs)
        p.box(x - 14, 246, x + 14, 266, shoe, 7)
    p.limb((76 - wide, 118), (54 - wide, 160), 15 + wide, shirt)
    p.limb((124 + wide, 118), (146 + wide, 160), 15 + wide, shirt)
    for x in (51 - wide, 149 + wide):
        p.oval(x - 9, 158, x + 9, 176, SKIN)
    p.box(72 - wide, 102, 128 + wide, 188, shirt, 14)
    if robe is not None:
        p.poly([(74, 170), (126, 170), (142, 250), (58, 250)], robe)


def _head(p: Pen, hair: RGB) -> None:
    p.oval(60, 28, 140, 108, SKIN)
    p.d.pieslice(
        (58 * S, 22 * S, 142 * S, 102 * S),
        182,
        358,
        fill=hair,
        outline=LINE,
        width=2 * S,
    )
    p.oval(64, 44, 100, 66, hair, 0)
    p.oval(98, 46, 136, 64, hair, 0)


RED, LEATHER = (176, 52, 48), (124, 82, 52)
GREEN, FOREST = (58, 120, 78), (44, 74, 58)
PURPLE, LILAC = (92, 72, 176), (140, 118, 222)
LINEN, HERB, BLOND = (238, 236, 226), (94, 170, 110), (214, 150, 82)


def draw_warrior_back(p: Pen) -> None:
    p.poly([(70, 104), (130, 104), (148, 236), (52, 236)], _shade(RED, 0.75))


def draw_warrior(p: Pen) -> None:
    _body(p, (198, 160, 120), (92, 74, 66), (74, 52, 42), wide=3)
    p.box(70, 112, 130, 186, LEATHER, 10)
    p.stroke([(76, 116), (124, 180)], _shade(LEATHER, 0.6), 7)
    p.box(68, 176, 132, 188, (74, 52, 42), 3)
    p.box(92, 174, 108, 190, TIERS["gold"], 3)
    p.oval(54, 98, 88, 126, TIERS["iron"])
    p.arc(60, 102, 82, 122, 200, 290, (235, 238, 242), 3)
    _head(p, (196, 120, 52))
    _face(p, brow=True)
    p.stroke([(70, 84), (78, 92)], (206, 120, 104), 3)


def draw_warrior_hat(p: Pen) -> None:
    p.stroke([(62, 58), (138, 58)], RED, 8)
    p.poly([(138, 56), (156, 50), (150, 66)], RED, 1.5)


def draw_scout_back(p: Pen) -> None:
    p.poly([(68, 104), (132, 104), (140, 214), (60, 214)], _shade(GREEN, 0.7))
    for x in (134, 141, 148):
        p.poly([(x - 4, 92), (x, 76), (x + 4, 92)], (236, 232, 220), 1)
        p.stroke([(x, 92), (x - 6, 124)], WOOD, 3)


def draw_scout(p: Pen) -> None:
    _body(p, GREEN, (86, 72, 60), (70, 50, 38))
    p.box(72, 168, 128, 178, (96, 62, 40), 3)
    p.box(104, 176, 122, 194, (120, 80, 50), 4, 1.5)
    p.stroke([(78, 106), (126, 168)], (96, 62, 40), 6)
    _head(p, (74, 48, 36))
    _face(p)
    p.poly([(66, 94), (134, 94), (122, 114), (78, 114)], GREEN, 1.5)


def draw_scout_hat(p: Pen) -> None:
    hood = [(62, 60), (56, 40), (78, 20), (106, 10), (136, 26), (146, 48), (138, 60)]
    p.poly([*hood, (120, 46), (100, 42), (80, 46)], FOREST)
    p.poly([(136, 30), (166, 14), (150, 42)], (222, 96, 72), 1.5)


def draw_mage(p: Pen) -> None:
    _body(p, PURPLE, PURPLE, (60, 44, 96), robe=PURPLE)
    p.stroke([(100, 108), (100, 248)], LILAC, 7)
    p.box(72, 164, 128, 174, TIERS["gold"], 3)
    for x, y in ((76, 220), (122, 204), (86, 238), (118, 234)):
        p.poly([(x, y - 6), (x + 4, y), (x, y + 6), (x - 4, y)], (255, 226, 120), 0)
    _head(p, (224, 226, 236))
    _face(p, eye=(56, 40, 110))


def draw_mage_hat(p: Pen) -> None:
    p.oval(40, 38, 160, 62, PURPLE)
    p.poly(
        [(64, 46), (82, 8), (112, 2), (150, 14), (118, 20), (136, 46)],
        PURPLE,
    )
    p.box(66, 38, 134, 48, TIERS["gold"], 3, 1.5)


def draw_mage_hand(p: Pen) -> None:
    p.limb((160, 74), (152, 262), 6, WOOD)
    p.oval(148, 50, 174, 76, (110, 220, 240))
    p.oval(154, 55, 162, 63, (232, 252, 255), 0)
    p.oval(145, 158, 163, 176, SKIN)


def draw_healer_back(p: Pen) -> None:
    p.box(58, 58, 142, 122, BLOND, 22)


def draw_healer(p: Pen) -> None:
    _body(p, LINEN, LINEN, (124, 92, 66), robe=LINEN)
    p.poly([(88, 104), (112, 104), (114, 250), (86, 250)], HERB, 1.5)
    p.box(95, 128, 105, 154, LINEN, 1, 0)
    p.box(87, 136, 113, 146, LINEN, 1, 0)
    p.box(72, 166, 128, 175, (150, 108, 66), 3)
    p.poly([(72, 174), (66, 160), (74, 164), (80, 158), (78, 174)], HERB, 1)
    p.box(60, 172, 84, 194, (150, 108, 66), 4)
    _head(p, BLOND)
    _face(p)


def draw_healer_hat(p: Pen) -> None:
    for x in range(66, 140, 14):
        y = 40 + abs(100 - x) * 0.12
        p.oval(x - 6, y, x + 6, y + 10, HERB, 1)


def draw_healer_hand(p: Pen) -> None:
    p.limb((160, 92), (154, 262), 6, (168, 120, 72))
    p.arc(142, 60, 178, 96, 150, 390, (168, 120, 72), 6)
    p.oval(153, 70, 167, 84, (120, 230, 140))
    p.oval(145, 158, 163, 176, SKIN)


def _crest(color: RGB) -> Callable:
    """A plume on the helmet, so a character stays itself in full gear."""

    def draw(p: Pen) -> None:
        p.poly(
            [(97, 20), (90, 6), (104, 0), (128, 4), (146, 22), (124, 14), (106, 20)],
            color,
        )

    return draw


CHARACTERS: dict[str, dict[str, Callable]] = {
    "warrior": {
        "back": draw_warrior_back,
        "body": draw_warrior,
        "hat": draw_warrior_hat,
        "crest": _crest(RED),
    },
    "scout": {
        "back": draw_scout_back,
        "body": draw_scout,
        "hat": draw_scout_hat,
        "crest": _crest(GREEN),
    },
    "mage": {
        "body": draw_mage,
        "hat": draw_mage_hat,
        "hand": draw_mage_hand,
        "crest": _crest(LILAC),
    },
    "healer": {
        "back": draw_healer_back,
        "body": draw_healer,
        "hat": draw_healer_hat,
        "hand": draw_healer_hand,
        "crest": _crest(LINEN),
    },
}


def _doll(draw: Callable) -> Image.Image:
    pen = Pen()
    draw(pen)
    return pen.img.resize(
        (DOLL_SIZE[0] * 2, DOLL_SIZE[1] * 2),
        Image.Resampling.LANCZOS,
    )


def draw_helmet(p: Pen, c: RGB) -> None:
    p.d.pieslice(
        (56 * S, 14 * S, 144 * S, 106 * S), 180, 360, fill=c, outline=LINE, width=2 * S
    )
    p.arc(66, 24, 134, 96, 200, 250, _shade(c, 1.6), 5)
    p.box(94, 14, 106, 60, _shade(c, 0.82), 4)
    p.box(50, 54, 150, 66, _shade(c, 0.9), 6)


def draw_chestplate(p: Pen, c: RGB) -> None:
    p.poly(
        [
            (72, 106),
            (88, 104),
            (100, 114),
            (112, 104),
            (128, 106),
            (130, 160),
            (120, 184),
            (80, 184),
            (70, 160),
        ],
        c,
    )
    p.stroke([(100, 116), (100, 182)], _shade(c, 0.7), 2)
    p.stroke([(78, 116), (76, 156)], _shade(c, 1.6), 4)
    p.arc(76, 134, 100, 154, 20, 160, _shade(c, 0.7), 2)
    p.arc(100, 134, 124, 154, 20, 160, _shade(c, 0.7), 2)
    for x in (68, 132):
        p.oval(x - 15, 100, x + 15, 128, _shade(c, 0.92))
        p.arc(x - 10, 104, x + 10, 124, 200, 290, _shade(c, 1.6), 3)


def draw_leggings(p: Pen, c: RGB) -> None:
    p.box(74, 176, 126, 192, _shade(c, 0.85), 4)
    p.box(94, 178, 106, 190, _shade(c, 1.4), 2, 1.5)
    for x in (86, 114):
        p.box(x - 12, 190, x + 12, 238, c, 5)
        p.oval(x - 9, 204, x + 9, 222, _shade(c, 1.25))


def draw_boots(p: Pen, c: RGB) -> None:
    for x, toe in ((86, -1), (114, 1)):
        p.box(x - 13, 230, x + 13, 262, c, 5)
        p.box(min(x - 14, x + toe * 20), 250, max(x + 14, x + toe * 20), 269, c, 8)
        p.box(x - 15, 228, x + 15, 238, _shade(c, 1.35), 4)


def draw_shield(p: Pen, c: RGB) -> None:
    outer = [(22, 136), (48, 128), (74, 136), (72, 172), (48, 202), (24, 172)]
    inner = [(30, 142), (48, 136), (66, 142), (64, 168), (48, 190), (32, 168)]
    p.poly(outer, _shade(c, 0.72))
    p.poly(inner, c, 0)
    p.poly([(48, 136), (66, 142), (64, 168), (48, 190)], _shade(c, 1.3), 0)
    p.oval(41, 154, 55, 168, _shade(c, 0.6))


def draw_sword(p: Pen, c: RGB) -> None:
    p.poly([(143, 150), (143, 88), (150, 74), (157, 88), (157, 150)], c)
    p.poly([(150, 80), (155, 90), (155, 149), (150, 149)], _shade(c, 1.45), 0)
    p.box(132, 148, 168, 158, _shade(c, 0.7), 4)
    p.box(146, 158, 154, 182, WOOD, 3)
    p.oval(144, 178, 156, 190, _shade(c, 0.8))
    p.oval(140, 160, 158, 175, SKIN)


def draw_pickaxe(p: Pen, c: RGB) -> None:
    """On the back: only what sticks out from behind the body shows."""
    p.limb((44, 86), (142, 196), 6, WOOD)
    p.poly(
        [
            (26, 132),
            (22, 104),
            (34, 80),
            (58, 66),
            (84, 62),
            (62, 78),
            (46, 92),
            (34, 110),
        ],
        c,
    )
    p.stroke([(30, 112), (40, 90), (62, 74)], _shade(c, 1.5), 2.5)


def draw_torch(p: Pen, c: RGB) -> None:
    p.box(167, 218, 175, 268, WOOD, 3)
    p.poly([(171, 180), (184, 206), (178, 222), (164, 222), (158, 206)], (255, 150, 50))
    p.poly(
        [(171, 196), (178, 210), (174, 220), (168, 220), (164, 210)], (255, 226, 120), 0
    )


def draw_lantern(p: Pen, c: RGB) -> None:
    p.arc(160, 206, 184, 232, 180, 360, LINE, 3)
    p.box(156, 222, 188, 266, c, 5)
    p.box(161, 230, 183, 257, (255, 226, 120), 4)
    p.oval(168, 236, 176, 252, (255, 250, 210), 0)


def draw_charm(p: Pen, c: RGB) -> None:
    p.arc(82, 92, 118, 124, 10, 170, _shade(TIERS["gold"], 0.8), 2.5)
    p.poly([(100, 118), (109, 128), (100, 140), (91, 128)], c)
    p.poly([(100, 121), (105, 128), (100, 129), (95, 128)], _shade(c, 1.6), 0)


# family: (draw, slot, anchor, scale). The cut-out is 256 * scale points wide and
# may not be more than 128, or the sprite would have to grow.
FAMILIES: dict[str, tuple[Callable, str, tuple[int, int], float]] = {
    "helmet": (draw_helmet, "helmet", (100, 58), 0.45),
    "chestplate": (draw_chestplate, "chestplate", (100, 143), 0.4),
    "leggings": (draw_leggings, "leggings", (100, 207), 0.3),
    "boots": (draw_boots, "boots", (100, 249), 0.35),
    "shield": (draw_shield, "shield", (48, 165), 0.33),
    "sword": (draw_sword, "weapon", (150, 132), 0.48),
}
# Gear without tiers in its name table; the anchors are DEFAULT_LAYOUT in
# utils/character_render.py.
SINGLES: dict[str, tuple[Callable, RGB, tuple[int, int], float]] = {
    "pickaxe": (draw_pickaxe, STARTER, (84, 130), 0.5),
    "iron_pickaxe": (draw_pickaxe, TIERS["iron"], (84, 130), 0.5),
    "gold_pickaxe": (draw_pickaxe, TIERS["gold"], (84, 130), 0.5),
    "diamond_pickaxe": (draw_pickaxe, TIERS["diamond"], (84, 130), 0.5),
    "torch": (draw_torch, STARTER, (172, 224), 0.4),
    "lantern": (draw_lantern, TIERS["iron"], (172, 224), 0.4),
    "diamond_lantern": (draw_lantern, TIERS["diamond"], (172, 224), 0.4),
    "lucky_charm": (draw_charm, (90, 200, 110), (100, 116), 0.2),
    "fishing_charm": (draw_charm, (90, 160, 240), (100, 116), 0.2),
    "anglers_charm": (draw_charm, (170, 120, 230), (100, 116), 0.2),
    "master_angler_charm": (draw_charm, (240, 110, 130), (100, 116), 0.2),
}


def _cut(
    draw: Callable, color: RGB, anchor: tuple[int, int], scale: float
) -> Image.Image:
    pen = Pen()
    draw(pen, color)
    half = 256 * scale / 2
    area = tuple(
        round(v * S)
        for v in (
            anchor[0] - half,
            anchor[1] - half,
            anchor[0] + half,
            anchor[1] + half,
        )
    )
    return pen.img.crop(area).resize((256, 256), Image.Resampling.LANCZOS)


# --- backgrounds ----------------------------------------------------------


def _glow(img: Image.Image, center, radius: int, color: RGB, strength: int) -> None:
    light = Image.new("RGBA", img.size, (*color, 0))
    x, y = center
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).ellipse(
        (x - radius, y - radius, x + radius, y + radius), fill=strength
    )
    light.putalpha(mask.filter(ImageFilter.GaussianBlur(radius // 2)))
    img.alpha_composite(light)


def draw_scene(level: int) -> Image.Image:
    """0 the mine, 1 a cabin, 2 a stone keep, 3 a grand hall."""
    w, h = SCENE_SIZE
    k = 2
    img = Image.new("RGBA", (w * k, h * k))
    d = ImageDraw.Draw(img)
    rng = random.Random(level)
    floor = 330

    def box(x0, y0, x1, y1, fill, r=0):
        d.rounded_rectangle((x0 * k, y0 * k, x1 * k, y1 * k), radius=r * k, fill=fill)

    if level == 0:
        box(0, 0, w, h, (44, 46, 62))
        for side in (0, 1):
            for depth, tone in ((190, 0.86), (130, 0.7), (70, 0.52)):
                points = [(0, 0)]
                for y in range(0, h + 40, 40):
                    points.append((depth + rng.randint(-22, 22), y))
                points.append((0, h))
                if side:
                    points = [(w - x, y) for x, y in points]
                d.polygon(
                    [(x * k, y * k) for x, y in points], fill=_shade((58, 60, 80), tone)
                )
        for x in range(150, 500, 36):
            length = rng.randint(14, 46)
            d.polygon(
                [(x * k, 0), ((x + 30) * k, 0), ((x + 15) * k, length * k)],
                fill=(36, 38, 52),
            )
        for _ in range(14):
            x, y = (
                rng.choice((rng.randint(20, 150), rng.randint(490, 620))),
                rng.randint(60, 300),
            )
            color = rng.choice(
                (TIERS["gold"], TIERS["diamond"], TIERS["bronze"], TIERS["silver"])
            )
            d.polygon(
                [
                    (x * k, (y - 6) * k),
                    ((x + 6) * k, y * k),
                    (x * k, (y + 6) * k),
                    ((x - 5) * k, y * k),
                ],
                fill=color,
            )
        box(0, floor, w, h, (74, 66, 68))
        for _ in range(16):
            x, y, r = rng.randint(0, w), rng.randint(floor + 8, h), rng.randint(4, 12)
            d.ellipse(
                ((x - r) * k, (y - r // 2) * k, (x + r) * k, (y + r // 2) * k),
                fill=(94, 84, 84),
            )
    elif level == 1:
        for y in range(0, floor, 33):
            box(0, y, w, y + 31, _shade((150, 102, 64), 0.92 + 0.08 * (y % 2)))
            box(0, y + 31, w, y + 33, (96, 62, 40))
        for x in (90, 550):
            box(x - 58, 70, x + 58, 190, (92, 58, 38), 6)
            box(x - 48, 80, x + 48, 180, (134, 196, 226), 3)
            box(x - 3, 80, x + 3, 180, (92, 58, 38))
            box(x - 48, 127, x + 48, 133, (92, 58, 38))
        box(0, floor, w, h, (118, 76, 48))
        for x in range(0, w, 80):
            box(x, floor, x + 2, h, (88, 56, 36))
    elif level == 2:
        box(0, 0, w, h, (70, 78, 90))
        for row, y in enumerate(range(0, floor, 36)):
            for x in range(-40 if row % 2 else 0, w, 80):
                box(
                    x + 2,
                    y + 2,
                    x + 78,
                    y + 34,
                    _shade((116, 126, 140), rng.uniform(0.86, 1.0)),
                    4,
                )
        for x in (100, 540):
            d.pieslice(
                ((x - 34) * k, 70 * k, (x + 34) * k, 138 * k),
                180,
                360,
                fill=(40, 52, 82),
            )
            box(x - 34, 103, x + 34, 200, (40, 52, 82))
        box(0, floor, w, h, (84, 88, 98))
    else:
        box(0, 0, w, h, (66, 48, 108))
        for x in (40, 160, 480, 600):
            box(x - 22, 0, x + 22, floor, (206, 192, 170))
            box(x - 14, 0, x - 6, floor, (232, 222, 204))
            box(x - 32, floor - 24, x + 32, floor, (176, 160, 138), 4)
        for x in (100, 540):
            d.polygon(
                [
                    ((x - 28) * k, 40 * k),
                    ((x + 28) * k, 40 * k),
                    ((x + 28) * k, 200 * k),
                    (x * k, 230 * k),
                    ((x - 28) * k, 200 * k),
                ],
                fill=(188, 48, 62),
            )
            d.ellipse(
                ((x - 14) * k, 100 * k, (x + 14) * k, 128 * k), fill=TIERS["gold"]
            )
        box(0, floor, w, h, (120, 92, 84))
        d.polygon(
            [
                (230 * k, floor * k),
                (410 * k, floor * k),
                (470 * k, h * k),
                (170 * k, h * k),
            ],
            fill=(166, 40, 56),
        )
    _glow(img, (w * k // 2, 200 * k), 190 * k, (255, 226, 170), 90)
    return img.resize(SCENE_SIZE, Image.Resampling.LANCZOS).convert("RGB")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    _doll(draw_base).save(OUT_DIR / "base_character.png", optimize=True)
    for name, parts in CHARACTERS.items():
        for part, draw in parts.items():
            _doll(draw).save(OUT_DIR / f"character_{name}_{part}.png", optimize=True)
    for level in range(4):
        draw_scene(level).save(OUT_DIR / f"scene_{level}.png", optimize=True)
    manifest: dict[str, object] = {
        "provenance": (
            "Drawn by scripts/gen_gear_sprites.py. A file with the same name "
            "replaces a sprite; the manifest stays."
        ),
        "reference_canvas": list(DOLL_SIZE),
        "base_character": "base_character.png",
        "tier_palettes": {tier: list(rgb) for tier, rgb in TIERS.items()},
        "families": {},
    }
    for family, (draw, slot, anchor, scale) in FAMILIES.items():
        _cut(draw, STARTER, anchor, scale).save(
            OUT_DIR / f"{family}.png", optimize=True
        )
        tiers: dict[str, str] = {}
        for tier, color in TIERS.items():
            name = f"{family}_{tier}.png"
            _cut(draw, color, anchor, scale).save(OUT_DIR / name, optimize=True)
            tiers[tier] = name
        manifest["families"][family] = {  # type: ignore[index]
            "slot": slot,
            "base": f"{family}.png",
            "tiers": tiers,
            "anchor": list(anchor),
            "scale": scale,
        }
    for item, (draw, color, anchor, scale) in SINGLES.items():
        _cut(draw, color, anchor, scale).save(OUT_DIR / f"{item}.png", optimize=True)
    (OUT_DIR / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"wrote {len(list(OUT_DIR.glob('*.png')))} pictures + manifest.json")


if __name__ == "__main__":
    main()
