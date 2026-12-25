"""What the member card may show, and what staff see behind it.

One place decides both, so ``!profile``, ``/profile``, ``!userinfo`` and the button in
Utility can never show different things of the same person.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import discord

from utils.member_card import MemberFacts, render_member_card

#: Reading somebody's moderation history needs this, like ``!modlogs``.
STAFF_CAPABILITY = "moderation.log.view"


def how_long(since: datetime, now: datetime | None = None) -> str:
    """``today``, ``4 days``, ``3 months``, ``6 years``: the largest unit that fits."""
    days = ((now or datetime.now(timezone.utc)) - since).days
    if days < 1:
        return "today"
    for size, unit in ((365, "year"), (30, "month")):
        if days >= size:
            count = days // size
            return f"{count} {unit}{'' if count == 1 else 's'}"
    return f"{days} day{'' if days == 1 else 's'}"


async def facts(
    member: discord.Member,
    viewer: discord.abc.User,
) -> tuple[MemberFacts, bool]:
    """The card of ``member`` as ``viewer`` may see it, and whether a part is hidden."""
    from services import score_service, title_service
    from services.xp_helpers import build_rank_card_data

    guild = member.guild
    hidden = member.id != viewer.id and member.id in await score_service.hidden_members(
        guild.id,
        "xp",
    )
    shown: list[tuple[str, str]] = []
    level: int | None = None
    xp = needed = 0
    title = None
    if not member.bot and not hidden:
        data = await build_rank_card_data(member, guild)
        level, xp, needed = data.level, data.current, data.needed
        if isinstance(data.xp_rank, int):
            shown.append(("Server rank", f"#{data.xp_rank:,}"))
        chosen = await title_service.equipped_title(guild.id, member.id)
        title = chosen.name if chosen is not None else None
    if member.joined_at is not None:
        shown.append(("Here for", how_long(member.joined_at)))
    shown.append(("Discord since", str(member.created_at.year)))
    return (
        MemberFacts(
            name=member.display_name,
            title=title,
            level=level,
            xp=xp,
            xp_needed=needed,
            facts=tuple(shown),
        ),
        hidden,
    )


async def picture(member: discord.Member, about: MemberFacts) -> bytes | None:
    """The card in the style of this server; ``None`` when pictures are off."""
    from services import score_picture_service as pictures

    scene = pictures.scene_for(await pictures.load_style(member.guild.id))
    if scene is None:
        return None
    face = await pictures.avatar(member)
    return await pictures.draw(lambda: render_member_card(about, scene, face))


async def may_see_more(viewer: Any, guild: discord.Guild | None) -> bool:
    """Whether ``viewer`` may open the staff view. Asked again at every press."""
    from governance.capability import actor_holds_capability

    if guild is None:
        return False
    return (await actor_holds_capability(viewer, guild, STAFF_CAPABILITY)).allowed


async def staff_facts(member: discord.Member) -> list[tuple[str, str]]:
    """``(name, value)`` fields for staff. The caller has checked the right to see them."""
    from utils import db
    from utils.db import tickets

    guild = member.guild
    logs = await db.get_mod_logs(member.id, guild.id, limit=5)
    roles = [r.mention for r in reversed(member.roles) if not r.is_default()]
    until = member.timed_out_until
    joined = member.joined_at
    return [
        ("Joined", discord.utils.format_dt(joined, "D") if joined else "unknown"),
        ("Account made", discord.utils.format_dt(member.created_at, "D")),
        ("Warnings", str(await db.get_warnings(member.id, guild.id))),
        (
            "Timeout",
            discord.utils.format_dt(until, "R")
            if member.is_timed_out() and until
            else "no",
        ),
        (
            "Open tickets",
            str(await tickets.ticket_count_open_for_user(guild.id, member.id)),
        ),
        ("User ID", f"`{member.id}`"),
        (
            f"Roles ({len(roles)})",
            " ".join(roles[:12]) + (" …" if len(roles) > 12 else "") or "none",
        ),
        (
            "Last staff actions",
            "\n".join(
                f"{row['action']}: {(row.get('reason') or 'no reason')[:80]}"
                for row in logs
            )
            or "none",
        ),
    ]


__all__ = [
    "STAFF_CAPABILITY",
    "facts",
    "how_long",
    "may_see_more",
    "picture",
    "staff_facts",
]
