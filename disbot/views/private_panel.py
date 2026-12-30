"""One private message per menu journey.

Use private_response for a private destination, including when a hub is
reachable from both slash and prefix commands. For slow builders first
call defer_private_panel. Use safe_edit for same-audience redraws, and
attach_back_button / carry_back for navigation. Keep public invitations,
exports, independent prompts and error notices separate from the menu.
"""

from __future__ import annotations

import io
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal, cast

import discord
from discord.ext import commands

from config import is_platform_owner
from core.runtime import guild_resources, usage
from core.runtime.interaction_helpers import is_private, safe_defer, safe_edit
from core.runtime.permission_checks import member_has_perms_or_owner
from utils.hub_registry import get_hub
from utils.subsystem_registry import SUBSYSTEMS
from views.base import BaseView
from views.navigation import help_nav_attachments, help_nav_send_kwargs

Panel = tuple[discord.Embed, discord.ui.View | None]


@dataclass(frozen=True)
class PrivateExport:
    content: str
    filename: str
    data: bytes


Builder = Callable[
    [discord.Interaction], Awaitable[Panel | list[Panel] | PrivateExport]
]
Permission = Literal[
    "member",
    "administrator",
    "manage_guild",
    "manage_roles",
    "manage_channels",
    "platform_owner",
]


# Game progress follows the audience of the command. Do not confuse this
# with authorization: task destinations still check visibility at click time.
_PLAYER_PANELS = frozenset(
    {
        "inventory",
        "xp",
        "treasury",
        "farm",
        "fishing",
        "mining",
        "creature",
        "creature_battle",
    }
)


def private_destination(target: str | None) -> bool:
    """Staff and operator destinations must never replace a channel message."""
    if not target:
        return False
    hub = get_hub(target)
    return (
        bool(hub and hub.minimum_tier != "user")
        or SUBSYSTEMS.get(target, {}).get("visibility_tier", "user") != "user"
    )


def private_menu_destination(target: str | None) -> bool:
    """Help and navigation must not publish the caller's wallet or bag.

    Explicit prefix commands keep their own audience via send_game_panel.
    Public gameplay remains in place. Staff panels always stay private.
    """
    return target in {"treasury", "inventory"} or private_destination(target)


def privileged(target: str | None) -> bool:
    """Destinations that require a fresh visibility check, regardless of audience."""
    return target in _PLAYER_PANELS or private_destination(target)


async def send_game_panel(
    ctx: commands.Context,
    build: Callable[[discord.Interaction], Awaitable[Panel]],
) -> None:
    """Render a player's own prefix result publicly, including any menu artwork.

    As in Help, builders read metadata only. Never use this for permissioned
    settings, exports, user preferences or another player's private lookup.
    """
    from cogs.help.route import HelpOpener

    opener = HelpOpener.from_ctx(ctx)
    embed, view = await build(cast(discord.Interaction, opener))
    message = await ctx.send(
        embed=embed,
        view=view,
        allowed_mentions=discord.AllowedMentions.none(),
        **help_nav_send_kwargs(view),
    )
    if view is not None and hasattr(view, "message"):
        view.message = message  # type: ignore[attr-defined]


class PrivateLauncher(BaseView):
    """The channel sees just a short-lived button bound to the invoking member."""

    def __init__(
        self,
        ctx: commands.Context | discord.Message,
        build: Builder,
        permission: Permission | None,
    ) -> None:
        super().__init__(ctx.author)
        self.actor_id = ctx.author.id
        self.guild_id = ctx.guild.id if ctx.guild else None
        self.build = build
        self.permission = permission

    def _authorized(self, interaction: discord.Interaction) -> bool:
        if self.permission == "member":
            return True
        if self.permission == "platform_owner":
            return is_platform_owner(interaction.user.id)
        return self.permission is None or member_has_perms_or_owner(
            interaction.user, **{self.permission: True}
        )

    def _can_deliver(self, interaction: discord.Interaction) -> bool:
        """The click's member snapshot can outlive a role change during a query."""
        if self.permission in (None, "member", "platform_owner"):
            return self._authorized(interaction)
        guild = interaction.guild
        if guild is None or guild.id != self.guild_id:
            return False
        member = guild_resources.resolve_member(guild, self.actor_id)
        return member is not None and member_has_perms_or_owner(
            member, **{self.permission: True}
        )

    @discord.ui.button(label="Open privately", style=discord.ButtonStyle.primary)
    async def open_panel(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        with usage.direct(
            interaction,
            "member.lookup" if self.permission == "member" else "admin.open",
        ) as observed:
            if (
                not self.guild_id
                or interaction.guild_id != self.guild_id
                or interaction.user.id != self.actor_id
                or not self._authorized(interaction)
            ):
                observed.outcome = "denied"
                await interaction.response.send_message(
                    "Only the bot owner can open this report."
                    if self.permission == "platform_owner"
                    else "Open your own panel with the command."
                    if self.permission == "member"
                    else "You cannot open this panel. Run the command again with the required server permission.",
                    ephemeral=True,
                )
                return
            # A deferred message update would target the shared launcher. Only
            # edit the separate, private original response created by this click.
            if interaction.response.is_done() or not await safe_defer(
                interaction, ephemeral=True, thinking=True
            ):
                observed.outcome = "unavailable"
                return
            try:
                result = await self.build(interaction)
                if not self._can_deliver(interaction):
                    observed.outcome = "denied"
                    await interaction.edit_original_response(
                        content="Could not verify access. Run the command again."
                    )
                    return
                if isinstance(result, PrivateExport):
                    # Every click gets its own file handle. Never reuse a closed upload.
                    await interaction.edit_original_response(
                        content=result.content,
                        attachments=[
                            discord.File(
                                io.BytesIO(result.data), filename=result.filename
                            )
                        ],
                        allowed_mentions=discord.AllowedMentions.none(),
                    )
                    return
                panels = result if isinstance(result, list) else [result]
                embed, view = panels[0]
                files = help_nav_attachments(view) if view is not None else []
                message = await interaction.edit_original_response(
                    embed=embed, view=view, attachments=files
                )
            except Exception:
                # The standard error handler logs the failure, but cannot reply
                # after defer. Resolve the private thinking state before re-raising.
                await interaction.edit_original_response(
                    content="Could not open this panel. Please try again."
                )
                raise
            if view is not None and hasattr(view, "message"):
                view.message = message  # type: ignore[attr-defined]
            for extra, controls in panels[1:]:
                if not self._can_deliver(interaction):
                    observed.outcome = "denied"
                    await interaction.followup.send(
                        "Could not verify access to more pages. Run the command again.",
                        ephemeral=True,
                    )
                    return
                followup = await interaction.followup.send(
                    embed=extra,
                    view=controls,
                    ephemeral=True,
                    wait=True,
                    **(help_nav_send_kwargs(controls) if controls else {}),
                )
                if controls is not None and hasattr(controls, "message"):
                    controls.message = followup  # type: ignore[attr-defined]


async def launch_private(
    ctx: commands.Context,
    build: Builder,
    *,
    permission: Permission | None = "administrator",
) -> None:
    """None is reserved for builders that re-evaluate their own access projection."""
    view = PrivateLauncher(ctx, build, permission)
    view.message = await ctx.send(
        "Only the person who ran the command can open this panel.",
        view=view,
    )


async def owner_report(ctx: commands.Context, content: str) -> None:
    """Recheck platform ownership when the result of a worker operation opens."""
    await private_report(ctx, content, permission="platform_owner")


async def private_report(
    ctx: commands.Context,
    content: str | None = None,
    *,
    embed: discord.Embed | None = None,
    permission: Permission = "administrator",
) -> None:
    """Deliver an already computed result without repeating an operator action."""
    if ctx.guild is None:
        # Owner commands can be invoked in a DM, already a private conversation.
        await ctx.send(
            content, embed=embed, allowed_mentions=discord.AllowedMentions.none()
        )
        return

    async def build(_: discord.Interaction) -> tuple[discord.Embed, None]:
        return (
            embed if embed is not None else discord.Embed(description=content)
        ), None

    await launch_private(ctx, build, permission=permission)


def _private_source(interaction: discord.Interaction) -> bool:
    return getattr(interaction, "type", None) in (
        discord.InteractionType.component,
        discord.InteractionType.modal_submit,
    ) and is_private(getattr(interaction, "message", None))


async def defer_private_panel(interaction: discord.Interaction) -> bool:
    """Reserve a new private reply only when there is no private panel to update."""
    return await safe_defer(
        interaction, ephemeral=True, thinking=not _private_source(interaction)
    )


async def private_response(
    interaction: discord.Interaction, embed: discord.Embed, view: discord.ui.View
) -> None:
    """Navigate in place on private menus. Never edit shared launchers.

    A thinking defer already reserved a separate reply. Only an unanswered
    press or a deferred update can safely replace the current screen.
    """
    if _private_source(interaction) and (
        not interaction.response.is_done()
        or interaction.response.type
        is discord.InteractionResponseType.deferred_message_update
    ):
        await safe_edit(
            interaction,
            embed=embed,
            view=view,
            attachments=help_nav_attachments(view),
            replace_panel=True,
        )
        return
    message: discord.Message
    kwargs = help_nav_send_kwargs(view)
    if interaction.response.is_done():
        message = await interaction.followup.send(
            embed=embed, view=view, ephemeral=True, wait=True, **kwargs
        )
    else:
        await interaction.response.send_message(
            embed=embed, view=view, ephemeral=True, **kwargs
        )
        message = await interaction.original_response()
    if hasattr(view, "message"):
        view.message = message  # type: ignore[attr-defined]
