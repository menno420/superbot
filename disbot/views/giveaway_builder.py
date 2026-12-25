"""The guided menu to set up a giveaway, and the list it starts from.

**Start a giveaway** opens a short form (prize, time, winners). After that a
private page shows the giveaway as it will look, with buttons for who can enter
and for the chances. Nothing is posted before **Post it**, which goes through
the cog's one start path like ``/giveaway start``.

What staff chose so far lives in a :class:`Draft` that the pages hand on to
each other; it is gone when the page is closed.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import Any

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import giveaway_rules as gr
from services import giveaway_service
from services.giveaway_rules import NO_RULES, GiveawayRules, ScoreNeed
from services.giveaway_service import Giveaway, GiveawayError
from services.rank_providers import get_provider
from services.settings_mutation import (
    SettingsMutationError,
    SettingsMutationPipeline,
    UnauthorizedSettingsMutationError,
)
from utils.duration import parse_duration
from utils.ui_constants import UTILITY_COLOR
from views.base import BaseView
from views.giveaways import running_embed
from views.proof_channel import reject_without_manage_channels

_NUMBER = re.compile(r"[0-9]+|[0-9]{1,3}(?:[.,][0-9]{3})+")
_TIMEOUT = 840  # a private message can be changed for 15 minutes
_COUNT_UP_TO = 5000  # members; above this "who could enter now" is left out

_PERIODS: tuple[tuple[int, str], ...] = (
    (0, "From the day the giveaway starts"),
    (7, "From 7 days before it starts"),
    (30, "From 30 days before it starts"),
    (90, "From 90 days before it starts"),
    (365, "From a year before it starts"),
)
_WIN_KEEP: tuple[tuple[int, str], ...] = (
    (100, "A win changes nothing"),
    (50, "After a win: half the tickets"),
    (25, "After a win: a quarter of the tickets"),
    (10, "After a win: a tenth of the tickets"),
)


@dataclass
class Draft:
    """A giveaway that is not posted yet; the texts as staff typed them."""

    prize: str = ""
    duration: str = "1d"
    winners: str = "1"
    channel: discord.TextChannel | None = None
    rules: GiveawayRules = field(default=NO_RULES)

    def check(self) -> tuple[str, int, int]:
        """``(prize, winners, seconds)``, or :class:`GiveawayError`."""
        count = self.winners.strip()
        if not count.isdecimal():
            raise GiveawayError("The number of winners must be a whole number.")
        seconds = parse_duration(self.duration)
        if seconds is None:
            raise GiveawayError(
                "I couldn't read that duration. Use e.g. `30m`, `2h`, `1d12h`.",
            )
        winners = int(count)
        prize = giveaway_service.validate_request(self.prize, winners, seconds)
        return prize, winners, seconds

    def as_giveaway(self, guild_id: int, host_id: int) -> Giveaway:
        """How it would look if it was posted now."""
        prize, winners, seconds = self.check()
        now = datetime.now(tz=timezone.utc)
        return Giveaway(
            id=0,
            guild_id=guild_id,
            channel_id=self.channel.id if self.channel else 0,
            message_id=None,
            host_id=host_id,
            prize=prize,
            winners_count=winners,
            required_role_id=None,
            ends_at=now + timedelta(seconds=seconds),
            status=giveaway_service.STATUS_RUNNING,
            winner_ids=(),
            rules=self.rules,
            created_at=now,
        )


# ------------------------------------------------------------------ the forms


class GiveawayModal(discord.ui.Modal, title="Start a giveaway"):  # type: ignore[call-arg]
    """The three things every giveaway needs; the page with the rest follows."""

    prize: discord.ui.TextInput = discord.ui.TextInput(
        label="What can people win?",
        max_length=200,
    )
    duration: discord.ui.TextInput = discord.ui.TextInput(
        label="How long does it run?",
        placeholder="30m, 2h or 1d",
        max_length=20,
    )
    winners: discord.ui.TextInput = discord.ui.TextInput(
        label="How many winners?",
        max_length=3,
    )

    def __init__(self, cog: Any, draft: Draft | None = None, *, page: bool = False):
        super().__init__()
        self.cog = cog
        self.draft = draft or Draft()
        self.page = page  # opened from the page: change that one, open no other
        self.prize.default = self.draft.prize or None
        self.duration.default = self.draft.duration
        self.winners.default = self.draft.winners

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not await reject_without_manage_channels(interaction):
            return
        channel = self.draft.channel or interaction.channel
        if interaction.guild is None or not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(
                "Open this in the text channel where the giveaway should be.",
                ephemeral=True,
            )
            return
        typed = replace(
            self.draft,
            prize=self.prize.value,
            duration=self.duration.value,
            winners=self.winners.value,
            channel=channel,
        )
        try:
            typed.check()
        except GiveawayError as exc:
            await interaction.response.send_message(
                f"❌ {exc}",
                view=_FixView(interaction.user, self.cog, typed),
                ephemeral=True,
            )
            return
        if self.page:
            await _show(interaction, *await main_page(interaction, self.cog, typed))
            return
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        embed, view = await main_page(interaction, self.cog, typed)
        view.message = await safe_followup(
            interaction,
            embed=embed,
            view=view,
            ephemeral=True,
        )


class _FixView(BaseView):
    """Under "I couldn't read that": the form again, with what was typed."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        cog: Any,
        draft: Draft,
    ) -> None:
        super().__init__(author, timeout=_TIMEOUT)
        self.cog = cog
        self.draft = draft

    @discord.ui.button(label="Change it", style=discord.ButtonStyle.primary)
    async def change(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await interaction.response.send_modal(GiveawayModal(self.cog, self.draft))


def _whole(text: str, label: str, low: int, high: int) -> int:
    """What was typed as a whole number; empty is the lowest.

    ``1.000`` and ``1,000`` are a thousand; ``1.5`` is refused, not read as 15.
    """
    text = text.strip()
    if not text:
        return low
    if _NUMBER.fullmatch(text):
        value = int(re.sub("[.,]", "", text))
        if low <= value <= high:
            return value
    raise GiveawayError(f"“{label}” must be a whole number from {low:,} to {high:,}.")


def _box(label: str, value: int, *, placeholder: str = "0 = off") -> Any:
    return discord.ui.TextInput(
        label=label,
        default=str(value) if value else None,
        placeholder=placeholder,
        required=False,
        max_length=13,
    )


class _NumbersModal(discord.ui.Modal):
    """Number boxes that change the draft and show the page again.

    ``boxes`` is ``(field, label, now, lowest, highest)``; ``save`` turns the
    numbers into new rules.
    """

    def __init__(
        self,
        page: _Page,
        title: str,
        boxes: list[tuple[str, str, int, int, int]],
        save: Callable[[dict[str, int]], GiveawayRules],
        back_to: Callable[..., Any],
    ) -> None:
        super().__init__(title=title)
        self.page = page
        self.save = save
        self.back_to = back_to
        self.boxes: list[tuple[str, discord.ui.TextInput, str, int, int]] = []
        for name, label, now, low, high in boxes:
            box = _box(label, now, placeholder=f"{low:,} to {high:,}")
            self.boxes.append((name, box, label, low, high))
            self.add_item(box)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not await reject_without_manage_channels(interaction):
            return
        try:
            values = {
                name: _whole(box.value, label, low, high)
                for name, box, label, low, high in self.boxes
            }
        except GiveawayError as exc:
            await interaction.response.send_message(f"❌ {exc}", ephemeral=True)
            return
        self.page.draft.rules = self.save(values)
        await _show(interaction, *self.back_to(self.page))


# ------------------------------------------------------------------ the pages


async def _show(
    interaction: discord.Interaction,
    embed: discord.Embed,
    view: BaseView,
) -> None:
    view.message = interaction.message
    await safe_edit(interaction, embed=embed, view=view)


class _Page(BaseView):
    """One page of the menu; only for who opened it, while they are staff."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        cog: Any,
        draft: Draft,
    ) -> None:
        super().__init__(author, timeout=_TIMEOUT)
        self.cog = cog
        self.draft = draft

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await super().interaction_check(
            interaction,
        ) and await reject_without_manage_channels(interaction)

    def change(self, **changes: Any) -> None:
        self.draft.rules = replace(self.draft.rules, **changes)

    async def to_main(self, interaction: discord.Interaction) -> None:
        if await safe_defer(interaction):
            await _show(
                interaction,
                *await main_page(interaction, self.cog, self.draft),
            )


async def _could_enter(guild: discord.Guild, giveaway: Giveaway) -> str:
    """How many members meet the requirements now, when that can be known."""
    if (
        not giveaway.rules.has_requirements
        or guild.chunked is not True
        or len(guild.members) > _COUNT_UP_TO
    ):
        return ""
    people = {m.id: m for m in guild.members if not m.bot}
    able = len(await giveaway_service.weigh(giveaway, people, people.get))
    return f"\nRight now **{able:,}** of {len(people):,} members could enter."


async def main_page(
    interaction: discord.Interaction,
    cog: Any,
    draft: Draft,
) -> tuple[discord.Embed, BuilderView]:
    """The giveaway as it will look, with everything that can be changed."""
    guild = interaction.guild
    assert guild is not None  # noqa: S101 — the form checked it
    giveaway = draft.as_giveaway(guild.id, interaction.user.id)
    embed = running_embed(giveaway, 0)
    where = draft.channel.mention if draft.channel else "this channel"
    embed.title = f"👀 Preview: {embed.title}"
    embed.add_field(
        name="Not posted yet",
        value=(
            f"It goes to {where}."
            + ("" if draft.rules.has_requirements else "\nEverybody can enter.")
            + ("" if draft.rules.has_chances else "\nEverybody has the same chance.")
            + await _could_enter(guild, giveaway)
        ),
        inline=False,
    )
    embed.set_footer(text="Only you can see this. Press Post it when it is right.")
    earlier = await giveaway_service.latest_rules(guild.id)
    if earlier is not None:
        earlier = earlier.only_roles(r.id for r in guild.roles)
        if earlier in (draft.rules, NO_RULES):
            earlier = None
    return embed, BuilderView(interaction.user, cog, draft, earlier)


class BuilderView(_Page):
    """The first page: preview, channel, and the way to the other pages."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        cog: Any,
        draft: Draft,
        earlier: GiveawayRules | None,
    ) -> None:
        super().__init__(author, cog, draft)
        self.earlier = earlier
        self.posting = False
        if earlier is None:
            self.remove_item(self.same_rules)
        if draft.channel is not None:
            self.channel.default_values = [
                discord.SelectDefaultValue(
                    id=draft.channel.id,
                    type=discord.SelectDefaultValueType.channel,
                ),
            ]

    @discord.ui.select(
        cls=discord.ui.ChannelSelect,
        channel_types=[discord.ChannelType.text],
        placeholder="Where to post it",
        row=0,
    )
    async def channel(
        self,
        interaction: discord.Interaction,
        select: discord.ui.ChannelSelect,
    ) -> None:
        guild = interaction.guild
        picked = guild.get_channel(select.values[0].id) if guild else None
        if not isinstance(picked, discord.TextChannel):
            await interaction.response.send_message(
                "I can't see that channel. Choose another.",
                ephemeral=True,
            )
            return
        self.draft.channel = picked
        await self.to_main(interaction)

    @discord.ui.button(
        label="Who can enter", emoji="🚪", style=discord.ButtonStyle.primary, row=1
    )
    async def who(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        await _show(interaction, *who_page(self))

    @discord.ui.button(
        label="Chances", emoji="🎟️", style=discord.ButtonStyle.primary, row=1
    )
    async def chances(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        await _show(interaction, *chances_page(self))

    @discord.ui.button(
        label="Prize, time and winners",
        emoji="✏️",
        style=discord.ButtonStyle.secondary,
        row=1,
    )
    async def basics(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        await interaction.response.send_modal(
            GiveawayModal(self.cog, self.draft, page=True),
        )

    @discord.ui.button(
        label="Same rules as last time",
        emoji="🔁",
        style=discord.ButtonStyle.secondary,
        row=1,
    )
    async def same_rules(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        if self.earlier is not None:
            self.draft.rules = self.earlier
        await self.to_main(interaction)

    @discord.ui.button(
        label="Post it", emoji="🎉", style=discord.ButtonStyle.success, row=2
    )
    async def post(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        if self.posting:
            return
        self.posting = True  # before any wait: a double press must not post two
        if not await safe_defer(interaction):
            self.posting = False
            return
        try:
            _prize, winners, _seconds = self.draft.check()
            text = await self.cog._start_giveaway(
                interaction.guild,
                self.draft.channel,
                interaction.user,
                prize=self.draft.prize,
                duration_text=self.draft.duration,
                winners=winners,
                required_role=None,
                rules=self.draft.rules,
            )
        except GiveawayError as exc:
            self.posting = False
            await safe_followup(interaction, f"❌ {exc}", ephemeral=True)
            return
        except Exception:
            self.posting = False
            raise
        self.stop()
        await interaction.edit_original_response(content=text, embed=None, view=None)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary, row=2)
    async def cancel(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        if not await safe_defer(interaction):
            return
        self.stop()
        await interaction.edit_original_response(
            content="Nothing was posted.",
            embed=None,
            view=None,
        )


def _page_embed(title: str, intro: str, lines: list[str], empty: str) -> discord.Embed:
    now = "\n".join(f"• {line}" for line in lines) or empty
    return discord.Embed(
        title=title,
        description=f"{intro}\n\n**Now**\n{now}",
        color=UTILITY_COLOR,
    )


class _RolePicker(discord.ui.RoleSelect):
    """Roles for one field of the rules; what is chosen is saved at once."""

    def __init__(
        self,
        field_name: str,
        placeholder: str,
        chosen: tuple[int, ...],
        row: int,
    ) -> None:
        super().__init__(
            placeholder=placeholder,
            min_values=0,
            max_values=gr.MAX_ROLES,
            default_values=[
                discord.SelectDefaultValue(
                    id=r, type=discord.SelectDefaultValueType.role
                )
                for r in chosen
            ],
            row=row,
        )
        self.field_name = field_name

    async def callback(self, interaction: discord.Interaction) -> None:
        page = self.view
        if not isinstance(page, WhoView):
            return
        # @everyone in the list would mean nothing, or shut out the whole server.
        picked = tuple(r.id for r in self.values if not r.is_default())
        page.change(**{self.field_name: picked})
        await _show(interaction, *who_page(page))


def who_page(page: _Page) -> tuple[discord.Embed, WhoView]:
    rules = page.draft.rules
    lines = gr.requirement_lines(rules, datetime.now(tz=timezone.utc))
    embed = _page_embed(
        "🚪 Who can enter",
        "Everything you set here must be true for a member. Somebody who can't "
        "enter sees privately what is missing, and it is checked again at the draw.",
        lines,
        "Everybody can enter.",
    )
    if rules.bypass_roles and not rules.has_requirements:
        embed.set_footer(text="The roles that skip the rest do nothing yet.")
    return embed, WhoView(page._author, page.cog, page.draft)


class WhoView(_Page):
    """Requirements: roles, level, time, scores."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        cog: Any,
        draft: Draft,
    ) -> None:
        super().__init__(author, cog, draft)
        rules = draft.rules
        self.add_item(_RolePicker("roles", "Roles a member needs", rules.roles, 0))
        self.add_item(
            _RolePicker(
                "excluded_roles",
                "Roles that can't enter",
                rules.excluded_roles,
                1,
            ),
        )
        self.add_item(
            _RolePicker(
                "bypass_roles",
                "Roles that skip the other requirements",
                rules.bypass_roles,
                2,
            ),
        )
        self.add_score.disabled = len(rules.scores) >= gr.MAX_SCORE_NEEDS
        if len(rules.roles) < 2:
            self.remove_item(self.any_or_all)
        self.any_or_all.label = (
            "One of the roles is enough" if rules.all_roles else "Ask for all the roles"
        )
        if not rules.scores:
            self.remove_item(self.drop_scores)

    @discord.ui.button(
        label="Level and time", emoji="📈", style=discord.ButtonStyle.primary, row=3
    )
    async def numbers(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        rules = self.draft.rules
        await interaction.response.send_modal(
            _NumbersModal(
                self,
                "Level and time",
                [
                    ("min_level", "Level at least", rules.min_level, 0, gr.MAX_LEVEL),
                    ("min_xp", "XP at least", rules.min_xp, 0, gr.MAX_XP),
                    (
                        "min_member_days",
                        "Days in this server",
                        rules.min_member_days,
                        0,
                        gr.MAX_DAYS,
                    ),
                    (
                        "min_account_days",
                        "Days old the Discord account is",
                        rules.min_account_days,
                        0,
                        gr.MAX_DAYS,
                    ),
                ],
                lambda values: replace(self.draft.rules, **values),  # type: ignore[arg-type]
                who_page,
            ),
        )

    @discord.ui.button(
        label="Add a score", emoji="🏆", style=discord.ButtonStyle.primary, row=3
    )
    async def add_score(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        await _show(interaction, *score_page(self))

    @discord.ui.button(
        label="Remove the scores", style=discord.ButtonStyle.secondary, row=3
    )
    async def drop_scores(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        self.change(scores=())
        await _show(interaction, *who_page(self))

    @discord.ui.button(label="All roles", style=discord.ButtonStyle.secondary, row=3)
    async def any_or_all(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        self.change(all_roles=not self.draft.rules.all_roles)
        await _show(interaction, *who_page(self))

    @discord.ui.button(
        label="Back", emoji="↩️", style=discord.ButtonStyle.secondary, row=4
    )
    async def back(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        await self.to_main(interaction)

    @discord.ui.button(
        label="Let everybody in", style=discord.ButtonStyle.secondary, row=4
    )
    async def clear(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        self.change(
            roles=(),
            all_roles=False,
            excluded_roles=(),
            bypass_roles=(),
            min_level=0,
            min_xp=0,
            min_member_days=0,
            min_account_days=0,
            scores=(),
        )
        await _show(interaction, *who_page(self))


def score_page(
    page: _Page,
    board: str | None = None,
    days: int = 7,
) -> tuple[discord.Embed, ScoreView]:
    embed = discord.Embed(
        title="🏆 Ask for a score",
        description=(
            "Members must have scored this much on one leaderboard. Days are "
            "counted in UTC, and what they do while the giveaway runs counts too.\n\n"
            "Choose what counts and from when, then press **How much?**"
        ),
        color=UTILITY_COLOR,
    )
    return embed, ScoreView(page, board, days)


class ScoreView(_Page):
    """Choose a leaderboard category and a period, then the amount."""

    def __init__(self, page: _Page, board: str | None, days: int) -> None:
        super().__init__(page._author, page.cog, page.draft)
        self.board = board
        self.days = days
        self.what.options = [
            discord.SelectOption(
                label=p.select_label,
                value=p.name,
                emoji=p.select_emoji,
                default=p.name == board,
            )
            for p in gr.score_boards()
        ]
        self.when.options = [
            discord.SelectOption(label=text, value=str(n), default=n == days)
            for n, text in _PERIODS
        ]
        self.amount.disabled = board is None

    @discord.ui.select(cls=discord.ui.Select, placeholder="What counts?", row=0)
    async def what(
        self, interaction: discord.Interaction, select: discord.ui.Select
    ) -> None:
        await _show(interaction, *score_page(self, select.values[0], self.days))

    @discord.ui.select(cls=discord.ui.Select, placeholder="From when?", row=1)
    async def when(
        self, interaction: discord.Interaction, select: discord.ui.Select
    ) -> None:
        await _show(interaction, *score_page(self, self.board, int(select.values[0])))

    @discord.ui.button(
        label="How much?", emoji="🔢", style=discord.ButtonStyle.primary, row=2
    )
    async def amount(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        board = self.board
        provider = get_provider(board) if board else None
        if board is None or provider is None:
            return

        def save(values: dict[str, int]) -> GiveawayRules:
            rules = self.draft.rules
            kept = tuple(
                s for s in rules.scores if (s.board, s.days) != (board, self.days)
            )
            need = ScoreNeed(board, values["amount"], self.days)
            return replace(rules, scores=(*kept, need)[-gr.MAX_SCORE_NEEDS :])

        await interaction.response.send_modal(
            _NumbersModal(
                self,
                provider.select_label[:45],
                [("amount", "At least how much?", 0, 1, gr.MAX_SCORE)],
                save,
                who_page,
            ),
        )

    @discord.ui.button(
        label="Back", emoji="↩️", style=discord.ButtonStyle.secondary, row=2
    )
    async def back(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        await _show(interaction, *who_page(self))


def chances_page(page: _Page) -> tuple[discord.Embed, ChancesView]:
    embed = _page_embed(
        "🎟️ Chances",
        "The draw picks tickets. With extra tickets a member wins more easily, "
        "but everybody who may enter keeps at least one. Members see their own "
        "number and why. Earlier entries and wins in this server count.",
        gr.chance_lines(page.draft.rules),
        "Everybody has the same chance.",
    )
    return embed, ChancesView(page._author, page.cog, page.draft)


class ChancesView(_Page):
    """Extra tickets, fewer after a win, and the maximum."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        cog: Any,
        draft: Draft,
    ) -> None:
        super().__init__(author, cog, draft)
        self.after_win.options = [
            discord.SelectOption(
                label=text,
                value=str(keep),
                default=keep == draft.rules.win_keep,
            )
            for keep, text in _WIN_KEEP
        ]

    @discord.ui.select(
        cls=discord.ui.RoleSelect,
        placeholder="Give a role extra tickets",
        row=0,
    )
    async def role(
        self, interaction: discord.Interaction, select: discord.ui.RoleSelect
    ) -> None:
        role = select.values[0]
        now = dict(self.draft.rules.role_tickets)
        if role.is_default():
            await interaction.response.send_message(
                "Everybody has that role, so it would change nothing.",
                ephemeral=True,
            )
            return
        if role.id not in now and len(now) >= gr.MAX_ROLE_TICKETS:
            await interaction.response.send_message(
                f"At most {gr.MAX_ROLE_TICKETS} roles can give extra tickets. "
                "Choose one of them and fill in 0 to remove it.",
                ephemeral=True,
            )
            return

        def save(values: dict[str, int]) -> GiveawayRules:
            chosen = dict(self.draft.rules.role_tickets)
            chosen[role.id] = values["extra"]
            return replace(
                self.draft.rules,
                role_tickets=tuple((r, n) for r, n in chosen.items() if n),
            )

        await interaction.response.send_modal(
            _NumbersModal(
                self,
                f"Extra tickets for {role.name}"[:45],
                [
                    (
                        "extra",
                        "How many extra tickets? (0 removes it)",
                        now.get(role.id, 0),
                        0,
                        gr.MAX_EXTRA,
                    ),
                ],
                save,
                chances_page,
            ),
        )

    @discord.ui.select(cls=discord.ui.Select, row=1)
    async def after_win(
        self, interaction: discord.Interaction, select: discord.ui.Select
    ) -> None:
        self.change(win_keep=int(select.values[0]))
        await _show(interaction, *chances_page(self))

    @discord.ui.button(
        label="Set the numbers", emoji="🔢", style=discord.ButtonStyle.primary, row=2
    )
    async def numbers(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        rules = self.draft.rules
        await interaction.response.send_modal(
            _NumbersModal(
                self,
                "Extra tickets",
                [
                    (
                        "per_level",
                        "Extra for every level",
                        rules.per_level,
                        0,
                        gr.MAX_EXTRA,
                    ),
                    (
                        "per_month",
                        "Extra for every 30 days in the server",
                        rules.per_month,
                        0,
                        gr.MAX_EXTRA,
                    ),
                    (
                        "per_loss",
                        "Extra for each entry in a row without a win",
                        rules.per_loss,
                        0,
                        gr.MAX_EXTRA,
                    ),
                    (
                        "win_days",
                        "How many days a win counts against you",
                        rules.win_days,
                        1,
                        gr.MAX_WIN_DAYS,
                    ),
                    (
                        "max_tickets",
                        "Most tickets one member can have",
                        rules.max_tickets,
                        gr.MIN_MAX_TICKETS,
                        gr.MAX_MAX_TICKETS,
                    ),
                ],
                lambda values: replace(self.draft.rules, **values),  # type: ignore[arg-type]
                chances_page,
            ),
        )

    @discord.ui.button(
        label="Fill in a good start",
        emoji="✨",
        style=discord.ButtonStyle.secondary,
        row=2,
    )
    async def suggested(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        self.change(**gr.SUGGESTED_CHANCES)
        await _show(interaction, *chances_page(self))

    @discord.ui.button(
        label="Same chance for everybody", style=discord.ButtonStyle.secondary, row=2
    )
    async def equal(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        self.change(
            role_tickets=(),
            **{name: getattr(NO_RULES, name) for name in gr.SUGGESTED_CHANCES},
        )
        await _show(interaction, *chances_page(self))

    @discord.ui.button(
        label="Back", emoji="↩️", style=discord.ButtonStyle.secondary, row=3
    )
    async def back(
        self, interaction: discord.Interaction, _button: discord.ui.Button
    ) -> None:
        await self.to_main(interaction)


# ------------------------------------------------------------------- the list


class GiveawayListView(BaseView):
    """Under the list of running giveaways: start one, or switch them on first."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        cog: Any,
        *,
        enabled: bool,
    ) -> None:
        super().__init__(author)
        self.cog = cog
        # One of the two: a form that would be refused is no help.
        self.remove_item(self.turn_on if enabled else self.start)

    @discord.ui.button(
        label="Start a giveaway",
        emoji="🎉",
        style=discord.ButtonStyle.primary,
    )
    async def start(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if await reject_without_manage_channels(interaction):
            await interaction.response.send_modal(GiveawayModal(self.cog))

    @discord.ui.button(
        label="Turn giveaways on",
        emoji="🎉",
        style=discord.ButtonStyle.success,
    )
    async def turn_on(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction):
            return
        try:
            await SettingsMutationPipeline().set_value(
                interaction.guild,
                "proof_channel",
                "giveaways_enabled",
                True,
                interaction.user,
            )
        except UnauthorizedSettingsMutationError:
            await safe_followup(
                interaction,
                "Only server admins can turn giveaways on.",
                ephemeral=True,
            )
            return
        except SettingsMutationError:
            await safe_followup(
                interaction,
                "That could not be saved. Please try again.",
                ephemeral=True,
            )
            return
        embed, view = await self.cog._giveaway_list(interaction.guild, interaction.user)
        view.message = interaction.message
        await safe_edit(interaction, embed=embed, view=view)


__all__ = [
    "BuilderView",
    "ChancesView",
    "Draft",
    "GiveawayListView",
    "GiveawayModal",
    "ScoreView",
    "WhoView",
    "main_page",
]
