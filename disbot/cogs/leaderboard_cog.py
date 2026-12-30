"""The leaderboards: one screen for everything members score.

The numbers, the names and who may be shown come from the provider registry in
:mod:`services.rank_providers`; a new category is a provider there, not a change
here. This cog is the screen: pick a category, then (when it has them) a detail
such as one fish or one quiz topic, and a period. Under every board the member
who opened it sees their own place and what the next place takes.
"""

from __future__ import annotations

import asyncio
import io
import logging
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands

from core.runtime import resources, tasks
from core.runtime.interaction_helpers import (
    is_private,
    safe_defer,
    safe_edit,
    safe_followup,
)
from core.runtime.participation_schema import ParticipationSchema, VisibilityIntent
from core.runtime.participation_schema import register as register_participation
from services import command_reach, level_up_feed, score_service
from services import score_picture_service as pictures
from services import weekly_winners_service as winners
from services.participation_mutation import ParticipationMutationPipeline
from services.rank_providers import (
    ALIASES,
    RankEntry,
    RankProvider,
    Standing,
    entries,
    get_provider,
    provider_names,
)
from utils.score_pictures import PictureRow
from utils.ui_constants import ECONOMY_COLOR, UTILITY_COLOR
from utils.ux_patterns.image_builders import render_leaderboard_image
from views.base import BaseView
from views.score_style import StyleButton
from views.weekly_winners import WinnersButton, post_last_week

logger = logging.getLogger("bot.leaderboard")

MEDALS = ["🥇", "🥈", "🥉"]

# The image card the board attaches when a provider exposes structured rows.
_CARD_FILENAME = "leaderboard.jpg"

PERIOD_LABELS = {
    score_service.WEEK: "This week",
    score_service.MONTH: "This month",
    score_service.ALL_TIME: "All time",
}
_PERIOD_WORDS = {
    "week": score_service.WEEK,
    "weekly": score_service.WEEK,
    "month": score_service.MONTH,
    "monthly": score_service.MONTH,
    "all": score_service.ALL_TIME,
    "alltime": score_service.ALL_TIME,
}
_ON_PICTURE = 5  # the text above it lists ten
_CLOCK_SECONDS = 600  # how often to see whether the weekly winners are due
_EVERYTHING = "*"  # the menu value for "all details"

PARTICIPATION = ParticipationSchema(
    subsystem="leaderboard",
    visibility_intents=(
        VisibilityIntent(
            name="leaderboard.public",
            description=(
                "Whether I am shown on the leaderboards of this server. "
                "My scores keep counting when I am hidden."
            ),
        ),
    ),
)

_PIPELINE = ParticipationMutationPipeline()


def _title(provider: RankProvider, period: str, detail: str | None) -> str:
    parts = [provider.display_title]
    if detail is not None:
        parts.append(provider.detail_name(detail))
    if period != score_service.ALL_TIME:
        parts.append(PERIOD_LABELS[period])
    return " · ".join(parts)


def _embed_from_entries(
    provider: RankProvider,
    rows: list[RankEntry],
    *,
    period: str = score_service.ALL_TIME,
    detail: str | None = None,
) -> discord.Embed:
    """Build the leaderboard embed from already-fetched provider rows."""
    embed = discord.Embed(
        title=_title(provider, period, detail),
        color=ECONOMY_COLOR,
    )
    if not rows:
        embed.description = (
            provider.empty_hint
            if period == score_service.ALL_TIME
            else f"Nobody has scored here {PERIOD_LABELS[period].lower()} yet. "
            "Be the first!"
        )
        return embed
    lines = []
    for i, entry in enumerate(rows):
        icon = MEDALS[i] if i < 3 else f"`#{i + 1}`"
        lines.append(f"{icon} {entry.label}")
    embed.description = "\n".join(lines)
    return embed


def _render_card(
    provider: RankProvider,
    rows: list[RankEntry],
    title: str | None = None,
) -> discord.File | None:
    """Render the top-N rows as an image card, or ``None`` for embed-only.

    ``None`` (caller keeps the plain embed) when: Pillow is unavailable, the
    board is empty, or any displayed entry lacks the structured
    ``(name, score)`` projection the bars need.
    """
    bars = [
        (entry.name, entry.score)
        for entry in rows
        if entry.name is not None and entry.score is not None
    ]
    if not bars or len(bars) != len(rows):
        return None
    jpeg = render_leaderboard_image(
        tuple(bars),
        title=title or provider.display_title,
        value_texts=tuple((entry.value_text or "") for entry in rows),
        theme=provider.card_theme,
    )
    if jpeg is None:  # Pillow unavailable → embed-only fallback.
        return None
    return discord.File(io.BytesIO(jpeg), filename=_CARD_FILENAME)


async def _podium(
    guild: discord.Guild,
    provider: RankProvider,
    standings: list[Standing],
    title: str,
    scene: str,
    viewer_id: int | None,
) -> discord.File | None:
    """The podium, the next places, and the row of the member who opened it."""
    on_it = [
        (place, row)
        for place, row in enumerate(standings, start=1)
        if place <= _ON_PICTURE or row.user_id == viewer_id
    ]
    level_of = await pictures.levels(guild.id, [row.user_id for _, row in on_it])
    rows = [
        (
            row.user_id,
            PictureRow(
                place,
                resources.member_display(guild, row.user_id),
                row.short,
                own=row.user_id == viewer_id,
                level=level_of.get(row.user_id),
            ),
        )
        for place, row in on_it
    ]
    picture = await pictures.ranking(guild, title, rows, scene) if rows else None
    if picture is None:
        return None
    return discord.File(io.BytesIO(picture), filename=_CARD_FILENAME)


def own_place(name: str, user_id: int, rows: list[Standing]) -> str:
    """One line for the member who opened the board: their place, and how far
    the next one is.
    """
    for index, row in enumerate(rows):
        if row.user_id != user_id:
            continue
        line = f"{name}: #{index + 1} · {row.text}"
        if index:
            gap = rows[index - 1].score - row.score
            return f"{line} · " + (
                f"{gap:,} behind #{index}" if gap else f"level with #{index}"
            )
        if len(rows) > 1:
            gap = row.score - rows[1].score
            return f"{line} · " + (f"{gap:,} ahead of #2" if gap else "level with #2")
        return line
    return f"{name} is not on this board yet."


async def _build_provider_embed(
    provider: RankProvider,
    guild: discord.Guild,
) -> discord.Embed:
    """Render a leaderboard embed from a provider's top-N rows."""
    return _embed_from_entries(provider, await provider.top(guild))


async def _build_provider_response(
    provider: RankProvider,
    guild: discord.Guild,
    *,
    period: str = score_service.ALL_TIME,
    detail: str | None = None,
    viewer: discord.abc.User | None = None,
    viewer_hidden: bool = False,
    style: str = pictures.BARS,
    standings: list[Standing] | None = None,
) -> tuple[discord.Embed, discord.File | None]:
    """Fetch once and return the embed plus an optional image card.

    The card is the showpiece (Q-0023 visual card engine, H2); the embed
    stays the source of truth and the fallback, so a card-less category or a
    Pillow-less host renders exactly as before.
    """
    if standings is None:
        standings = await provider.standings(guild, period=period, detail=detail)
    rows = entries(guild, standings)
    embed = _embed_from_entries(provider, rows, period=period, detail=detail)
    if viewer is not None and (rows or viewer_hidden):
        embed.set_footer(
            text=(
                f"{viewer.display_name} is hidden from the leaderboards."
                if viewer_hidden
                else own_place(viewer.display_name, viewer.id, standings)
            ),
        )
    title = _title(provider, period, detail)
    scene = pictures.scene_for(style, provider.scene_of(detail))
    if scene is None:
        card = None
    elif style == pictures.BARS:
        card = _render_card(provider, rows, title)
    else:
        viewer_id = viewer.id if viewer is not None else None
        card = await _podium(guild, provider, standings, title, scene, viewer_id)
    if card is not None:
        embed.set_image(url=f"attachment://{_CARD_FILENAME}")
    return embed, card


async def _build_overview_embed(guild_id: int) -> discord.Embed:
    """The first page: what to pick, and who went up a level just now."""
    embed = discord.Embed(
        title="📊 Leaderboards",
        description=(
            "Pick a category below. Then switch between this week, this month "
            "and all time."
        ),
        color=UTILITY_COLOR,
    )
    feed = await level_up_feed.recent(guild_id)
    if feed:
        embed.add_field(
            name="🎉 Recent level-ups",
            value="\n".join(f"• {text}" for text in feed),
        )
    return embed


def _select_options(chosen: str | None = None) -> list[discord.SelectOption]:
    """Build the category-selector options from the provider registry.

    Order matches :func:`services.rank_providers.provider_names` so a
    new provider added there shows up here without further edits.
    """
    options: list[discord.SelectOption] = []
    for name in provider_names():
        provider = get_provider(name)
        if provider is None:
            continue
        options.append(
            discord.SelectOption(
                label=provider.select_label,
                value=provider.name,
                emoji=provider.select_emoji,
                default=provider.name == chosen,
            ),
        )
    return options


class LeaderboardView(BaseView):
    """The leaderboard screen; every choice draws a fresh one."""

    SUBSYSTEM = "leaderboard"

    def __init__(
        self,
        guild: discord.Guild,
        channel: discord.abc.GuildChannel,
        author: discord.Member | discord.User,
        *,
        provider: RankProvider | None = None,
        period: str = score_service.ALL_TIME,
        detail: str | None = None,
        details: list[str] | None = None,
        hidden: bool = False,
        private: bool = False,
        may_style: bool = False,
    ):
        super().__init__(author, timeout=180)
        self.guild = guild
        self.channel = channel
        self.author = author
        self.provider = provider
        self.period = period
        self.detail = detail
        self.hidden = hidden
        self.add_item(_CategorySelect(provider))
        if provider is None:
            return
        if details:
            self.add_item(_DetailSelect(provider, details, detail))
        if provider.stat:
            for key, label in PERIOD_LABELS.items():
                self.add_item(_PeriodButton(key, label, chosen=key == period))
        if not private:
            self.add_item(_PersonalBoardButton())
            return
        self.add_item(_HideButton(hidden=hidden))
        if may_style:
            self.add_item(StyleButton(row=3))
            self.add_item(WinnersButton(row=3))

    async def show(
        self,
        interaction: discord.Interaction,
        *,
        provider: RankProvider,
        period: str,
        detail: str | None,
    ) -> None:
        """Draw another board on the same message (already deferred)."""
        embed, view, card = await build_screen(
            self.guild,
            self.channel,
            self.author,
            provider,
            period=period,
            detail=detail,
            private=is_private(interaction.message),
        )
        view.message = interaction.message
        # Pass attachments explicitly so a switch replaces (or clears, with
        # []) the card of the board before it.
        await safe_edit(
            interaction,
            embed=embed,
            view=view,
            attachments=[card] if card is not None else [],
        )


async def build_screen(
    guild: discord.Guild,
    channel: discord.abc.GuildChannel,
    author: discord.Member | discord.User,
    provider: RankProvider,
    *,
    period: str = score_service.ALL_TIME,
    detail: str | None = None,
    private: bool = False,
) -> tuple[discord.Embed, LeaderboardView, discord.File | None]:
    """One board with its controls."""
    if not provider.stat:
        period = score_service.ALL_TIME
    hidden = author.id in await provider.hidden(guild)
    style = (
        await pictures.load_style(guild.id)
        if pictures.may_attach(channel, guild)
        else pictures.NONE
    )
    standings = await provider.standings(guild, period=period, detail=detail)
    embed, card = await _build_provider_response(
        provider,
        guild,
        period=period,
        detail=detail,
        viewer=author if private or not hidden else None,
        viewer_hidden=hidden,
        style=style,
        standings=standings,
    )
    details = await provider.details(guild)
    may_style = private and await pictures.may_choose(author, guild)
    # A member can hide while the podium or filters are loading. Check the
    # actual rows and the opener's footer, even on another member's private board.
    try:
        current = await provider.hidden(guild)
    except Exception:
        logger.warning("Could not verify leaderboard visibility", exc_info=True)
        current = None
    if (
        current is None
        or (author.id in current) != hidden
        or any(row.user_id in current for row in standings)
    ):
        if card is not None:
            card.close()
        return (
            discord.Embed(
                title="📊 Leaderboards",
                description="Choose a category again to load the latest standings.",
                color=UTILITY_COLOR,
            ),
            LeaderboardView(guild, channel, author),
            None,
        )
    view = LeaderboardView(
        guild,
        channel,
        author,
        provider=provider,
        period=period,
        detail=detail,
        details=details,
        hidden=hidden,
        private=private,
        may_style=may_style,
    )
    return embed, view, card


class _CategorySelect(discord.ui.Select):
    """Runtime-built select whose options come from the provider registry."""

    def __init__(self, chosen: RankProvider | None = None) -> None:
        super().__init__(
            placeholder="Choose a leaderboard category…",
            options=_select_options(chosen.name if chosen else None),
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction):
            return
        view = self.view
        provider = get_provider(self.values[0])
        if not isinstance(view, LeaderboardView) or provider is None:
            await interaction.followup.send(
                "That category is not available any more. Open `!leaderboard` again.",
                ephemeral=True,
            )
            return
        await view.show(interaction, provider=provider, period=view.period, detail=None)


class _DetailSelect(discord.ui.Select):
    """One fish, one topic, one job; or all of them."""

    def __init__(
        self,
        provider: RankProvider,
        details: list[str],
        chosen: str | None,
    ) -> None:
        super().__init__(
            placeholder=provider.detail_label,
            options=[
                discord.SelectOption(
                    label=provider.detail_label,
                    value=_EVERYTHING,
                    default=chosen is None,
                ),
                *(
                    discord.SelectOption(
                        label=provider.detail_name(detail)[:100],
                        value=detail,
                        default=detail == chosen,
                    )
                    for detail in details
                ),
            ],
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not await safe_defer(interaction):
            return
        if isinstance(view, LeaderboardView) and view.provider is not None:
            value = self.values[0]
            await view.show(
                interaction,
                provider=view.provider,
                period=view.period,
                detail=None if value == _EVERYTHING else value,
            )


class _PeriodButton(discord.ui.Button):
    def __init__(self, period: str, label: str, *, chosen: bool) -> None:
        super().__init__(
            label=label,
            style=(
                discord.ButtonStyle.primary if chosen else discord.ButtonStyle.secondary
            ),
            disabled=chosen,
            row=2,
        )
        self.period = period

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not await safe_defer(interaction):
            return
        if isinstance(view, LeaderboardView) and view.provider is not None:
            await view.show(
                interaction,
                provider=view.provider,
                period=self.period,
                detail=view.detail,
            )


class _PersonalBoardButton(discord.ui.Button):
    """Keep the opener's visibility choice off the shared standings."""

    def __init__(self) -> None:
        super().__init__(label="My leaderboard settings", row=3)

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not isinstance(view, LeaderboardView) or view.provider is None:
            return
        if interaction.response.is_done() or not await safe_defer(
            interaction, ephemeral=True, thinking=True
        ):
            return
        embed, panel, card = await build_screen(
            view.guild,
            view.channel,
            interaction.user,
            view.provider,
            period=view.period,
            detail=view.detail,
            private=True,
        )
        panel.message = await interaction.edit_original_response(
            embed=embed, view=panel, attachments=[card] if card is not None else []
        )


class _HideButton(discord.ui.Button):
    """Only the member who opened the board can press it, for themselves."""

    def __init__(self, *, hidden: bool) -> None:
        super().__init__(
            label="Show me" if hidden else "Hide me",
            emoji="🌐" if hidden else "🙈",
            style=discord.ButtonStyle.secondary,
            row=3,
        )
        self.hidden = hidden

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        if not await safe_defer(interaction):
            return
        if not isinstance(view, LeaderboardView) or view.provider is None:
            return
        # Showing yourself undoes every switch that hides you on this board.
        areas = (score_service.HIDE_EVERYWHERE,)
        if self.hidden:
            areas += view.provider.hidden_by
        for area in areas:
            await _PIPELINE.set_visibility(
                user_id=interaction.user.id,
                guild_id=view.guild.id,
                subsystem=area,
                visibility="public" if self.hidden else "hidden",
                actor_id=interaction.user.id,
            )
        await view.show(
            interaction,
            provider=view.provider,
            period=view.period,
            detail=view.detail,
        )
        await interaction.followup.send(
            (
                "🌐 You are on the leaderboards of this server again."
                if self.hidden
                else "🙈 You are hidden from every leaderboard in this server. "
                "Your scores keep counting. Press **Show me** to come back."
            ),
            ephemeral=True,
        )


class LeaderboardCog(commands.Cog, name="Leaderboard"):  # type: ignore[call-arg]
    """Leaderboards for everything members score: chat, work, games and quizzes."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._clock_runs = False

    async def cog_load(self) -> None:
        from cogs.leaderboard.schemas import register_schemas

        register_schemas()
        register_participation(PARTICIPATION)
        tasks.spawn("leaderboard:forget_old_days", score_service.forget_old_days())
        # A reload while connected gets no new on_ready.
        if self.bot.is_ready():
            self._start_clock()

    def cog_unload(self) -> None:
        tasks.cancel_by_prefix("leaderboard:")

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        self._start_clock()

    # ------------------------------------------------------- the weekly winners

    def _start_clock(self) -> None:
        if not self._clock_runs:
            self._clock_runs = True
            tasks.spawn("leaderboard:winners", self._clock())

    async def _clock(self) -> None:
        while True:
            try:
                await self.post_winners(datetime.now(timezone.utc))
            except Exception:  # noqa: BLE001 — one bad moment must not stop the clock
                logger.exception("weekly winners: could not look what is due")
            await asyncio.sleep(_CLOCK_SECONDS)

    async def post_winners(self, now: datetime) -> None:
        """Post last week's winners where that is on and not done yet."""
        if not winners.is_time(now):
            return
        for guild_id in await winners.waiting([g.id for g in self.bot.guilds], now):
            guild = self.bot.get_guild(guild_id)
            if guild is None or guild.unavailable:
                continue
            try:
                await post_last_week(guild, now)
            except Exception:  # noqa: BLE001 — the other servers go on
                logger.exception("weekly winners: guild %s broke off", guild_id)

    @commands.cooldown(rate=2, per=10, type=commands.BucketType.user)
    @commands.command(
        name="leaderboard",
        aliases=[
            "lb",
            "rankings",
            "minelb",
            "miningleaderboard",
            "fishlb",
            "dm_leaderboard",
            "dm_lb",
            "rpslb",
            "farmlb",
            "countlb",
            "counting_leaderboard",
        ],
        # Q-A03 (held default, 2026-06-10): the per-game compatibility
        # aliases stay callable but are legacy routes — `!leaderboard
        # <category>` is the canonical spelling.  Display integration
        # rides the Help projection seam (consolidated plan Batch 6).
        extras={"alias_classification": "legacy_duplicate"},
    )
    async def leaderboard(
        self,
        ctx: commands.Context,
        category: str = "",
        period: str = "",
    ):
        """Show who leads.  !leaderboard [fishing|quiz|jobs|messages|…] [week|month]

        Aliases (``!minelb``, ``!dm_lb``, ``!rpslb``, ``!farmlb``, ``!countlb``, etc.)
        open their own board; a category typed after them wins.
        """
        words = [word.lower() for word in (category, period) if word]
        chosen = next((_PERIOD_WORDS[w] for w in words if w in _PERIOD_WORDS), None)
        provider = next(
            (found for w in words if (found := get_provider(w)) is not None),
            None,
        )
        invoked = (ctx.invoked_with or "").lower()
        if provider is None and invoked in ALIASES:
            provider = get_provider(invoked)
        if provider is None:
            view = LeaderboardView(ctx.guild, ctx.channel, ctx.author)  # type: ignore[arg-type]
            view.message = await ctx.send(
                embed=await _build_overview_embed(ctx.guild.id),  # type: ignore[union-attr]
                view=view,
            )
            return
        embed, view, card = await build_screen(
            ctx.guild,  # type: ignore[arg-type]
            ctx.channel,  # type: ignore[arg-type]
            ctx.author,
            provider,
            period=chosen or score_service.ALL_TIME,
        )
        if card is not None:
            view.message = await ctx.send(embed=embed, view=view, file=card)
        else:
            view.message = await ctx.send(embed=embed, view=view)

    @app_commands.command(
        name="leaderboard",
        description="Shows who is on top: this week, this month or ever.",
    )
    @app_commands.guild_only()
    @app_commands.describe(
        board="What it is about, such as messages, fishing or the quiz.",
        period="Which time it is about (default: all time).",
    )
    @app_commands.choices(
        board=[
            app_commands.Choice(name=option.label, value=option.value)
            for option in _select_options()
        ],
        period=[
            app_commands.Choice(name=label, value=key)
            for key, label in PERIOD_LABELS.items()
        ],
    )
    async def leaderboard_slash(
        self,
        interaction: discord.Interaction,
        board: str = "",
        period: str = score_service.ALL_TIME,
    ) -> None:
        private = command_reach.answers_privately(interaction)
        if interaction.guild is None or not await safe_defer(
            interaction, ephemeral=private
        ):
            return
        guild, channel, user = interaction.guild, interaction.channel, interaction.user
        provider = get_provider(board) if board else None
        if provider is None:
            view = LeaderboardView(guild, channel, user, period=period)  # type: ignore[arg-type]
            view.message = await safe_followup(
                interaction,
                embed=await _build_overview_embed(guild.id),
                view=view,
                ephemeral=private,
            )
            return
        embed, view, card = await build_screen(
            guild,
            channel,  # type: ignore[arg-type]
            user,
            provider,
            period=period,
            private=private,
        )
        view.message = await safe_followup(
            interaction,
            embed=embed,
            view=view,
            file=card,
            ephemeral=private,
        )

    async def build_help_menu_view(
        self,
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        """Help-menu direct-navigation hook (returns the leaderboard hub)."""
        view = LeaderboardView(
            interaction.guild,  # type: ignore[arg-type]
            interaction.channel,  # type: ignore[arg-type]
            interaction.user,  # type: ignore[arg-type]
        )
        return await _build_overview_embed(interaction.guild.id), view


async def setup(bot: commands.Bot):
    await bot.add_cog(LeaderboardCog(bot))
