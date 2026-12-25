"""Backgrounds for the bot's pictures: drawn in code, painted, or made for a server.

A scene is a name, colours that fit it and a function that paints it. To add
one, write the function and one line in :data:`SCENES`; the style menu for
server owners, the quizzes and the leaderboards pick it up from that table.

Drawing one takes a moment, so every size is painted once and then copied. The
art is the bot's own: no files, and nobody else's pictures.
"""

from __future__ import annotations

import io
import logging
import math
import random
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from utils.card_render import RGB, CardCanvas, Theme, load_font

logger = logging.getLogger("bot.utils.scenes")

_FILES = Path(__file__).resolve().parent.parent / "assets" / "scenes"

# Pillow is imported inside the functions, like in every renderer of the bot.
Paint = Callable[[int, int], Any]


@dataclass(frozen=True)
class Scene:
    """One background."""

    key: str
    label: str
    emoji: str
    accent: RGB
    paint: Paint
    guild_id: int = 0  # the server that had it made; 0 for the bot's own

    @property
    def theme(self) -> Theme:
        return Theme(
            name=self.key,
            bg=(16, 18, 28),
            panel=(40, 44, 62),
            accent=self.accent,
            accent_alt=self.accent,
            text=(255, 255, 255),
            subtle=(214, 219, 232),
            gold=(245, 190, 60),
            outline=(92, 97, 116),
        )


def _rng(seed: int) -> random.Random:
    return random.Random(seed)  # noqa: S311 — the same stars every time


def _gradient(w: int, h: int, top: RGB, bottom: RGB) -> Any:
    from PIL import Image

    column = Image.new("RGB", (1, h))
    for y in range(h):
        part = y / max(1, h - 1)
        column.putpixel(
            (0, y),
            tuple(round(a + (b - a) * part) for a, b in zip(top, bottom, strict=True)),
        )
    return column.resize((w, h)).convert("RGBA")


def _soft(
    img: Any,
    draw_on: Callable[[Any], object],
    blur: float,
    tint: RGB,
) -> None:
    """Draw something blurred: light, clouds, mist.

    ``tint`` is its colour: the blur mixes with it, and black would leave a rim.
    """
    from PIL import Image, ImageDraw, ImageFilter

    layer = Image.new("RGBA", img.size, (*tint, 0))
    draw_on(ImageDraw.Draw(layer))
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(blur)))


def _layer(img: Any, draw_on: Callable[[Any], object]) -> None:
    """Draw something see-through without a blur."""
    from PIL import Image, ImageDraw

    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw_on(ImageDraw.Draw(layer))
    img.alpha_composite(layer)


def _ridge(img: Any, base: float, height: float, color: RGB, seed: int) -> None:
    """A row of mountains (or rocks) along the bottom."""
    from PIL import ImageDraw

    w, h = img.size
    rng = _rng(seed)
    points: list[tuple[float, float]] = [(-60.0, float(h))]
    x, up = -60, True
    while x < w + 100:
        lift = rng.uniform(0.5, 1.0) if up else rng.uniform(0.0, 0.25)
        points.append((float(x), base - height * lift))
        x += rng.randint(45, 95)
        up = not up
    points.append((w + 100.0, float(h)))
    ImageDraw.Draw(img).polygon(points, fill=color)


def _stars(img: Any, count: int, depth: float, seed: int) -> None:
    w, h = img.size
    rng = _rng(seed)

    def _draw(d: Any) -> None:
        for _ in range(count):
            x, y = rng.randrange(w), rng.randrange(max(1, int(h * depth)))
            size = rng.choice((1, 1, 2))
            d.ellipse((x, y, x + size, y + size), fill=(225, 235, 255, 190))

    _layer(img, _draw)


# ------------------------------------------------------------------- the scenes


def _ribbon(
    img: Any,
    band: list[tuple[int, float]],
    color: RGB,
    alpha: int,
) -> None:
    width = max(4, int(min(img.height, 300) * 0.13))
    _soft(img, lambda d: d.line(band, fill=(*color, alpha), width=width), 14, color)


def _glow(img: Any, x: float, y: float, color: RGB) -> None:
    box = (x - 26, y - 26, x + 26, y + 26)
    _soft(img, lambda d: d.ellipse(box, fill=(*color, 120)), 12, color)


def _northern_lights(w: int, h: int) -> Any:
    img = _gradient(w, h, (8, 14, 38), (24, 52, 78))
    _stars(img, 90, 0.7, 4)
    for number, color in enumerate(((70, 240, 170), (80, 190, 250), (150, 110, 240))):
        band = [
            (x, h * (0.2 + 0.1 * number) + h * 0.09 * math.sin(x / 95 + number * 1.7))
            for x in range(-20, w + 20, 8)
        ]
        _ribbon(img, band, color, 120 - 18 * number)
    low = min(h, 260)
    _ridge(img, h - low * 0.05, low * 0.42, (22, 42, 66), 2)
    _ridge(img, h + low * 0.02, low * 0.32, (11, 22, 38), 7)
    return img


def _cloud(img: Any, x: float, y: float, size: float) -> None:
    def _draw(d: Any) -> None:
        for step in (-1, 0, 1):
            middle = x + step * size * 0.7
            d.ellipse(
                (middle - size, y - size * 0.6, middle + size, y + size * 0.6),
                fill=(255, 255, 255, 150),
            )

    _soft(img, _draw, 7, (255, 255, 255))


def _balloon(d: Any, x: float, y: float, size: float, color: RGB) -> None:
    d.line((x, y + size * 1.2, x + 4, y + size * 2.3), fill=(245, 245, 245), width=2)
    d.polygon(
        [(x - 5, y + size * 1.42), (x + 5, y + size * 1.42), (x, y + size * 1.1)],
        fill=color,
    )
    d.ellipse((x - size, y - size * 1.2, x + size, y + size * 1.2), fill=color)
    d.ellipse(
        (x - size * 0.5, y - size * 0.8, x - size * 0.1, y - size * 0.25),
        fill=tuple(round(c + (255 - c) * 0.6) for c in color),
    )


def _balloons(w: int, h: int) -> Any:
    from PIL import ImageDraw

    img = _gradient(w, h, (54, 146, 212), (142, 208, 238))
    _cloud(img, w * 0.12, h * 0.3, 40)
    _cloud(img, w * 0.55, h * 0.18, 34)
    _cloud(img, w * 0.86, h * 0.5, 46)
    d = ImageDraw.Draw(img)
    hill = min(h, 260)
    d.ellipse((-w * 0.2, h - hill * 0.22, w * 0.65, h + hill), fill=(98, 178, 84))
    d.ellipse((w * 0.4, h - hill * 0.16, w * 1.3, h + hill), fill=(76, 156, 72))
    for x, y, size, color in (
        (0.70, 0.34, 25, (222, 52, 52)),
        (0.79, 0.62, 21, (48, 116, 214)),
        (0.88, 0.30, 28, (92, 190, 70)),
        (0.955, 0.62, 23, (246, 204, 50)),
        (0.62, 0.66, 17, (238, 110, 170)),
        (0.06, 0.12, 20, (238, 110, 170)),
        (0.30, 0.08, 16, (246, 204, 50)),
    ):
        _balloon(d, x * w, y * h, size, color)
    return img


def _night_city(w: int, h: int) -> Any:
    from PIL import ImageDraw

    img = _gradient(w, h, (32, 8, 14), (96, 24, 26))
    size = min(h, 260)
    _soft(
        img,
        lambda d: d.ellipse(
            (w * 0.74, h * 0.08, w * 0.74 + size * 0.5, h * 0.08 + size * 0.5),
            fill=(236, 120, 70, 210),
        ),
        9,
        (236, 120, 70),
    )
    rng = _rng(8)
    d = ImageDraw.Draw(img)
    for height, color, lit in ((0.6, (52, 16, 22), False), (0.42, (20, 8, 12), True)):
        x = 0
        while x < w:
            width = rng.randint(34, 72)
            top = int(h - size * (height + rng.uniform(-0.14, 0.16)))
            d.rectangle((x, top, x + width, h), fill=color)
            if lit:
                for wy in range(top + 9, h, 15):
                    for wx in range(x + 7, x + width - 7, 12):
                        if rng.random() < 0.28:
                            d.rectangle((wx, wy, wx + 4, wy + 6), fill=(232, 178, 84))
            x += width + rng.randint(0, 6)
    return img


def _questions(w: int, h: int) -> Any:
    from utils.card_render import _DEJAVU_BOLD

    img = _gradient(w, h, (44, 32, 92), (22, 24, 58))
    rng = _rng(3)

    def _draw(d: Any) -> None:
        for _ in range(max(24, w * h // 6000)):
            d.text(
                (rng.randrange(w), rng.randrange(h)),
                rng.choice("??!?*#&"),
                font=load_font((_DEJAVU_BOLD,), rng.choice((18, 26, 36, 48, 60))),
                fill=(150, 140, 255, rng.randint(26, 70)),
                anchor="mm",
            )

    _layer(img, _draw)
    return img


def _night_sky(w: int, h: int) -> Any:
    img = _gradient(w, h, (18, 20, 48), (46, 44, 96))
    _stars(img, 120, 0.9, 11)
    _soft(
        img,
        lambda d: d.ellipse(
            (w * 0.82, 16, w * 0.82 + 74, 90), fill=(232, 234, 255, 235)
        ),
        2,
        (232, 234, 255),
    )
    low = min(h, 260)
    _ridge(img, h + low * 0.02, low * 0.3, (18, 18, 42), 5)
    return img


def _cave(w: int, h: int) -> Any:
    from PIL import ImageDraw

    img = _gradient(w, h, (20, 24, 36), (36, 44, 62))
    rng = _rng(6)
    d = ImageDraw.Draw(img)
    x = -20
    while x < w:  # the ceiling
        width, drop = rng.randint(34, 80), rng.randint(16, 58)
        d.polygon([(x, 0), (x + width, 0), (x + width / 2, drop)], fill=(12, 15, 24))
        x += width - 8
    low = min(h, 260)
    _ridge(img, h, low * 0.34, (12, 15, 24), 9)
    for px, py, color in (
        (0.72, 0.30, (92, 214, 240)),
        (0.80, 0.18, (178, 120, 250)),
        (0.90, 0.32, (250, 196, 84)),
        (0.60, 0.16, (96, 230, 160)),
        (0.10, 0.20, (92, 214, 240)),
        (0.36, 0.14, (250, 196, 84)),
    ):
        cx, cy = px * w, h - py * low
        _glow(img, cx, cy, color)
        ImageDraw.Draw(img).polygon(
            [(cx, cy - 20), (cx + 10, cy - 4), (cx, cy + 14), (cx - 10, cy - 4)],
            fill=color,
        )
    return img


def _sea(w: int, h: int) -> Any:
    from PIL import ImageDraw

    img = _gradient(w, h, (18, 104, 140), (6, 32, 62))

    def _light(d: Any) -> None:
        for start in (0.1, 0.34, 0.62, 0.84):
            x = start * w
            d.polygon(
                [(x, 0), (x + 46, 0), (x - 40, h), (x - 130, h)],
                fill=(190, 240, 255, 34),
            )

    _soft(img, _light, 9, (190, 240, 255))
    rng = _rng(12)

    def _bubbles(d: Any) -> None:
        for _ in range(34):
            x, y, r = rng.randrange(w), rng.randrange(h), rng.randint(2, 8)
            d.ellipse((x - r, y - r, x + r, y + r), outline=(210, 244, 255, 120))

    _layer(img, _bubbles)
    d = ImageDraw.Draw(img)
    for px, py, size, color in (
        (0.70, 0.30, 20, (250, 160, 70)),
        (0.86, 0.52, 26, (250, 214, 90)),
        (0.77, 0.72, 16, (240, 110, 130)),
        (0.93, 0.20, 14, (120, 230, 200)),
        (0.08, 0.84, 16, (250, 160, 70)),
    ):
        x, y = px * w, py * h
        d.polygon(
            [
                (x + size, y),
                (x + size * 1.9, y - size * 0.6),
                (x + size * 1.9, y + size * 0.6),
            ],
            fill=color,
        )
        d.ellipse(
            (x - size * 1.3, y - size * 0.7, x + size * 1.3, y + size * 0.7), color
        )
        d.ellipse((x - size * 0.9, y - 4, x - size * 0.9 + 4, y), fill=(20, 24, 34))
    return img


def _forest(w: int, h: int) -> Any:
    from PIL import ImageDraw

    img = _gradient(w, h, (30, 74, 66), (120, 168, 112))
    low = min(h, 300)
    rng = _rng(14)
    for height, color in (
        (0.62, (44, 98, 78)),
        (0.48, (28, 72, 56)),
        (0.32, (14, 44, 36)),
    ):
        d = ImageDraw.Draw(img)
        x = -20
        while x < w + 20:
            tall = low * height * rng.uniform(0.75, 1.15)
            wide = tall * 0.42
            for part in (0.0, 0.28, 0.54):
                top = h - tall + tall * part
                half = wide * (0.45 + part) * 0.7
                d.polygon(
                    [
                        (x, top),
                        (x - half, top + tall * 0.46),
                        (x + half, top + tall * 0.46),
                    ],
                    fill=color,
                )
            x += rng.randint(26, 58)
    return img


def _fields(w: int, h: int) -> Any:
    from PIL import ImageDraw

    img = _gradient(w, h, (240, 158, 84), (250, 214, 136))
    _soft(
        img,
        lambda d: d.ellipse((w * 0.76, 18, w * 0.76 + 84, 102), (255, 240, 190)),
        4,
        (255, 240, 190),
    )
    low = min(h, 260)
    d = ImageDraw.Draw(img)
    for left, right, height, color in (
        (-0.3, 0.7, 0.46, (206, 150, 58)),
        (0.35, 1.4, 0.38, (184, 128, 44)),
        (-0.2, 1.2, 0.22, (112, 122, 48)),
    ):
        d.ellipse((left * w, h - low * height, right * w, h + low), fill=color)
    bx, by = w * 0.62, h - low * 0.36
    d.rectangle((bx, by - 34, bx + 58, by + 10), fill=(168, 52, 44))
    d.polygon([(bx - 8, by - 34), (bx + 66, by - 34), (bx + 29, by - 62)], (92, 34, 34))
    d.rectangle((bx + 20, by - 16, bx + 38, by + 10), fill=(236, 216, 190))
    return img


def _forge(w: int, h: int) -> Any:
    img = _gradient(w, h, (30, 14, 16), (92, 34, 18))
    low = min(h, 260)
    _soft(
        img,
        lambda d: d.ellipse(
            (w * 0.5, h - low * 0.4, w * 1.1, h + low * 0.6), fill=(255, 120, 40, 170)
        ),
        30,
        (255, 120, 40),
    )
    rng = _rng(15)

    def _sparks(d: Any) -> None:
        for _ in range(70):
            x, y = rng.randrange(w), rng.randrange(h)
            size = rng.choice((1, 2, 2, 3))
            d.ellipse(
                (x, y, x + size, y + size),
                fill=(255, rng.randint(140, 220), 80, rng.randint(90, 230)),
            )

    _layer(img, _sparks)
    _ridge(img, h + low * 0.02, low * 0.24, (24, 10, 12), 3)
    return img


def _plain(w: int, h: int) -> Any:
    from PIL import Image

    return Image.new("RGBA", (w, h), (32, 34, 42))


def _fitted(source: Any, w: int, h: int) -> Any:
    """A picture cut to the shape that is needed, keeping its middle and lower part."""
    from PIL import Image, ImageOps

    with Image.open(source) as picture:
        return ImageOps.fit(
            picture.convert("RGB"),
            (w, h),
            Image.Resampling.LANCZOS,
            centering=(0.5, 0.6),
        )


def _file(name: str) -> Paint:
    """One of the painted pictures in ``assets/scenes``."""

    def paint(w: int, h: int) -> Any:
        try:
            return _fitted(_FILES / f"{name}.jpg", w, h)
        except OSError:
            logger.exception("scene picture %s is missing", name)
            return _night_sky(w, h)

    return paint


PLAIN = "plain"
DEFAULT = "sky"

SCENES: dict[str, Scene] = {
    scene.key: scene
    for scene in (
        # Painted ones first: this is the order of every menu that lists scenes.
        Scene("village", "Storybook village", "🏡", (255, 206, 120), _file("village")),
        Scene("library", "Old library", "📚", (255, 190, 100), _file("library")),
        Scene("harbour", "Harbour", "⛵", (120, 222, 232), _file("harbour")),
        Scene("blossom", "Blossom valley", "🌸", (255, 176, 200), _file("blossom")),
        Scene("dragon", "Dragon hoard", "🐉", (255, 200, 80), _file("dragon")),
        Scene("ruins", "Moonlit ruins", "🌕", (120, 210, 255), _file("ruins")),
        Scene("swamp", "Witch swamp", "🏮", (150, 240, 150), _file("swamp")),
        Scene("castle", "Storm castle", "🏰", (196, 160, 255), _file("castle")),
        Scene("sky", "Night sky", "🌙", (150, 160, 255), _night_sky),
        Scene("aurora", "Northern lights", "🌌", (110, 236, 190), _northern_lights),
        Scene("balloons", "Balloons", "🎈", (255, 214, 80), _balloons),
        Scene("city", "Night city", "🌆", (250, 160, 90), _night_city),
        Scene("questions", "Question marks", "❔", (176, 164, 255), _questions),
        Scene("cave", "Crystal cave", "💎", (110, 214, 240), _cave),
        Scene("sea", "Under the sea", "🌊", (126, 230, 214), _sea),
        Scene("forest", "Forest", "🌲", (160, 230, 150), _forest),
        Scene("fields", "Farm fields", "🌾", (255, 214, 110), _fields),
        Scene("forge", "Forge", "🔥", (255, 160, 90), _forge),
        Scene(PLAIN, "Plain", "⬛", (130, 142, 255), _plain),
    )
}


#: Backgrounds servers had made, as far as they were needed lately. Filled by
#: ``services.server_background_service.load`` before something is drawn.
OWN: OrderedDict[str, Scene] = OrderedDict()
_OWN_KEPT = 40


def remember(scene: Scene) -> None:
    OWN[scene.key] = scene
    while len(OWN) > _OWN_KEPT:
        OWN.popitem(last=False)


def _accent_of(picture: Any) -> RGB:
    """A bright colour that is in the picture, for bars and rings on it."""
    import colorsys

    small = picture.convert("RGB").resize((48, 48))
    best, colour = -1.0, (150, 160, 255)
    for count, rgb in small.quantize(24).convert("RGB").getcolors(48 * 48) or ():
        hue, light, strong = colorsys.rgb_to_hls(*(part / 255 for part in rgb))
        score = strong * (1 - abs(light - 0.6)) * math.log(count + 1)
        if score > best:
            best = score
            r, g, b = colorsys.hls_to_rgb(hue, 0.72, max(0.55, strong))
            colour = (round(r * 255), round(g * 255), round(b * 255))
    return colour


def from_picture(key: str, name: str, data: bytes, guild_id: int) -> Scene | None:
    """A scene from picture bytes, or ``None`` when they cannot be read."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as picture:
            accent = _accent_of(picture)
    except Exception:  # noqa: BLE001 — an unreadable picture is only a missing one
        logger.warning("background %s cannot be read", key)
        return None
    return Scene(
        key,
        name,
        "🖼️",
        accent,
        lambda w, h: _fitted(io.BytesIO(data), w, h),
        guild_id,
    )


@lru_cache(maxsize=48)
def _painted(key: str, w: int, h: int) -> Any:
    return SCENES[key].paint(w, h).convert("RGB")


def open_canvas(which: str | Scene, w: int, h: int) -> CardCanvas | None:
    """A canvas with the scene on it, or ``None`` without Pillow.

    An unknown name gets the default scene, so an old setting never breaks a
    picture.
    """
    try:
        from PIL import ImageDraw
    except Exception:  # noqa: BLE001 — without Pillow there are no pictures
        return None
    if isinstance(which, Scene):
        scene = which
    else:
        scene = SCENES.get(which) or OWN.get(which) or SCENES[DEFAULT]
    if scene.key in SCENES:
        img = _painted(scene.key, w, h).copy()
    else:
        img = scene.paint(w, h).convert("RGB")
    return CardCanvas(img, ImageDraw.Draw(img), scene.theme)


def shade(
    canvas: CardCanvas,
    box: tuple[int, int, int, int],
    *,
    strength: float = 0.68,
    radius: int = 14,
) -> None:
    """Darken a rounded box, so text on it can be read on any scene."""
    from PIL import Image, ImageDraw

    size = (box[2] - box[0], box[3] - box[1])
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, size[0] - 1, size[1] - 1),
        radius,
        fill=round(255 * strength),
    )
    canvas.paste(Image.new("RGB", size, (10, 12, 20)), box[:2], mask)


__all__ = [
    "DEFAULT",
    "OWN",
    "PLAIN",
    "SCENES",
    "Scene",
    "from_picture",
    "open_canvas",
    "remember",
    "shade",
]
