"""What the AI puts under its answer: a menu to open, or a setting to change.

The answer of the AI only names what was asked. Everything here is the bot's own: which
menus this person may open, what the setting is now, and who may press the button.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any, cast

import discord

from core.runtime.guild_resources import resolve_member
from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from core.runtime.ui_permissions import member_access_snapshot
from services.ai_setting_proposals import (
    OFFERED,
    Offered,
    spec_of,
    visible_destination,
    welcome_dependency,
)
from utils.ui_constants import INFO_COLOR, SUCCESS_COLOR
from views.base import BaseView
from views.private_panel import (
    PrivateLauncher,
    menus_are_private,
    remember_chat_panel,
)
from views.settings.labels import plain_value

logger = logging.getLogger("bot.views.ai.offers")

_MAX_MENUS = 3
_UNSET = object()


def _shown(offered: Offered, value: Any) -> str:
    spec = spec_of(offered)
    text = plain_value(value, getattr(spec, "input_hint", None))
    return text if len(text) <= 900 else text[:899] + "…"


class SettingProposalView(BaseView):
    """**Change it** and **Cancel**; after the change, **Undo**."""

    STANDARD_NAV = False

    def __init__(
        self,
        author: discord.Member | discord.User,
        key: str,
        value: Any,
        *,
        undo: bool = False,
        expected: Any = _UNSET,
    ) -> None:
        super().__init__(author, timeout=300)
        self.key = key
        self.value = value
        self.undo = undo
        self.expected = expected
        if undo:
            self.remove_item(self.cancel)
            self.change.label = "Undo"
            self.change.style = discord.ButtonStyle.secondary

    @discord.ui.button(label="Change it", style=discord.ButtonStyle.success)
    async def change(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        from services.settings_mutation import (
            SettingsMutationError,
            SettingsMutationPipeline,
            UnauthorizedSettingsMutationError,
            save_warning,
        )
        from services.settings_resolution import resolve_setting
        from views.settings.change_note import change_note

        if not await safe_defer(interaction):
            return
        offered = OFFERED[self.key]
        guild = interaction.guild
        if guild is None:
            return
        note = await change_note(guild.id, offered.subsystem, offered.name, self.value)
        if self.expected is not _UNSET:
            current = await resolve_setting(guild.id, offered.subsystem, offered.name)
            if current is None or current.value != self.expected:
                await safe_followup(
                    interaction,
                    "The setting changed or cannot be checked. Open a fresh preview.",
                    ephemeral=True,
                )
                return
        actor = resolve_member(guild, interaction.user.id)
        if actor is None or guild.unavailable:
            await safe_followup(
                interaction,
                "I can't verify your access. Reopen settings.",
                ephemeral=True,
            )
            return
        if (
            self.key == "welcome_channel"
            and self.value
            and not visible_destination(guild, actor, self.value)
        ):
            await safe_followup(
                interaction,
                "That channel is no longer available. Choose another in `!settings`.",
                ephemeral=True,
            )
            return
        try:
            result = await SettingsMutationPipeline().set_value(
                guild,
                offered.subsystem,
                offered.name,
                self.value,
                actor,
            )
        except UnauthorizedSettingsMutationError:
            await safe_followup(
                interaction,
                "Only an administrator of this server can change that.",
                ephemeral=True,
            )
            return
        except SettingsMutationError:
            logger.warning("proposed setting %s could not be confirmed", self.key)
            await safe_followup(
                interaction,
                "I could not confirm the save. Check `!settings` before retrying this "
                "setting.",
                ephemeral=True,
            )
            return
        self.stop()
        if warning := save_warning(result):
            await safe_edit(
                interaction, content=warning, embed=None, view=discord.ui.View()
            )
            return
        after = None
        if not self.undo:
            after = SettingProposalView(
                interaction.user,
                self.key,
                result.old_value,
                undo=True,
                expected=result.new_value,
            )
            after.message = interaction.message
        embed = discord.Embed(
            title="↩️ Changed back" if self.undo else "✅ Changed",
            description=(
                f"**{offered.label}** is now:\n{_shown(offered, result.new_value)}{note}"
            ),
            color=SUCCESS_COLOR,
        )
        reason = await welcome_dependency(guild.id, self.key, result.new_value)
        if reason:
            embed.set_footer(text=reason)
        current_actor = resolve_member(guild, interaction.user.id)
        if (
            current_actor is None
            or guild.unavailable
            or (
                self.key == "welcome_channel"
                and result.new_value
                and not visible_destination(guild, current_actor, result.new_value)
            )
        ):
            embed = discord.Embed(
                description="Saved. Reopen settings to review this change."
            )
            after = None
        # "None" leaves the old line and buttons where they are.
        await safe_edit(
            interaction,
            content="",
            embed=embed,
            view=after or discord.ui.View(),
        )

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        if not await safe_defer(interaction):
            return
        self.stop()
        embed = discord.Embed(description="Nothing has changed.", color=INFO_COLOR)
        await safe_edit(interaction, content="", embed=embed, view=discord.ui.View())


async def _proposal_actor(
    interaction: discord.Interaction, offered: Offered
) -> discord.Member | None:
    """The launcher and the incoming interaction both carry old member snapshots."""
    from governance.capability import actor_holds_capability

    guild = interaction.guild
    spec = spec_of(offered)
    if guild is None or guild.unavailable or spec is None:
        return None
    member = resolve_member(guild, interaction.user.id)
    if member is None:
        return None
    snapshot = member_access_snapshot(member)
    decision = await actor_holds_capability(member, guild, spec.capability_required)
    current = resolve_member(guild, interaction.user.id)
    if (
        not decision.allowed
        or guild.unavailable
        or current is None
        or member_access_snapshot(current) != snapshot
    ):
        return None
    return current


async def _setting(
    interaction: discord.Interaction,
    wanted: dict[str, Any],
) -> tuple[discord.Embed, SettingProposalView | None]:
    from services.settings_resolution import resolve_setting

    offered = OFFERED[wanted["key"]]
    guild = interaction.guild
    denied = discord.Embed(description="You cannot change this setting.")
    actor = await _proposal_actor(interaction, offered)
    if guild is None or actor is None:
        return denied, None
    target = wanted["key"] == "welcome_channel"
    if target and not visible_destination(guild, actor, wanted["value"]):
        return discord.Embed(description="That channel is no longer available."), None
    now = await resolve_setting(guild.id, offered.subsystem, offered.name)
    embed = discord.Embed(title=f"⚙️ {offered.label}", color=INFO_COLOR)
    previous = now.value if now is not None else None
    reason = await welcome_dependency(guild.id, wanted["key"], wanted["value"])
    if reason:
        embed.set_footer(text=reason)
    elif offered.subsystem == "welcome" and offered.name != "channel":
        channel = await resolve_setting(guild.id, "welcome", "channel")
        if channel is None or not channel.value:
            embed.set_footer(
                text="There is no welcome channel yet, so nothing is posted until "
                "you choose one.",
            )
    actor = await _proposal_actor(interaction, offered)
    if actor is None:
        return denied, None
    shown = _shown(offered, previous)
    if target:
        if not visible_destination(guild, actor, wanted["value"]):
            return discord.Embed(
                description="That channel is no longer available."
            ), None
        if previous and not visible_destination(guild, actor, previous):
            shown = "Unavailable"
    embed.add_field(
        name="Now",
        value=shown,
        inline=False,
    )
    embed.add_field(
        name="Will become",
        value=_shown(offered, wanted["value"]),
        inline=False,
    )
    return embed, SettingProposalView(
        actor,
        wanted["key"],
        wanted["value"],
        expected=previous,
    )


async def _menu(
    message: discord.Message,
    wanted: dict[str, Any],
) -> tuple[discord.Embed | None, BaseView] | None:
    from views.finder import (
        FindResultsView,
        build_results_embed,
        find_for,
        private_result,
        search_builder,
    )

    query = str(wanted["what"])
    results = (await find_for(message, query))[:_MAX_MENUS]
    if not results:
        return None
    hidden = await menus_are_private(getattr(message.guild, "id", None))
    if hidden and any(private_result(entry, personal=True) for entry in results):
        return None, PrivateLauncher(
            message,
            search_builder(query, message.author.id, limit=_MAX_MENUS),
            permission=None,
        )
    embed = build_results_embed(query, results)
    embed.title = "Open a menu"
    return embed, FindResultsView(message.author, query, results)


async def on_offer_requested(
    *,
    message: discord.Message,
    reply: discord.Message | None,
    kind: str,
    wanted: dict[str, Any],
) -> None:
    """``ai.offer_requested``: put the buttons under the answer the AI just gave."""
    if reply is None:
        return
    try:
        if kind == "setting":

            async def build(
                interaction: discord.Interaction,
            ) -> tuple[discord.Embed, discord.ui.View | None]:
                return await _setting(interaction, wanted)

            if await menus_are_private(getattr(message.guild, "id", None)):
                launcher = PrivateLauncher(message, build, permission=None)
                launcher.message = await reply.edit(view=launcher)
                return
            # _setting reads only who asked and where.
            asked = SimpleNamespace(
                user=message.author,
                guild=message.guild,
                guild_id=getattr(message.guild, "id", None),
            )
            embed, proposal = await _setting(cast(discord.Interaction, asked), wanted)
            message_out = await reply.edit(embed=embed, view=proposal)
            if proposal is not None:
                proposal.message = message_out
            return
        if wanted.get("what") == "role menu" and isinstance(wanted.get("value"), dict):
            from views.ai.role_menu_offer import show

            await show(message, reply, wanted)
            return
        made = await _menu(message, wanted)
        if made is None:
            await reply.edit(
                content="I couldn't find an available menu here. Some menus need staff access. "
                "Try `/help` → **Find something** privately with fewer words.",
            )
            return
        embed, view = made
        if embed is None:
            view.message = await reply.edit(view=view)
        else:
            view.message = await reply.edit(embed=embed, view=view)
        remember_chat_panel(view.message, message.author.id)
    except Exception:
        # The answer said that a button comes: never leave that standing.
        logger.warning("could not show the %s the AI offered", kind, exc_info=True)
        try:
            await reply.edit(
                content="I could not open that just now. Try `/help` → **Find something**."
            )
        except discord.HTTPException:
            pass


__all__ = ["SettingProposalView", "on_offer_requested"]
