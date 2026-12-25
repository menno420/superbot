"""The member card: who somebody is in this server, in one glance.

Pure drawing: plain values and avatar bytes come in, a JPEG goes out, or ``None``
without Pillow. What may be shown of whom is decided by the caller; a fact that is
``None`` or missing is simply not drawn.

Discord shows the card about 400 px wide, on a phone a little less, so the smallest
text here is 28 px of 860.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from utils.card_render import image_safe, initials
from utils.scenes import open_canvas, shade

WIDTH, HEIGHT = 860, 500
_LEFT = 250  # where the text begins, right of the picture


@dataclass(frozen=True)
class MemberFacts:
    """What is on the card. ``name`` and ``facts`` always, the rest when known."""

    name: str
    title: str | None = None
    level: int | None = None
    xp: int = 0  # in this level
    xp_needed: int = 0
    #: Up to three ``(label, value)`` pairs along the bottom.
    facts: Sequence[tuple[str, str]] = ()


def _name_size(canvas, name: str) -> int:  # noqa: ANN001 - a CardCanvas
    """The largest size at which the whole name fits; the smallest cuts it off."""
    for size in (60, 52, 44, 38):
        if (
            canvas.draw.textlength(name, font=canvas.font(size, bold=True))
            <= WIDTH - _LEFT - 56
        ):
            return size
    return 38


def render_member_card(
    member: MemberFacts,
    scene: str,
    avatar: bytes | None = None,
) -> bytes | None:
    """The card, on one of :data:`utils.scenes.SCENES`."""
    canvas = open_canvas(scene, WIDTH, HEIGHT)
    if canvas is None:
        return None
    theme = canvas.theme
    shade(canvas, (24, 24, WIDTH - 24, HEIGHT - 24), strength=0.7, radius=28)

    middle, radius = (138, 158), 84
    if avatar is None or not canvas.avatar_disc(middle, radius, avatar):
        canvas.initials_disc(middle, radius, initials(member.name))

    name = image_safe(member.name).strip() or "Member"
    # A name alone stands beside the middle of the picture.
    top = 62 if member.title else 82 if member.level is not None else 124
    size = _name_size(canvas, name)
    canvas.text(
        (_LEFT, top + 34),
        name,
        size=size,
        bold=True,
        anchor="lm",
        max_width=WIDTH - _LEFT - 56,
    )
    line = top + 94
    if member.title:
        canvas.text(
            (_LEFT, line),
            member.title,
            size=32,
            color=theme.gold,
            anchor="lm",
            max_width=WIDTH - _LEFT - 56,
        )
        line += 56
    if member.level is not None:
        canvas.text(
            (_LEFT, line),
            f"Level {member.level:,}",
            size=36,
            bold=True,
            anchor="lm",
        )
        needed = max(1, member.xp_needed)
        canvas.text(
            (WIDTH - 56, line),
            f"{member.xp:,} / {needed:,} XP",
            size=28,
            color=theme.subtle,
            anchor="rm",
        )
        canvas.progress_bar(
            (_LEFT, line + 30, WIDTH - 56, line + 54),
            member.xp / needed,
            track=(70, 74, 92),
        )

    shown = list(member.facts)[:3]
    if shown:
        gap = 18
        wide = (WIDTH - 2 * 52 - gap * (len(shown) - 1)) // len(shown)
        for number, (label, value) in enumerate(shown):
            left = 52 + number * (wide + gap)
            shade(canvas, (left, 324, left + wide, 448), strength=0.72, radius=18)
            x = left + wide // 2
            canvas.text(
                (x, 354),
                label,
                size=28,
                color=theme.subtle,
                anchor="mm",
                max_width=wide - 24,
            )
            canvas.text(
                (x, 407),
                value,
                size=46 if len(value) < 9 else 36,
                bold=True,
                anchor="mm",
                max_width=wide - 24,
            )
    return canvas.to_jpeg(quality=90)


__all__ = ["HEIGHT", "WIDTH", "MemberFacts", "render_member_card"]
