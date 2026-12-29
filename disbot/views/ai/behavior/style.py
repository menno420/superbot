"""Change only tone, using the existing scoped editor and policy profiles."""

from __future__ import annotations

import logging
from typing import Any

import discord

from core.runtime import guild_resources
from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import ai_behavior_profile_service as behavior
from views.base import interaction_is_admin
from views.scope_panel import Choice, InEffect, ScopedSetting, ScopeError, open_scope

logger = logging.getLogger("bot.views.ai.style")


class ChatStyle(ScopedSetting):
    choices = tuple(
        Choice(label, label, detail) for label, detail in behavior.STYLES.items()
    )
    follow_label = "Remove this style"

    def __init__(self, guild_id: int, scope: str, target: int) -> None:
        self.guild_id, self.scope, self.target = guild_id, scope, target
        self.title = "Conversation style"

    def _place(self, interaction: discord.Interaction) -> Any:
        guild = interaction.guild
        if (
            not guild
            or guild.id != self.guild_id
            or not interaction_is_admin(interaction)
        ):
            raise ScopeError("Only administrators in this server can change its style.")
        if self.scope == "guild":
            return guild
        if self.scope == "category":
            place: Any = guild_resources.resolve_category(
                guild, category_id=self.target
            )
        else:
            place = guild_resources.resolve_channel(
                guild, channel_id=self.target, kind="text"
            )
        if place is None:
            raise ScopeError("This place is no longer available. Choose another.")
        return place

    def check(self, interaction: discord.Interaction) -> None:
        self._place(interaction)

    async def read(self, interaction: discord.Interaction) -> InEffect:
        place = self._place(interaction)
        self.title = "Conversation style · " + (
            "Server" if self.scope == "guild" else place.name
        )
        path = [("guild", self.guild_id, "the server")]
        if self.scope == "channel" and place.category_id:
            path.append(("category", place.category_id, "its category"))
        if self.scope != "guild":
            path.append((self.scope, self.target, "this " + self.scope))
        levels: list[tuple[str, str | None]] = [("SuperBot", "Standard")]
        active: list[str] = []
        source = "SuperBot"
        try:
            for scope, target, label in path:
                without = " + ".join(active) or "Standard"
                pid, name = await behavior.style_at(self.guild_id, scope, target)
                levels.append((label, name))
                if name:
                    active.append(name)
                    source = label
        except Exception as exc:
            raise ScopeError("Could not read the styles. Reopen Personality.") from exc
        return InEffect(
            value=" + ".join(active) or "Standard",
            decided_by=source,
            levels=tuple(levels),
            own=pid,
            picked=name,
            without=without,
            notes=(
                "Styles combine in order, from server to category to channel. A choice replaces only this place’s style.",
                "These are preferences. Reply permissions and wait times stay the same.",
            ),
        )

    async def write(self, interaction: discord.Interaction, own: object | None) -> None:
        self.check(interaction)
        try:
            await behavior.save_style(
                self.guild_id, self.scope, self.target, own, interaction.user
            )
        except Exception as exc:
            logger.warning(
                "Style save failed for guild %s", self.guild_id, exc_info=True
            )
            raise ScopeError(
                "Could not confirm the change. Reopen Personality to check the saved style."
            ) from exc


async def open_style(interaction: discord.Interaction, place: Any = None) -> None:
    from views.ai.behavior.chooser import _add_back_to_behavior

    if not await safe_defer(interaction):
        return
    guild_id = interaction.guild_id
    if not guild_id:
        await safe_followup(interaction, "Open this in a server.", ephemeral=True)
        return
    scope = (
        "guild"
        if place is None
        else ("category" if place.type is discord.ChannelType.category else "channel")
    )
    setting = ChatStyle(guild_id, scope, place.id if place else guild_id)
    try:
        embed, view = await open_scope(interaction, setting)
    except ScopeError as exc:
        await safe_followup(interaction, str(exc), ephemeral=True)
        return
    _add_back_to_behavior(view)
    await safe_edit(interaction, embed=embed, view=view)
