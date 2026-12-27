"""Staff set up the start for new members: choose, preview, confirm, undo.

Private and for administrators. Choosing only stores what was chosen; the server
changes after the button under a preview, and not before.
"""

from __future__ import annotations

import io
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

import discord

from core.runtime import resources
from core.runtime.interaction_helpers import safe_defer, safe_edit
from services import adventurer_start
from services.adventurer_start_plan import ChannelChange, Preview, Start
from services.role_lifecycle_service import RoleLifecycleRequest, RoleLifecycleService
from utils.ui_constants import ERROR_COLOR, GENERAL_COLOR, SUCCESS_COLOR
from views.adventurer_start.button import post_start_message
from views.base import BaseView, interaction_is_admin
from views.private_panel import private_response

_TIMEOUT = 14 * 60  # a private message can be edited for fifteen minutes
_MAX_TEXT = 3900
_VIEW_WORDS = {True: "can see it", False: "can't see it", None: "no own rule"}
_CHANNEL_TYPES = [
    discord.ChannelType.text,
    discord.ChannelType.news,
    discord.ChannelType.voice,
    discord.ChannelType.stage_voice,
    discord.ChannelType.forum,
    discord.ChannelType.media,
    discord.ChannelType.category,
]


def _places(ids: Iterable[int], most: int = 25) -> str:
    ids = list(ids)
    more = f" and {len(ids) - most} more" if len(ids) > most else ""
    return " ".join(f"<#{i}>" for i in ids[:most]) + more


def _count(number: int, one: str) -> str:
    return f"{number} {one}" + ("" if number == 1 else "s")


# ------------------------------------------------------------------ the choices


class _AdminView(BaseView):
    """Checks the rights on every press: they may be gone since the page opened."""

    STANDARD_NAV = False

    def __init__(self, author: Any, guild: discord.Guild) -> None:
        super().__init__(author, timeout=_TIMEOUT)
        self.guild = guild

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False
        if interaction.guild_id == self.guild.id and interaction_is_admin(interaction):
            return True
        await interaction.response.send_message(
            "Only administrators can set up the start.",
            ephemeral=True,
        )
        return False

    async def show(
        self,
        interaction: discord.Interaction,
        embed: discord.Embed,
        view: discord.ui.View,
        file: discord.File | None = None,
    ) -> None:
        """Replace this page by another one."""
        await safe_edit(
            interaction,
            embed=embed,
            view=view,
            attachments=[file] if file else [],
        )
        if isinstance(view, BaseView):
            view.message = self.message
        self.stop()

    async def back(self, interaction: discord.Interaction, note: str = "") -> None:
        embed, view = await open_start_setup(self._author, self.guild, note=note)
        await self.show(interaction, embed, view)


class _Channels(discord.ui.ChannelSelect):  # type: ignore[type-arg]
    def __init__(
        self,
        placeholder: str,
        store: Callable[[int, list[int]], Awaitable[None]],
        chosen: list[int],
        *,
        row: int,
        one: bool = False,
    ) -> None:
        shown = chosen if len(chosen) <= 25 else []
        super().__init__(
            placeholder=placeholder[:150],
            channel_types=[discord.ChannelType.text] if one else _CHANNEL_TYPES,
            min_values=1 if one else 0,
            max_values=1 if one else 25,
            default_values=[
                discord.SelectDefaultValue(
                    id=i, type=discord.SelectDefaultValueType.channel
                )
                for i in shown
            ],
            row=row,
        )
        self.store = store

    async def callback(self, interaction: discord.Interaction) -> None:
        view: StartSetupView = self.view  # type: ignore[assignment]
        if await safe_defer(interaction):
            await self.store(view.guild.id, [c.id for c in self.values])
            await view.back(interaction)


class _Role(discord.ui.RoleSelect):  # type: ignore[type-arg]
    def __init__(self, role_id: int | None, *, locked: bool) -> None:
        super().__init__(
            placeholder="2. The role for adventurers",
            default_values=(
                [
                    discord.SelectDefaultValue(
                        id=role_id, type=discord.SelectDefaultValueType.role
                    )
                ]
                if role_id
                else []
            ),
            disabled=locked,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view: StartSetupView = self.view  # type: ignore[assignment]
        if await safe_defer(interaction):
            refused = await adventurer_start.choose_role(
                view.guild.id, self.values[0].id
            )
            await view.back(interaction, f"❌ {refused}" if refused else "")


async def _store_start(guild_id: int, ids: list[int]) -> None:
    await adventurer_start.choose_start_channel(guild_id, ids[0])


class StartSetupView(_AdminView):
    """The four choices, and the ways on."""

    def __init__(
        self,
        author: Any,
        guild: discord.Guild,
        start: Start,
        changed: int,
    ) -> None:
        super().__init__(author, guild)

        def there(ids: Iterable[int | None]) -> list[int]:
            # Discord refuses a page that names a deleted channel.
            return [
                i for i in ids if i and resources.resolve_channel(guild, channel_id=i)
            ]

        role = resources.resolve_role(guild, role_id=start.role_id or 0)
        locked = start.is_on or bool(changed)
        opens = there(start.open_ids)
        self.add_item(
            _Channels(
                "1. The channel for the start message",
                _store_start,
                there([start.start_channel_id]),
                row=0,
                one=True,
            )
        )
        self.add_item(_Role(role.id if role else None, locked=locked))
        self.add_item(
            _Channels(
                "3. Stays visible: rules, chat",
                adventurer_start.choose_visible,
                there(start.visible_ids),
                row=2,
            )
        )
        self.add_item(
            _Channels(
                (
                    f"4. {len(opens)} chosen; picking here replaces them"
                    if len(opens) > 25
                    else "4. Opens after choosing (a category is all in it)"
                ),
                adventurer_start.choose_open,
                opens,
                row=3,
            )
        )
        self.make_role_btn.disabled = locked or role is not None
        self.undo_btn.disabled = not locked

    @discord.ui.button(label="Make the role", emoji="🎭", row=4)
    async def make_role_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        if not await safe_defer(interaction):
            return
        result = await RoleLifecycleService().apply(
            self.guild,
            RoleLifecycleRequest(
                operation="create",
                name="Adventurer",
                color=discord.Color.gold(),
                reason="Start for new members",
            ),
            interaction.user,
        )
        step = result.steps[0]
        if step.ok:
            await adventurer_start.choose_role(self.guild.id, step.target_id)
            await self.back(interaction, "✅ Made the role **Adventurer**.")
        else:
            await self.back(interaction, f"❌ I could not make the role: {step.error}.")

    @discord.ui.button(label="Everything else", emoji="🗺️", row=4)
    async def everything_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        """All that newcomers see now, except the start and what stays visible."""
        if not await safe_defer(interaction):
            return
        number = await adventurer_start.choose_everything_else(self.guild)
        await self.back(
            interaction,
            f"✅ {_count(number, 'channel')} will open after choosing: all that "
            "newcomers can see now, except 1 and 3.",
        )

    @discord.ui.button(
        label="Preview",
        emoji="🔎",
        style=discord.ButtonStyle.primary,
        row=4,
    )
    async def preview_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        if await safe_defer(interaction):
            await show_preview(self, interaction)

    @discord.ui.button(label="Undo", emoji="↩️", row=4)
    async def undo_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        if await safe_defer(interaction):
            await show_undo(self, interaction)


async def open_start_setup(
    author: Any,
    guild: discord.Guild,
    *,
    note: str = "",
) -> tuple[discord.Embed, StartSetupView]:
    """The setup page as it is now, with *note* above it."""
    start = await adventurer_start.load(guild.id)
    changed = await adventurer_start.changed_count(guild.id)
    lines = [note, ""] if note else []
    if start.is_on:
        lines.append(f"🟢 **On.** {_count(changed, 'channel')} open after choosing.")
    elif changed:
        lines.append(
            f"🟠 **Not finished.** {_count(changed, 'channel')} changed already. "
            "Preview to go on, or undo."
        )
    else:
        lines.append("⚫ **Off.** Choosing here changes nothing on the server yet.")
    chosen = [
        (
            "1. Start message in",
            _places([start.start_channel_id] if start.start_channel_id else []),
        ),
        ("2. Role", f"<@&{start.role_id}>" if start.role_id else ""),
        ("3. Stays visible", _places(start.visible_ids)),
        ("4. Opens after choosing", _places(start.open_ids)),
    ]
    lines += [
        "",
        "New members press one button, choose a character and get a role that opens "
        "the server.",
        "",
        *(f"**{name}:** {value or '*not chosen*'}" for name, value in chosen),
        "",
        "**Everything else** fills in 4 with all that newcomers see now. Private "
        "channels stay private.",
    ]
    embed = discord.Embed(
        title="🧭 Start for new members",
        description="\n".join(lines),
        color=SUCCESS_COLOR if start.is_on else GENERAL_COLOR,
    )
    return embed, StartSetupView(author, guild, start, changed)


class OpenStartSetupButton(discord.ui.Button):  # type: ignore[type-arg]
    """On the Welcome page: opens the setup privately."""

    def __init__(self) -> None:
        super().__init__(label="Start for new members", emoji="🧭")

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not interaction_is_admin(interaction):
            await interaction.response.send_message(
                "Only administrators can set up the start.",
                ephemeral=True,
            )
            return
        embed, view = await open_start_setup(interaction.user, interaction.guild)
        await private_response(interaction, embed, view)


# ------------------------------------------------------------------ the preview


def _who(guild: discord.Guild, target_id: int) -> str:
    if target_id == guild.default_role.id:
        return "@everyone"
    return "I" if target_id == guild.me.id else f"<@&{target_id}>"


def _change_lines(guild: discord.Guild, changes: Iterable[ChannelChange]) -> list[str]:
    """Channels with the same change share a line."""
    same: dict[tuple[Any, ...], list[int]] = {}
    for change in changes:
        if change.views:
            same.setdefault((change.restores, change.views), []).append(
                change.channel_id
            )
    lines = []
    for (restores, views), ids in same.items():
        what = ", ".join(f"{_who(guild, t)} {_VIEW_WORDS[v]}" for t, v in views)
        lead = "Back as it was: " if restores else ""
        lines.append(f"{_places(ids, most=500)}\n-# {lead}{what}")
    return lines


def _embed(
    guild: discord.Guild,
    title: str,
    lines: list[str],
    *,
    bad: bool,
) -> tuple[discord.Embed, discord.File | None]:
    """The page; a list too long for Discord goes into a file with names."""
    text = "\n".join(lines)
    file = None
    if len(text) > _MAX_TEXT:
        full = text
        for channel in guild.channels:
            full = full.replace(f"<#{channel.id}>", f"#{channel.name}")
        for role in guild.roles:
            full = full.replace(f"<@&{role.id}>", f"@{role.name}")
        file = discord.File(io.BytesIO(full.encode()), filename="preview.txt")
        text = (
            "**The full list is in the file.**\n\n" + text[:_MAX_TEXT].rsplit(" ", 1)[0]
        )
    embed = discord.Embed(
        title=title,
        description=text,
        color=ERROR_COLOR if bad else GENERAL_COLOR,
    )
    return embed, file


def preview_lines(guild: discord.Guild, found: Preview) -> list[str]:
    """What staff read before they confirm."""
    lines = ["Nothing has changed yet.", ""]
    lines += [f"❌ {problem}" for problem in found.problems]
    lines += [f"⚠️ {note}" for note in found.notes]
    if found.by_hand:
        lines.append(
            f"⚠️ {_places(found.by_hand)} was changed by hand and stays as it is."
        )
    if found.role_id is None:
        return lines
    if found.start_channel_id:
        lines.append(f"📌 The start message goes in <#{found.start_channel_id}>.")
    people = len(found.losing) - found.losing_bots
    if found.losing:
        lines.append(
            f"👥 **{_count(people, 'member')} and {_count(found.losing_bots, 'bot')} "
            f"would lose channels** they see now. Give them <@&{found.role_id}> first "
            "and they keep everything."
        )
        if found.is_on:
            lines.append("-# This counts newcomers who have not chosen yet.")
    else:
        lines.append("👥 No member loses a channel.")
    if found.gaining:
        lines.append(
            f"👥 {_count(found.gaining, 'member')} would see channels they can't see now."
        )
    rows = _change_lines(guild, found.changes)
    lines += ["", "**What changes** (only who can see the channel)"]
    lines += rows or ["No channel."]
    lines += [
        "",
        f"**A newcomer then sees:** {_places(found.newcomer_sees, 60) or 'nothing'}",
    ]
    return lines


async def show_preview(
    page: _AdminView,
    interaction: discord.Interaction,
    note: str = "",
) -> None:
    found = await adventurer_start.preview(page.guild, interaction.user)
    lines = ([note, ""] if note else []) + preview_lines(page.guild, found)
    embed, file = _embed(page.guild, "🔎 Preview", lines, bad=bool(found.problems))
    await page.show(
        interaction, embed, PreviewView(page._author, page.guild, found), file
    )


class _ConfirmView(_AdminView):
    """A preview with its buttons; the first press counts, the rest do nothing."""

    def __init__(self, author: Any, guild: discord.Guild, found: Preview) -> None:
        super().__init__(author, guild)
        self.found = found

    async def _claim(self, interaction: discord.Interaction) -> bool:
        if self.is_finished() or not await safe_defer(interaction):
            return False
        self.stop()
        await self._progress(interaction, "⏳ Working…")
        return True

    @staticmethod
    async def _progress(interaction: discord.Interaction, text: str) -> None:
        await safe_edit(
            interaction,
            embed=discord.Embed(description=text, color=GENERAL_COLOR),
            view=discord.ui.View(),
            attachments=[],
        )

    @discord.ui.button(label="↩ Back", row=1)
    async def back_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        if await safe_defer(interaction):
            await self.back(interaction)


class PreviewView(_ConfirmView):
    def __init__(self, author: Any, guild: discord.Guild, found: Preview) -> None:
        super().__init__(author, guild, found)
        if found.problems:
            self.remove_item(self.give_btn)
            self.remove_item(self.without_btn)
            return
        self.remove_item(self.again_btn)
        if not found.losing:
            self.remove_item(self.give_btn)
            self.without_btn.label = "Confirm"
            self.without_btn.style = discord.ButtonStyle.success

    @discord.ui.button(
        label="Give them the role, then change",
        style=discord.ButtonStyle.success,
    )
    async def give_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        await self._apply(interaction, give_role=True)

    @discord.ui.button(
        label="Change without the role",
        style=discord.ButtonStyle.danger,
    )
    async def without_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        await self._apply(interaction, give_role=False)

    @discord.ui.button(label="Check again", emoji="🔎")
    async def again_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        if await safe_defer(interaction):
            await show_preview(self, interaction)

    async def _apply(
        self, interaction: discord.Interaction, *, give_role: bool
    ) -> None:
        if not await self._claim(interaction):
            return
        opens = any(not c.restores for c in self.found.changes)
        result = await adventurer_start.apply(
            self.guild,
            interaction.user,
            self.found,
            give_role=give_role,
            post=lambda channel: post_start_message(channel, opens=opens),
            progress=lambda text: self._progress(interaction, text),
        )
        if result.again:
            await show_preview(self, interaction, result.message)
        else:
            await self.back(interaction, result.message)


async def show_undo(
    page: _AdminView,
    interaction: discord.Interaction,
    note: str = "",
) -> None:
    found = await adventurer_start.preview_undo(page.guild)
    lines = [note, ""] if note else []
    lines += ["Nothing has changed yet. Undo switches the start off and does this:", ""]
    lines += [f"❌ {problem}" for problem in found.problems]
    lines += _change_lines(page.guild, found.changes) or ["No channel changes."]
    if found.by_hand:
        lines += [
            "",
            f"⚠️ {_places(found.by_hand, 100)}: somebody changed who can see it after "
            "the start did. It stays as it is now.",
        ]
    embed, file = _embed(
        page.guild, "↩️ Undo the start", lines, bad=bool(found.problems)
    )
    await page.show(interaction, embed, UndoView(page._author, page.guild, found), file)


class UndoView(_ConfirmView):
    @discord.ui.button(label="Undo it", style=discord.ButtonStyle.danger)
    async def confirm_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        if not await self._claim(interaction):
            return
        result = await adventurer_start.undo(
            self.guild,
            interaction.user,
            self.found,
            progress=lambda text: self._progress(interaction, text),
        )
        if result.again:
            await show_undo(self, interaction, result.message)
        else:
            await self.back(interaction, result.message)


__all__ = [
    "OpenStartSetupButton",
    "PreviewView",
    "StartSetupView",
    "UndoView",
    "open_start_setup",
    "preview_lines",
]
