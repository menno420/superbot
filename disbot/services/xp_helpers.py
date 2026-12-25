"""Shared XP helpers (S4.2-followup extraction).

These were top-level helpers in ``cogs/xp_cog.py`` consumed by the rank
command, the rank view, the hub panel, and the config panel.  Hosted in
``services/`` (the shared-logic layer) so they live importable by both
the cog and ``views/xp/*`` without ``views`` reaching back into ``cogs``.

Public-ish names (no leading underscore in spirit, but kept consistent
with the historical naming so the diff stays small):

    _STAT_TYPES         — vocabulary accepted by !rank / !leaderboard
    _guild_xp_settings  — tuple shim around get_xp_config (cache-aware)
    _progress_bar       — ascii bar renderer
    _build_rank_embed   — rank card embed builder
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import discord

from utils import db
from utils.guild_config_accessors import get_xp_config
from utils.rank_render import render_rank_card
from utils.ui_constants import UTILITY_COLOR

_STAT_TYPES: set[str] = {"xp", "coins", "both"}

# Filename for the attached rank image card (the `attachment://` embed image).
RANK_CARD_FILENAME = "rank.png"


async def fetch_avatar_png(member: discord.Member) -> bytes | None:
    """Fetch a member's avatar as PNG bytes for the rank card, or ``None``.

    This is the one seam where the otherwise-pure card pipeline touches the
    network: the renderer stays pure (``utils`` takes bytes), and this service
    helper fetches them.  A small static PNG is forced so the Pillow renderer
    always gets a format it can decode without extra codecs.  Any failure
    (network, CDN, unexpected asset) returns ``None`` so the card degrades to
    the initials disc instead of failing the whole ``!rank`` command.
    """
    try:
        asset = member.display_avatar.replace(size=128, static_format="png")
        return await asset.read()
    except Exception:  # noqa: BLE001 — network/asset failure → initials fallback
        return None


async def _guild_xp_settings(guild_id: int) -> tuple[int, int, int]:
    """Return (xp_min, xp_max, cooldown_seconds) for this guild.

    Thin shim around ``guild_config_accessors.get_xp_config`` retained
    for the few callers that want the tuple shape directly.  Cache-aware
    — uses the same F-1 cache as the on_message hot path.
    """
    cfg = await get_xp_config(guild_id)
    return cfg.xp_min, cfg.xp_max, cfg.cooldown


def _progress_bar(current: int, needed: int, width: int = 10) -> str:
    filled = int((current / needed) * width) if needed else width
    return "█" * filled + "░" * (width - filled)


@dataclass(frozen=True)
class RankCardData:
    """One member's rank standing — fetched once, rendered to embed *and* image.

    The single source of truth for the ``!rank`` card so the embed and the
    image card never drift and the DB / rank-registry lookups run a single
    time per render (the leaderboard's fetch-once pattern).
    """

    display_name: str
    avatar_url: str
    xp_rank: int | str
    co_rank: int | str
    level: int
    total_xp: int
    messages: int
    earned: str
    current: int
    needed: int


async def build_rank_card_data(
    member: discord.Member,
    guild: discord.Guild,
) -> RankCardData:
    """Resolve a member's rank standing once.

    Ranks come from the canonical :mod:`services.rank_providers` registry
    (its docstring names this builder as a consumer) — the inline rank SQL
    this function used to carry was the drift the registry exists to kill.
    """
    from services.rank_providers import get_provider

    row = await db.get_xp(member.id, guild.id)
    level, current, needed = db.level_progress(row["xp"])

    async def _rank(provider_name: str) -> tuple[int | str, str]:
        provider = get_provider(provider_name)
        if provider is None:
            return "?", "Unavailable"
        position, value = await provider.member_rank(guild, member.id)
        return position or "?", value or "Unranked"

    xp_rank, _ = await _rank("xp")
    coin_rank, earned = await _rank("coins")
    return RankCardData(
        display_name=member.display_name,
        avatar_url=member.display_avatar.url,
        xp_rank=xp_rank,
        co_rank=coin_rank,
        level=level,
        total_xp=row["xp"],
        messages=row["messages"],
        earned=earned,
        current=current,
        needed=needed,
    )


def _rank_embed_from_data(data: RankCardData, stat: str) -> discord.Embed:
    """Build the rank-card embed from already-fetched data (byte-identical to
    the historical inline builder — the embed stays the source of truth and the
    Pillow-less fallback).
    """
    embed = discord.Embed(title=f"📊 {data.display_name}", color=UTILITY_COLOR)
    embed.set_thumbnail(url=data.avatar_url)

    if stat in ("both", "xp"):
        bar = _progress_bar(data.current, data.needed)
        embed.add_field(name="XP Rank", value=f"#{data.xp_rank}", inline=True)
        embed.add_field(name="Level", value=str(data.level), inline=True)
        embed.add_field(name="Total XP", value=str(data.total_xp), inline=True)
        embed.add_field(
            name="Progress",
            value=f"`{bar}` {data.current}/{data.needed} XP",
            inline=False,
        )
        embed.add_field(name="Messages", value=str(data.messages), inline=True)

    if stat in ("both", "coins"):
        embed.add_field(name="Coin Rank", value=f"#{data.co_rank}", inline=True)
        embed.add_field(name="🪙 Coins", value=data.earned, inline=True)

    return embed


def _rank_card_stats(data: RankCardData, stat: str) -> list[tuple[str, str]]:
    """The grid panels for the image card — same content as the embed fields."""
    stats: list[tuple[str, str]] = []
    if stat in ("both", "xp"):
        stats.extend(
            [
                ("XP Rank", f"#{data.xp_rank}"),
                ("Level", str(data.level)),
                ("Total XP", str(data.total_xp)),
                ("Messages", str(data.messages)),
            ],
        )
    if stat in ("both", "coins"):
        stats.extend(
            [
                ("Coin Rank", f"#{data.co_rank}"),
                ("Coins", data.earned),
            ],
        )
    return stats


def _render_rank_image(
    data: RankCardData,
    guild: discord.Guild,
    stat: str,
    avatar_png: bytes | None = None,
) -> bytes | None:
    """Render the rank card as a PNG, or ``None`` for the embed-only fallback."""
    progress: tuple[str, float] | None = None
    if stat in ("both", "xp"):
        fraction = (data.current / data.needed) if data.needed else 1.0
        progress = (
            f"To level {data.level + 1}: {data.current} of {data.needed} XP",
            fraction,
        )
    return render_rank_card(
        display_name=data.display_name,
        subtitle=guild.name,
        stats=_rank_card_stats(data, stat),
        progress=progress,
        avatar_png=avatar_png,
    )


async def _build_rank_embed(
    member: discord.Member,
    guild: discord.Guild,
    stat: str,
) -> discord.Embed:
    """Build the rank-card embed for a member (embed-only; the fetch-once data
    path is :func:`build_rank_response`).
    """
    data = await build_rank_card_data(member, guild)
    return _rank_embed_from_data(data, stat)


async def _wants_short_rank(viewer: discord.abc.User, guild: discord.Guild) -> bool:
    from core.runtime import participation_schema
    from utils.user_config_accessors import get_choice

    schema = participation_schema.get_schema("xp")
    for spec in schema.preference_specs if schema is not None else ():
        if spec.name == "rank_embed_style":
            return await get_choice(viewer.id, guild.id, "xp", spec) == "compact"
    return False


async def build_rank_response(
    member: discord.Member,
    guild: discord.Guild,
    stat: str,
    *,
    viewer: discord.abc.User | None = None,
) -> tuple[discord.Embed, discord.File | None]:
    """Fetch once and return the rank embed plus an optional image card.

    ``viewer`` is who asked; someone who chose short text gets no image.

    The numbers are shown once: in the image, with the same numbers as its
    description for screen readers, or in the embed's fields when there is no
    image (short text chosen, or a host without Pillow).
    """
    data = await build_rank_card_data(member, guild)
    embed = _rank_embed_from_data(data, stat)
    if viewer is not None and await _wants_short_rank(viewer, guild):
        return embed, None
    avatar_png = await fetch_avatar_png(member)
    png = _render_rank_image(data, guild, stat, avatar_png)
    if png is None:
        return embed, None
    spoken = ", ".join(
        f"{name} {value}" for name, value in _rank_card_stats(data, stat)
    )
    embed.clear_fields()
    embed.set_thumbnail(url=None)  # the image carries the avatar
    embed.set_image(url=f"attachment://{RANK_CARD_FILENAME}")
    return embed, discord.File(
        io.BytesIO(png),
        filename=RANK_CARD_FILENAME,
        description=f"{data.display_name}: {spoken}"[:1024],
    )
