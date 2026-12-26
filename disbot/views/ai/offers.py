"""What the AI puts under its answer: a menu to open, or a setting to change.

The answer of the AI only names what was asked. Everything here is the bot's own: which
menus this person may open, what the setting is now, and who may press the button.
"""

from __future__ import annotations

import logging
from typing import Any

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services.ai_setting_proposals import OFFERED, Offered, spec_of
from utils.ui_constants import INFO_COLOR, SUCCESS_COLOR
from views.base import BaseView
from views.private_panel import PrivateLauncher
from views.settings.labels import plain_value

logger = logging.getLogger("bot.views.ai.offers")

_MAX_MENUS = 3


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
    ) -> None:
        super().__init__(author, timeout=300)
        self.key = key
        self.value = value
        self.undo = undo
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
        )
        from views.settings.change_note import change_note

        if not await safe_defer(interaction):
            return
        offered = OFFERED[self.key]
        guild = interaction.guild
        if guild is None:
            return
        note = await change_note(guild.id, offered.subsystem, offered.name, self.value)
        try:
            result = await SettingsMutationPipeline().set_value(
                guild,
                offered.subsystem,
                offered.name,
                self.value,
                interaction.user,
            )
        except UnauthorizedSettingsMutationError:
            await safe_followup(
                interaction,
                "Only an administrator of this server can change that.",
                ephemeral=True,
            )
            return
        except SettingsMutationError as exc:
            logger.warning("proposed setting %s was not saved: %s", self.key, exc)
            await safe_followup(
                interaction,
                "That could not be saved, so nothing has changed. `!settings` has the "
                "same setting.",
                ephemeral=True,
            )
            return
        self.stop()
        after = None
        if not self.undo:
            after = SettingProposalView(
                interaction.user,
                self.key,
                result.old_value,
                undo=True,
            )
            after.message = interaction.message
        embed = discord.Embed(
            title="↩️ Changed back" if self.undo else "✅ Changed",
            description=(
                f"**{offered.label}** is now:\n{_shown(offered, result.new_value)}{note}"
            ),
            color=SUCCESS_COLOR,
        )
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


async def _setting(
    message: discord.Message,
    wanted: dict[str, Any],
) -> tuple[discord.Embed, BaseView]:
    from services.settings_resolution import resolve_setting

    offered = OFFERED[wanted["key"]]
    assert message.guild is not None  # noqa: S101 - the stage answers in servers only
    now = await resolve_setting(message.guild.id, offered.subsystem, offered.name)
    embed = discord.Embed(title=f"⚙️ {offered.label}", color=INFO_COLOR)
    embed.add_field(
        name="Now",
        value=_shown(offered, now.value if now is not None else None),
        inline=False,
    )
    embed.add_field(
        name="Will become",
        value=_shown(offered, wanted["value"]),
        inline=False,
    )
    if offered.subsystem == "welcome" and offered.name != "channel":
        channel = await resolve_setting(message.guild.id, "welcome", "channel")
        if channel is None or not channel.value:
            embed.set_footer(
                text="There is no welcome channel yet, so nothing is posted until "
                "you choose one.",
            )
    return embed, SettingProposalView(message.author, wanted["key"], wanted["value"])


async def _menu(
    message: discord.Message,
    wanted: dict[str, Any],
) -> tuple[discord.Embed | None, BaseView] | None:
    from views.finder import (
        FindResultsView,
        build_results_embed,
        find_for,
        private_result,
    )

    query = str(wanted["what"])
    results = (await find_for(message, query))[:_MAX_MENUS]
    if not results:
        return None
    if any(private_result(entry) for entry in results):

        async def current(
            interaction: discord.Interaction,
        ) -> tuple[discord.Embed, discord.ui.View]:
            fresh = (await find_for(interaction, query))[:_MAX_MENUS]
            return build_results_embed(query, fresh), FindResultsView(
                interaction.user, query, fresh
            )

        return None, PrivateLauncher(message, current, permission=None)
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
                from governance.capability import actor_holds_capability

                spec = spec_of(OFFERED[wanted["key"]])
                if (
                    spec is None
                    or interaction.guild is None
                    or not (
                        await actor_holds_capability(
                            interaction.user,
                            interaction.guild,
                            spec.capability_required,
                        )
                    ).allowed
                ):
                    return discord.Embed(
                        description="You cannot change this setting."
                    ), None
                return await _setting(message, wanted)

            launcher = PrivateLauncher(message, build, permission=None)
            launcher.message = await reply.edit(view=launcher)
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
