"""Speech styles: try one, see who is locked into one, and end a lock.

Trying a style is private and changes nothing: no lock, no repost, nothing
stored. Locks are set by staff, end by themselves, and are not a member's own
preference; the panel says so. Ending one goes through the cog (``stop``), which
owns the rules and the recap; permission is read again at the press.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import discord

from core.runtime.guild_resources import resolve_member
from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from core.runtime.permission_checks import member_has_perms_or_owner
from services.uwulock_service import SERVER_USER_ID, UwuLock
from utils.speech_engine import DEFAULT_STRENGTH, STRENGTHS
from utils.speech_styles import STYLES, get_style, rewrite_scored
from views.base import BaseView, HubView, member_is_admin

COLOR = discord.Color.from_rgb(255, 143, 199)
SAMPLE = "Hello everyone! Wait for me, I'll be there in 5 minutes with my friends."
STRENGTH_LABELS = {
    "light": "Light: easiest to read",
    "standard": "Standard",
    "strong": "Strong: the full act",
}

# Ends one lock; returns (recap, None) or (None, why not).
Stop = Callable[
    [discord.Interaction, int],
    Awaitable["tuple[str | None, discord.Embed | None]"],
]
# Builds this panel again, for what is running now.
Rebuild = Callable[
    [discord.Interaction],
    Awaitable["tuple[discord.Embed, discord.ui.View]"],
]


def build_try_embed(text: str, strength: str) -> discord.Embed:
    """``text`` in every style, side by side."""
    embed = discord.Embed(
        title="🗣️ Try a style",
        description=f"You wrote:\n{_quoted(text)}",
        color=COLOR,
    )
    for style in STYLES.values():
        said, score = rewrite_scored(style.key, text, strength)
        embed.add_field(
            name=f"{style.emoji} {style.label}",
            value=_quoted(said) if score else "Stays as you wrote it.",
            inline=False,
        )
    embed.set_footer(text="Only you see this. Nothing is posted, saved or locked.")
    return embed


def _quoted(text: str) -> str:
    lines = "\n".join(f"> {line}" for line in text.splitlines() if line.strip())
    return lines if len(lines) <= 1000 else f"{lines[:997]}…"


class _StrengthSelect(discord.ui.Select):  # type: ignore[type-arg]
    def __init__(self, picked: str) -> None:
        super().__init__(
            options=[
                discord.SelectOption(
                    label=STRENGTH_LABELS[key],
                    value=key,
                    default=key == picked,
                )
                for key in STRENGTHS
            ],
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view: TryView = self.view  # type: ignore[assignment]
        await interaction.response.edit_message(
            embed=build_try_embed(view.text, self.values[0]),
            view=TryView(interaction.user, view.text, self.values[0]),
        )


class TryView(BaseView):
    """Compare the styles, at another strength or with another text."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        text: str,
        strength: str = DEFAULT_STRENGTH,
    ) -> None:
        super().__init__(author)
        self.text = text
        self.picked = strength
        self.add_item(_StrengthSelect(strength))

    @discord.ui.button(label="Use my own text", emoji="✏️", row=1)
    async def own_text(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await interaction.response.send_modal(TryModal(self.picked))


class TryModal(discord.ui.Modal, title="Try a style"):  # type: ignore[call-arg]
    """The person's own words; read once and forgotten."""

    text: discord.ui.TextInput = discord.ui.TextInput(
        label="What do you want to say?",
        style=discord.TextStyle.paragraph,
        placeholder=SAMPLE,
        max_length=300,
    )

    def __init__(self, strength: str) -> None:
        super().__init__()
        self.strength = strength

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(
            embed=build_try_embed(self.text.value, self.strength),
            view=TryView(interaction.user, self.text.value, self.strength),
        )


def build_speech_embed(
    *,
    enabled: bool,
    server: UwuLock | None,
    locks: list[UwuLock],
) -> discord.Embed:
    """What the styles are, who talks in one now, and until when."""
    embed = discord.Embed(
        title="🗣️ Speech styles",
        description=(
            "Talk like "
            + ", ".join(f"{s.emoji} **{s.label}**" for s in STYLES.values())
            + ". Press **Try a style** to see how you would sound. "
            "Only you see that, and nothing changes."
        ),
        color=COLOR,
    )
    lines = []
    if server is not None:
        lines.append(
            f"🌐 **The whole server**: {_lock_line(server)}\n"
            "-# Staff and bots talk normally. Someone's own lock comes first.",
        )
    lines.extend(f"<@{lock.user_id}>: {_lock_line(lock)}" for lock in locks)
    if not enabled:
        lines = ["Locks are off in this server. An admin can turn them on in Settings."]
    embed.add_field(
        name="Locked into a style now",
        value=_whole_lines(lines) or "Nobody.",
        inline=False,
    )
    embed.add_field(
        name="What a lock does",
        value=(
            "Staff lock someone for a set time. Until it ends, their messages are "
            "posted again in that style, under their own name. It ends by itself; "
            "they can't end it themselves.\n"
            "-# Staff: `/speechlock add`, or right-click someone, Apps, Speechlock."
        ),
        inline=False,
    )
    return embed


def _whole_lines(lines: list[str], limit: int = 1000) -> str:
    """As many whole lines as fit, and how many more there are."""
    shown: list[str] = []
    for line in lines:
        if sum(map(len, shown)) + len(shown) + len(line) > limit:
            return "\n".join([*shown, f"and {len(lines) - len(shown)} more"])
        shown.append(line)
    return "\n".join(shown)


def _lock_line(lock: UwuLock) -> str:
    style = get_style(lock.style)
    return (
        f"{style.emoji} {style.label}, ends <t:{int(lock.unlock_at.timestamp())}:R>, "
        f"{lock.message_count} changed so far"
    )


def may_stop(member: object, user_id: int) -> bool:
    """Whether ``member`` may end this lock: the same rule as the commands."""
    if user_id == SERVER_USER_ID:
        return member_has_perms_or_owner(
            member,
            manage_guild=True,
            manage_messages=True,
        )
    return member_has_perms_or_owner(member, manage_messages=True)


class SpeechPanelView(HubView):
    """Try a style for everyone; end a lock for staff; settings for admins."""

    SUBSYSTEM = "uwulock"  # adds Help and Back

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild: discord.Guild,
        running: list[UwuLock],
        stop: Stop,
        rebuild: Rebuild,
    ) -> None:
        super().__init__(author)
        self._stop = stop
        self._rebuild = rebuild
        ending = [lock for lock in running if may_stop(author, lock.user_id)]
        # Apart from the members: 25 of them already fill the list.
        members = [lock for lock in ending if lock.user_id != SERVER_USER_ID]
        if members:
            self.add_item(_StopSelect(guild, members))
        if len(members) < len(ending):
            self.add_item(_StopServerButton())
        if member_is_admin(author):
            self.add_item(_SettingsButton())

    @discord.ui.button(
        label="Try a style",
        emoji="🗣️",
        style=discord.ButtonStyle.primary,
        row=0,
    )
    async def try_style(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await interaction.response.send_message(
            embed=build_try_embed(SAMPLE, DEFAULT_STRENGTH),
            view=TryView(interaction.user, SAMPLE),
            ephemeral=True,
        )

    async def end_lock(self, interaction: discord.Interaction, user_id: int) -> None:
        """End one lock, show the recap and redraw the panel."""
        if not may_stop(interaction.user, user_id):
            await interaction.response.send_message(
                "You can't end that lock any more.",
                ephemeral=True,
            )
            return
        if not await safe_defer(interaction):
            return
        recap, error = await self._stop(interaction, user_id)
        embed, view = await self._rebuild(interaction)
        await safe_edit(interaction, embed=embed, view=view)
        if error is not None:
            await safe_followup(interaction, embed=error, ephemeral=True)
            return
        await safe_followup(
            interaction,
            recap,
            allowed_mentions=discord.AllowedMentions.none(),
        )


class _StopServerButton(discord.ui.Button):  # type: ignore[type-arg]
    def __init__(self) -> None:
        super().__init__(label="End the server lock", emoji="🌐", row=0)

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.view.end_lock(interaction, SERVER_USER_ID)  # type: ignore[union-attr]


class _StopSelect(discord.ui.Select):  # type: ignore[type-arg]
    def __init__(self, guild: discord.Guild, locks: list[UwuLock]) -> None:
        def who(user_id: int) -> str:
            member = resolve_member(guild, user_id)
            return member.display_name if member else "Someone who left"

        super().__init__(
            placeholder="End someone's lock now…",
            options=[
                discord.SelectOption(
                    label=who(lock.user_id)[:100],
                    value=str(lock.user_id),
                    emoji=get_style(lock.style).emoji,
                )
                for lock in locks
            ],
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view: SpeechPanelView = self.view  # type: ignore[assignment]
        await view.end_lock(interaction, int(self.values[0]))


class _SettingsButton(discord.ui.Button):  # type: ignore[type-arg]
    def __init__(self) -> None:
        super().__init__(label="Settings", emoji="⚙️", row=0)

    async def callback(self, interaction: discord.Interaction) -> None:
        from views.settings.destinations import DestinationError, open_destination

        if not await safe_defer(interaction):
            return
        try:
            embed, page = await open_destination(interaction, "settings:uwulock")
        except DestinationError as exc:
            await safe_followup(interaction, str(exc), ephemeral=True)
            return
        await safe_edit(interaction, embed=embed, view=page)


__all__ = [
    "SAMPLE",
    "SpeechPanelView",
    "TryModal",
    "TryView",
    "build_speech_embed",
    "build_try_embed",
    "may_stop",
]
