"""Event sign-ups: the public message, the organiser's view and the panel.

:class:`SignupView` is an anchor-free :class:`PersistentView` (the
``GiveawayEntryView`` precedent): static custom_ids, registered once at boot
with every possible answer button, so the buttons keep working across restarts.
Which sign-up a click belongs to is read from the clicked message's id.

Counts are public. Names are shown only to the organiser and to staff, in a
private reply: "I can give up my place" is not something everybody should see
next to a name.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from datetime import datetime
from typing import Any

import discord

from core.runtime import resources
from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from core.runtime.permission_checks import member_has_perms_or_owner
from core.runtime.persistent_views import PersistentView, register
from services import event_signup_service
from services.event_signup_config import (
    DEFAULT_PARTLY_PERCENT,
    MAX_DETAILS_LEN,
    MAX_OPTIONS,
    MAX_TITLE_LEN,
    SIGNUP_EMOJI,
    SOCIAL_SEASON_TITLE,
    SignupOption,
    forecast,
    tally,
)
from services.event_signup_service import Answer, Signup, SignupError
from utils.ui_constants import GENERAL_COLOR
from views.base import BaseView, HubView

SIGNUP_COLOR = discord.Color.from_rgb(88, 101, 242)
CLOSED_COLOR = discord.Color.dark_grey()
ANSWER_CUSTOM_ID = "event_signup:answer:"
ORGANISER_CUSTOM_ID = "event_signup:organiser"

_FIELD_CAP = 1024
_BAR_CELLS = 10


def _ts(when: datetime, style: str) -> str:
    return f"<t:{int(when.timestamp())}:{style}>"


def option_text(option: SignupOption) -> str:
    """An answer as text: its emoji (if any) and its label."""
    return f"{option.emoji} {option.label}" if option.emoji else option.label


def _plural(count: int, one: str, many: str) -> str:
    return f"{count:,} {one if count == 1 else many}"


def forecast_text(signup: Signup, counts: Sequence[int]) -> str:
    """The "how far do we get" block of a sign-up that has a goal."""
    goal = signup.goal
    if goal is None:
        return ""
    result = forecast(signup.options, counts, goal)
    filled = result.percent * _BAR_CELLS // 100
    lines = [
        f"{'█' * filled}{'░' * (_BAR_CELLS - filled)} **{result.percent}%**",
        f"About **{result.expected:,}** of {goal.total:,} ⭐",
    ]
    if result.playing > goal.team_size:
        lines.append(
            f"{result.playing} players for {goal.team_size} places: "
            f"only the {goal.team_size} most active count here.",
        )
    else:
        lines.append(f"Playing: **{result.playing}** of {goal.team_size} places")
    if result.more_full_players:
        lines.append(
            "Still missing for 100%: as much as "
            + _plural(result.more_full_players, "full player", "full players")
            + " can collect",
        )
    partly = [o.share for o in signup.options if 0 < o.share < 100]
    note = f"A full player collects {goal.each:,} ⭐"
    if partly:
        note += f"; playing partly counts as {partly[0]}% of that"
    lines.append(f"-# {note}.")
    return "\n".join(lines)


def signup_embed(signup: Signup, answers: Sequence[Answer]) -> discord.Embed:
    """The public message: the event, a count per answer, the forecast."""
    counts = tally(len(signup.options), (a.option_index for a in answers))
    lines = [signup.details, ""] if signup.details else []
    lines += [
        f"{option_text(option)}: **{count:,}**"
        for option, count in zip(signup.options, counts, strict=True)
    ]
    lines.append("")
    if not signup.is_open:
        lines.append("**This sign-up is closed.** This is the final result.")
    else:
        lines.append("Press a button to answer. You can change it later.")
        if signup.closes_at is not None:
            lines.append(
                f"Closes {_ts(signup.closes_at, 'R')} ({_ts(signup.closes_at, 'f')})",
            )
    embed = discord.Embed(
        title=f"{SIGNUP_EMOJI} {signup.title}",
        description="\n".join(lines),
        color=SIGNUP_COLOR if signup.is_open else CLOSED_COLOR,
    )
    if signup.goal is not None:
        embed.add_field(
            name="Expected result with these answers",
            value=forecast_text(signup, counts),
            inline=False,
        )
    embed.set_footer(
        text=f"Sign-up #{signup.id} · {_plural(len(answers), 'answer', 'answers')} · "
        "only the organiser and staff see names",
    )
    return embed


def _mentions(user_ids: Sequence[int]) -> tuple[str, bool]:
    """Mentions that fit one embed field, and whether everybody fitted."""
    shown: list[str] = []
    used = 0
    for user_id in user_ids:
        mention = f"<@{user_id}>"
        if used + len(mention) + 1 > _FIELD_CAP - 30:
            return " ".join(shown) + f"\n…and {len(user_ids) - len(shown)} more", False
        shown.append(mention)
        used += len(mention) + 1
    return " ".join(shown) or "Nobody yet", True


def names_reply(
    signup: Signup,
    answers: Sequence[Answer],
    guild: discord.Guild | None,
) -> tuple[discord.Embed, discord.File | None]:
    """Who gave which answer; with a text file when the names do not all fit."""
    embed = discord.Embed(
        title=f"{SIGNUP_EMOJI} Who answered what",
        description=signup.title,
        color=SIGNUP_COLOR if signup.is_open else CLOSED_COLOR,
    )
    embed.set_footer(text=f"Sign-up #{signup.id} · only you can see this")
    everybody_fits = True
    listing: list[str] = []
    for index, option in enumerate(signup.options):
        user_ids = [a.user_id for a in answers if a.option_index == index]
        value, fits = _mentions(user_ids)
        everybody_fits = everybody_fits and fits
        embed.add_field(
            name=f"{option_text(option)} · {len(user_ids)}",
            value=value,
            inline=False,
        )
        listing.append(f"{option.label} ({len(user_ids)})")
        for user_id in user_ids:
            member = (
                resources.resolve_member(guild, user_id) if guild is not None else None
            )
            name = f"{member.display_name} ({member.name})" if member else "Unknown"
            listing.append(f"  {name} [{user_id}]")
    if everybody_fits:
        return embed, None
    data = io.BytesIO("\n".join(listing).encode("utf-8"))
    return embed, discord.File(data, filename=f"sign-up-{signup.id}.txt")


def can_organise(user: Any, signup: Signup) -> bool:
    """The person who posted the sign-up, or staff (Manage Channels)."""
    return getattr(user, "id", None) == signup.host_id or member_has_perms_or_owner(
        user,
        manage_channels=True,
    )


def _cog(interaction: discord.Interaction) -> Any:  # -> EventSignupCog | None
    get_cog = getattr(interaction.client, "get_cog", None)
    return get_cog("EventSignupCog") if get_cog else None


def _request_refresh(interaction: discord.Interaction, signup_id: int) -> None:
    cog = _cog(interaction)
    if cog is not None:
        cog.request_refresh(signup_id)


class _AnswerButton(discord.ui.Button):
    def __init__(self, index: int, option: SignupOption) -> None:
        super().__init__(
            label=option.label,
            emoji=option.emoji,
            style=(
                discord.ButtonStyle.success
                if option.share >= 100
                else discord.ButtonStyle.primary
                if option.share > 0
                else discord.ButtonStyle.secondary
            ),
            custom_id=f"{ANSWER_CUSTOM_ID}{index}",
            row=index // 3,  # at most three wide labels next to each other
        )
        self.index = index

    async def callback(self, interaction: discord.Interaction) -> None:
        # Answer Discord first: the database may take longer than 3 seconds.
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        message = interaction.message
        signup = (
            await event_signup_service.get_by_message(message.id) if message else None
        )
        if signup is None or not signup.is_open or self.index >= len(signup.options):
            await safe_followup(interaction, "This sign-up is closed.", ephemeral=True)
            return
        user_id = interaction.user.id
        chosen = option_text(signup.options[self.index])
        if await event_signup_service.current_answer(signup.id, user_id) == self.index:
            await safe_followup(
                interaction,
                f"**{chosen}** is already your answer.",
                view=TakeBackView(signup.id, interaction.user),
                ephemeral=True,
            )
            return
        if not await event_signup_service.answer(signup, user_id, self.index):
            await safe_followup(interaction, "This sign-up is closed.", ephemeral=True)
            return
        await safe_followup(
            interaction,
            f"Saved: **{chosen}**. Changed your mind? Press another button.",
            ephemeral=True,
        )
        _request_refresh(interaction, signup.id)


class _OrganiserButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(
            label="Organiser",
            emoji="⚙️",
            style=discord.ButtonStyle.secondary,
            custom_id=ORGANISER_CUSTOM_ID,
            row=2,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        message = interaction.message
        signup = (
            await event_signup_service.get_by_message(message.id) if message else None
        )
        if signup is None:
            await safe_followup(
                interaction, "I can't find this sign-up any more.", ephemeral=True
            )
            return
        if not can_organise(interaction.user, signup):
            await safe_followup(
                interaction,
                "Only the organiser and staff can see the names or close this sign-up.",
                ephemeral=True,
            )
            return
        answers = await event_signup_service.answers(signup.id)
        embed, file = names_reply(signup, answers, interaction.guild)
        await safe_followup(
            interaction,
            embed=embed,
            view=OrganiserView(signup, interaction.user) if signup.is_open else None,
            file=file,
            ephemeral=True,
        )


@register
class SignupView(PersistentView):
    """The answer buttons under a sign-up, plus the organiser's button.

    Without a sign-up it carries every possible button: that is the instance
    registered at boot. A closed sign-up keeps only the organiser's button, so
    the names stay available.
    """

    SUBSYSTEM = "event_signup"
    PANEL_ID = "event_signup_message"
    # Public message for every member — no Help / Back-to-hub controls.
    STANDARD_NAV = False

    def __init__(self, signup: Signup | None = None) -> None:
        super().__init__()
        if signup is None:
            options: Sequence[SignupOption] = [
                SignupOption(f"Answer {n + 1}") for n in range(MAX_OPTIONS)
            ]
        else:
            options = signup.options if signup.is_open else ()
        for index, option in enumerate(options):
            self.add_item(_AnswerButton(index, option))
        self.add_item(_OrganiserButton())

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        """Everybody may press: this message belongs to no single member."""
        return True


class TakeBackView(BaseView):
    """Private follow-up for a member who pressed their own answer again."""

    def __init__(self, signup_id: int, user: discord.abc.User) -> None:
        super().__init__(user, timeout=120)  # type: ignore[arg-type]
        self.signup_id = signup_id

    @discord.ui.button(label="Take back my answer", style=discord.ButtonStyle.secondary)
    async def take_back(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction):
            return
        gone = await event_signup_service.take_back(self.signup_id, interaction.user.id)
        await interaction.edit_original_response(
            content=(
                "Your answer is gone. You can still answer again."
                if gone
                else "This sign-up is closed, or you had no answer."
            ),
            view=None,
        )
        self.stop()
        if gone:
            _request_refresh(interaction, self.signup_id)


class OrganiserView(BaseView):
    """Under the private list of names: close the sign-up."""

    def __init__(self, signup: Signup, user: discord.abc.User) -> None:
        super().__init__(user)  # type: ignore[arg-type]
        self.signup = signup

    @discord.ui.button(label="Close the sign-up", style=discord.ButtonStyle.danger)
    async def close(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if not can_organise(interaction.user, self.signup):
            await interaction.response.send_message(
                "Only the organiser and staff can close this sign-up.",
                ephemeral=True,
            )
            return
        if not await safe_defer(interaction):
            return
        cog = _cog(interaction)
        closed = (
            await cog.close_signup(self.signup.id, actor_id=interaction.user.id)
            if cog is not None
            else None
        )
        await interaction.edit_original_response(
            content=(
                "Closed. The result stays in the channel, and ⚙️ Organiser still "
                "shows you the names."
                if closed
                else "This sign-up was already closed."
            ),
            view=None,
        )
        self.stop()


# ------------------------------------------------------------------ the panel


async def reject_non_staff(interaction: discord.Interaction) -> bool:
    """``False`` (already replied) when the member may not post a sign-up."""
    if member_has_perms_or_owner(interaction.user, manage_channels=True):
        return True
    await interaction.response.send_message(
        "❌ You need the **Manage Channels** permission to post a sign-up.",
        ephemeral=True,
    )
    return False


class _SignupModal(discord.ui.Modal):
    """Shared end of both forms: post in this channel and say how it went."""

    def __init__(self, cog: Any) -> None:
        super().__init__()
        self.cog = cog

    async def _post(self, interaction: discord.Interaction, **request: Any) -> None:
        if not await reject_non_staff(interaction):
            return
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        try:
            text = await self.cog.open_signup(
                interaction.guild,
                interaction.channel,
                interaction.user,
                **request,
            )
        except SignupError as exc:
            text = f"❌ {exc}"
        await safe_followup(interaction, text, ephemeral=True)


class SocialSeasonModal(_SignupModal, title="Bloons Social Season sign-up"):  # type: ignore[call-arg]
    """The ready-made Bloons answers, with the completion forecast."""

    event_title: discord.ui.TextInput = discord.ui.TextInput(
        label="Title",
        default=SOCIAL_SEASON_TITLE,
        max_length=MAX_TITLE_LEN,
    )
    closes: discord.ui.TextInput = discord.ui.TextInput(
        label="Close after (empty: until you close it)",
        placeholder="12h, 3d or 1w",
        required=False,
        max_length=20,
    )
    partly: discord.ui.TextInput = discord.ui.TextInput(
        label="Playing partly counts as how many %?",
        default=str(DEFAULT_PARTLY_PERCENT),
        max_length=3,
    )
    details: discord.ui.TextInput = discord.ui.TextInput(
        label="Extra text (optional)",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=MAX_DETAILS_LEN,
    )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        raw = self.partly.value.strip().rstrip("%").strip()
        if not raw.isdecimal() or not 1 <= int(raw) <= 99:
            await interaction.response.send_message(
                "❌ Playing partly must be a number from 1 to 99.",
                ephemeral=True,
            )
            return
        await self._post(
            interaction,
            title=self.event_title.value,
            closes=self.closes.value,
            details=self.details.value,
            partly_percent=int(raw),
        )


class EventModal(_SignupModal, title="Sign-up for an event"):  # type: ignore[call-arg]
    """Any other event: the organiser writes the question and the answers."""

    event_title: discord.ui.TextInput = discord.ui.TextInput(
        label="What is the event?",
        placeholder="Movie night on Friday",
        max_length=MAX_TITLE_LEN,
    )
    answers: discord.ui.TextInput = discord.ui.TextInput(
        label="Answers, one per line (2 to 5)",
        style=discord.TextStyle.paragraph,
        default="✅ I'm in\n🤔 Maybe\n❌ Can't make it",
        max_length=400,
    )
    closes: discord.ui.TextInput = discord.ui.TextInput(
        label="Close after (empty: until you close it)",
        placeholder="12h, 3d or 1w",
        required=False,
        max_length=20,
    )
    details: discord.ui.TextInput = discord.ui.TextInput(
        label="Extra text (optional)",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=MAX_DETAILS_LEN,
    )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await self._post(
            interaction,
            title=self.event_title.value,
            answers=self.answers.value,
            closes=self.closes.value,
            details=self.details.value,
        )


def panel_embed(signups: Sequence[Signup]) -> discord.Embed:
    """The open sign-ups of a server, with links."""
    lines = [
        "Post a message with buttons and see who is joining an event. "
        "It is posted in this channel.",
        "",
    ]
    if not signups:
        lines.append("No sign-ups are open.")
    for signup in signups[:15]:
        title = signup.title[:80]
        if signup.message_id is not None:
            url = (
                f"https://discord.com/channels/{signup.guild_id}/"
                f"{signup.channel_id}/{signup.message_id}"
            )
            title = f"[{title}]({url})"
        closes = f" · closes {_ts(signup.closes_at, 'R')}" if signup.closes_at else ""
        lines.append(f"**#{signup.id}** {title}{closes}")
    if len(signups) > 15:
        lines.append(f"…and {len(signups) - 15} more")
    return discord.Embed(
        title=f"{SIGNUP_EMOJI} Event sign-ups",
        description="\n".join(lines),
        color=GENERAL_COLOR,
    )


class SignupPanelView(HubView):
    """Post a sign-up, or look up the open ones."""

    SUBSYSTEM = "event_signup"

    def __init__(self, author: discord.Member | discord.User, cog: Any) -> None:
        super().__init__(author)
        self.cog = cog

    @discord.ui.button(
        label="Bloons Social Season",
        emoji="🎈",
        style=discord.ButtonStyle.primary,
        row=0,
    )
    async def social_season(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if await reject_non_staff(interaction):
            await interaction.response.send_modal(SocialSeasonModal(self.cog))

    @discord.ui.button(
        label="Another event",
        emoji="📅",
        style=discord.ButtonStyle.primary,
        row=0,
    )
    async def other_event(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if await reject_non_staff(interaction):
            await interaction.response.send_modal(EventModal(self.cog))

    @discord.ui.button(
        label="Refresh",
        emoji="🔄",
        style=discord.ButtonStyle.secondary,
        row=0,
    )
    async def reload(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        if not await reject_non_staff(interaction):
            return
        if not await safe_defer(interaction) or interaction.guild is None:
            return
        signups = await event_signup_service.open_for_guild(interaction.guild.id)
        await safe_edit(interaction, embed=panel_embed(signups), view=self)
