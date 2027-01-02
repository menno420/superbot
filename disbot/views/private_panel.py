"""Where a menu appears: in the channel, or privately.

A menu opened with a prefix command is posted in the channel, for everyone to
see, unless the server turned on ``help.private_menus`` (off by default, owner
directive 2027-01-02). Only the member who ran the command can press it.
Slash commands and private messages stay private.

Use private_response for a staff or personal destination, including when a hub is
reachable from both slash and prefix commands. For slow builders first
call defer_private_panel. Use safe_edit for same-audience redraws, and
attach_back_button / carry_back for navigation. Keep public invitations,
exports, independent prompts and error notices separate from the menu.
"""

from __future__ import annotations

import io
import logging
from collections import OrderedDict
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

logger = logging.getLogger("bot.views.private_panel")

Panel = tuple[discord.Embed, discord.ui.View | None]

# message id -> the member who opened the menu that stands in the channel.
# Bounded; panel anchors cover persistent menus across a restart.
_CHAT_OWNERS: OrderedDict[int, int] = OrderedDict()
_CHAT_OWNER_LIMIT = 5000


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


async def menus_are_private(guild_id: int | None) -> bool:
    """Whether this server asked to hide menus opened with prefix commands."""
    if guild_id is None:
        return False
    try:
        from services.settings_resolution import resolve_value

        return bool(await resolve_value(guild_id, "help", "private_menus", False))
    except Exception:  # noqa: BLE001 — a failed read keeps the default
        logger.warning("could not read help.private_menus", exc_info=True)
        return False


def remember_chat_panel(message: object, user_id: int) -> None:
    """Note who opened a menu that was posted in the channel."""
    message_id = getattr(message, "id", None)
    if not isinstance(message_id, int):
        return
    _CHAT_OWNERS[message_id] = user_id
    _CHAT_OWNERS.move_to_end(message_id)
    while len(_CHAT_OWNERS) > _CHAT_OWNER_LIMIT:
        _CHAT_OWNERS.popitem(last=False)


async def is_own_chat_panel(interaction: discord.Interaction) -> bool:
    """A press on the clicker's own menu in the channel, which may change in place."""
    message = getattr(interaction, "message", None)
    if message is None or is_private(message) or interaction.guild_id is None:
        return False
    if await menus_are_private(interaction.guild_id):
        return False
    owner = _CHAT_OWNERS.get(message.id)
    if owner is None:
        try:
            from core.runtime import message_anchor_manager

            anchor = await message_anchor_manager.get_by_message_id(message.id)
        except Exception:  # noqa: BLE001 — unknown owner: answer privately
            return False
        owner = anchor["user_id"] if anchor else None
    return owner == interaction.user.id


async def _anchor(message: discord.Message, view: object, user_id: int) -> None:
    """Persistent menus check their owner against the anchor table."""
    from core.runtime.persistent_views import PersistentView

    if not isinstance(view, PersistentView) or message.guild is None:
        return
    try:
        from core.runtime import message_anchor_manager

        await message_anchor_manager.upsert(
            user_id,
            message.guild.id,
            message.channel.id,
            view.SUBSYSTEM,
            message.id,
        )
    except Exception:  # noqa: BLE001 — the menu is already posted
        logger.warning("could not anchor a channel menu", exc_info=True)


class _ChatReply:
    """``response`` and ``followup`` of a prefix command: both post in the channel."""

    def __init__(self, ctx: commands.Context) -> None:
        self._ctx = ctx

    def is_done(self) -> bool:
        return False

    async def defer(self, **_: object) -> None:
        return None

    async def send_message(
        self, content: str | None = None, **kwargs: object
    ) -> object:
        kwargs.pop("ephemeral", None)
        kwargs.pop("wait", None)
        return await self._ctx.send(content, **kwargs)  # type: ignore[call-overload]

    send = send_message


class _ChatOpener:
    """What a panel builder reads, taken from a prefix command instead of a press."""

    message = None
    type = None
    data: dict[str, object] = {}
    extras: dict[str, object] = {}

    def __init__(self, ctx: commands.Context) -> None:
        self.user = ctx.author
        self.guild = ctx.guild
        self.guild_id = ctx.guild.id if ctx.guild else None
        self.channel = getattr(ctx, "channel", None)
        self.channel_id = getattr(self.channel, "id", None)
        self.client = getattr(ctx, "bot", None)
        self.id = getattr(getattr(ctx, "message", None), "id", 0)
        self.app_permissions = getattr(ctx, "bot_permissions", None)
        self.response = self.followup = _ChatReply(ctx)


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
    remember_chat_panel(message, ctx.author.id)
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
    always_private: bool = False,
) -> None:
    """Open what a prefix command asked for.

    In the channel, unless the server hides menus or ``always_private`` is set
    (data that reaches beyond this server). ``None`` permission is reserved for
    builders that re-evaluate their own access projection.
    """
    view = PrivateLauncher(ctx, build, permission)
    guild_id = ctx.guild.id if ctx.guild else None
    if always_private or await menus_are_private(guild_id):
        view.message = await ctx.send(
            "Only the person who ran the command can open this panel.",
            view=view,
        )
        return
    await _post_in_channel(ctx, view)


async def _post_in_channel(ctx: commands.Context, gate: PrivateLauncher) -> None:
    """The same checks as the button, then post the result for everyone to see."""
    opener = cast(discord.Interaction, _ChatOpener(ctx))
    nobody = discord.AllowedMentions.none()
    if not gate._authorized(opener):
        await ctx.send(
            "Only the bot owner can open this report."
            if gate.permission == "platform_owner"
            else "You cannot open this panel. It needs a server permission you do not have.",
            delete_after=60,
        )
        return
    result = await gate.build(opener)
    if gate.guild_id is not None and not gate._can_deliver(opener):
        await ctx.send("Could not verify access. Run the command again.")
        return
    if isinstance(result, PrivateExport):
        await ctx.send(
            result.content,
            file=discord.File(io.BytesIO(result.data), filename=result.filename),
            allowed_mentions=nobody,
        )
        return
    for embed, panel in result if isinstance(result, list) else [result]:
        kwargs: dict = {"embed": embed, "allowed_mentions": nobody}
        if panel is not None:
            kwargs["view"] = panel
            card = help_nav_send_kwargs(panel)
            kwargs.update(card)
        message = await ctx.send(**kwargs)
        if panel is None:
            continue
        remember_chat_panel(message, gate.actor_id)
        await _anchor(message, panel, gate.actor_id)
        if hasattr(panel, "message"):
            panel.message = message  # type: ignore[attr-defined]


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
    """Reserve a new private reply only when there is no panel to update."""
    in_place = _private_source(interaction) or (
        getattr(interaction, "type", None)
        in (discord.InteractionType.component, discord.InteractionType.modal_submit)
        and await is_own_chat_panel(interaction)
    )
    return await safe_defer(interaction, ephemeral=True, thinking=not in_place)


async def private_response(
    interaction: discord.Interaction, embed: discord.Embed, view: discord.ui.View
) -> None:
    """Navigate in place on private menus and on the caller's own channel menu.

    Shared posts are never edited: they get a private reply.

    A thinking defer already reserved a separate reply. Only an unanswered
    press or a deferred update can safely replace the current screen.
    """
    own_chat = not _private_source(interaction) and await is_own_chat_panel(interaction)
    if (_private_source(interaction) or own_chat) and (
        not interaction.response.is_done()
        or interaction.response.type
        is discord.InteractionResponseType.deferred_message_update
    ):
        if own_chat and interaction.message is not None:
            if hasattr(view, "message"):
                view.message = interaction.message  # type: ignore[attr-defined]
            await _anchor(interaction.message, view, interaction.user.id)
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
