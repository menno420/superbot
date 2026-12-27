"""What is new in SuperBot, posted where a server asked for it.

Off until staff choose. At most one post a day for a server, with everything new
since the last one; no pings. A post is written down before it is sent
(:mod:`utils.db.whats_new`): one may get lost in a crash, none comes twice.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

import discord

from utils import schedule_times
from utils.db import whats_new as db
from utils.whats_new import News, news

if TYPE_CHECKING:
    from collections.abc import Sequence

logger = logging.getLogger("bot.services.whats_new")

OFF, STAFF, EVERYONE = "off", "staff", "everyone"
#: After this hour on the server's own clock, so a day's changes come together.
POST_AFTER_HOUR = 17
#: Older news is not posted any more: after a break nobody wants it all at once.
_DAYS = 3
_MOST = 8
#: Characters of one item: short in a channel, all of it on a page of one's own.
_IN_A_POST = 400
ON_A_PAGE = 930
_KINDS = {"feature": "🆕", "improvement": "✨", "fix": "🔧"}


@dataclass(frozen=True)
class Choice:
    audience: str
    channel_id: int | None

    @property
    def on(self) -> bool:
        return self.audience in (STAFF, EVERYONE) and self.channel_id is not None


async def choice(guild_id: int) -> Choice:
    """What this server chose."""
    from core.runtime.bindings import get_binding
    from services.settings_resolution import resolve_value

    audience = await resolve_value(guild_id, "utility", "news_for", OFF)
    if audience not in (STAFF, EVERYONE):
        return Choice(OFF, None)
    bound = await get_binding(guild_id, "utility", "news_channel")
    return Choice(str(audience), bound.target_id)


def problem(guild: discord.Guild, channel: Any) -> str:
    """Why news cannot be posted there; empty when it can."""
    from services.setup_capabilities import Action, assess

    if channel is None:
        return "The channel is gone. Choose another one."
    check = assess(Action.EMBED, guild, channel=channel)
    if check.available:
        return ""
    return (
        f"I cannot post in {channel.mention}. Allow View Channel, Send Messages "
        "and Embed Links there, or choose another channel."
    )


async def save(
    guild: discord.Guild,
    actor: discord.Member | discord.User,
    audience: str,
    channel: discord.TextChannel | None = None,
) -> None:
    """Keep the choice, through the audited settings and binding pipelines.

    Everything up to now counts as had first: a new channel never starts with
    old news, whatever happens after.
    """
    from core.runtime.subsystem_schema import BindingKind
    from services.binding_mutation import BindingMutationPipeline
    from services.settings_mutation import SettingsMutationPipeline

    if audience != OFF:
        if channel is None:
            raise ValueError("a channel is needed")
        await db.begin(guild.id, [item.key for item in news(staff=True)])
        await BindingMutationPipeline().set_binding(
            guild,
            "utility",
            "news_channel",
            BindingKind.CHANNEL,
            channel.id,
            actor,
        )
    await SettingsMutationPipeline().set_value(
        guild, "utility", "news_for", audience, actor
    )


def when(day: str) -> str:
    """``26 December``."""
    parsed = date.fromisoformat(day)
    return f"{parsed.day} {parsed:%B}"


def short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def about(item: News) -> str:
    """``Duels, Levels``: the features it is about, by the names people know."""
    from utils.feature_cards import cards

    known = cards()
    return ", ".join(known[key].name for key in item.features if key in known)


def news_embed(
    items: Sequence[News], *, title: str, limit: int = _IN_A_POST
) -> discord.Embed:
    embed = discord.Embed(title=title, color=discord.Color.blurple())
    for item in items:
        embed.add_field(
            name=f"{_KINDS.get(item.kind, '🆕')} {item.title}"[:256],
            value=short(item.text, limit) or "…",
            inline=False,
        )
    return embed


def post_embed(items: Sequence[News]) -> discord.Embed:
    """The post in a channel."""
    shown = list(items)[:_MOST]
    embed = news_embed(shown, title=f"New in SuperBot · {when(items[0].date)}")
    more = len(items) - len(shown)
    embed.set_footer(
        text=(f"And {more} more. " if more else "")
        + "/whatsnew shows everything, older news too."
    )
    return embed


async def _local_now(guild_id: int, now: datetime) -> datetime:
    from services.scheduled_posts import server_zone

    name = await server_zone(guild_id)
    return now.astimezone(schedule_times.zone(name)) if name else now


async def _post_to(guild: discord.Guild, now: datetime) -> bool:
    from core.runtime import guild_resources

    chosen = await choice(guild.id)
    if not chosen.on:
        return False
    local = await _local_now(guild.id, now)
    if local.hour < POST_AFTER_HOUR:
        return False
    channel = guild_resources.resolve_channel(guild, channel_id=chosen.channel_id)
    if channel is None or problem(guild, channel):
        # Not written down: it is posted once the channel works, if still new.
        logger.info("whats_new: channel not usable (guild=%s)", guild.id)
        return False
    everything = news(staff=True)
    oldest = (local.date() - timedelta(days=_DAYS)).isoformat()
    wanted = [
        item
        for item in everything
        if item.date >= oldest and (item.everyone or chosen.audience == STAFF)
    ]
    keys = {item.key for item in wanted}
    claimed = set(
        await db.claim(
            guild.id,
            post=[item.key for item in wanted],
            skip=[item.key for item in everything if item.key not in keys],
            today=local.date(),
        )
    )
    items = [item for item in wanted if item.key in claimed]
    if not items:
        return False
    await channel.send(  # type: ignore[attr-defined]
        embed=post_embed(items), allowed_mentions=discord.AllowedMentions.none()
    )
    return True


async def send_due(bot: Any, now: datetime | None = None) -> int:
    """Post to every server that is due; one that fails does not stop the rest."""
    now = now or datetime.now(timezone.utc)
    posted = 0
    for guild in list(bot.guilds):
        if guild.unavailable:
            continue
        try:
            posted += await _post_to(guild, now)
        except Exception:  # noqa: BLE001 — each server on its own
            logger.exception("whats_new: posting failed (guild=%s)", guild.id)
    return posted


__all__ = [
    "EVERYONE",
    "OFF",
    "ON_A_PAGE",
    "POST_AFTER_HOUR",
    "STAFF",
    "Choice",
    "about",
    "choice",
    "news_embed",
    "post_embed",
    "problem",
    "save",
    "send_due",
    "short",
    "when",
]
