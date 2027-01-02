from __future__ import annotations

import logging
from typing import Any, cast

import discord
from discord.ext import commands

from config import is_platform_owner
from core.runtime.interaction_helpers import has_other_view, next_tick, was_replaced
from core.runtime.permission_checks import member_has_perms_or_owner
from core.runtime.refusals import forbidden_text, permission_names

logger = logging.getLogger("bot.views")

# Canonical interaction lifecycle doctrine:
#
# - General interactive panels should inherit BaseView.
# - Ephemeral hub/navigation panels should inherit HubView.
# - Persistent cross-restart views should inherit PersistentView
#   (defined in core/runtime/persistent_views.py).
# - Game-state views may extend discord.ui.View directly when
#   specialized timeout cleanup, state coupling, or gameplay
#   lifecycle ownership is required.
#
# Divergence from these patterns should be intentional and documented.


async def send_panel(
    ctx: commands.Context,
    *,
    embed: discord.Embed,
    view: BaseView,
    file: discord.File | None = None,
    top: discord.Embed | None = None,
) -> discord.Message:
    """Send ``embed`` + ``view`` in ``ctx.channel`` and bind the message to view.

    Centralises the ``msg = await ctx.send(...); view.message = msg`` pattern
    so panel commands stay one line.  Binding ``view.message`` is what lets
    :meth:`BaseView.on_timeout` edit the message to disable the buttons when
    the view expires.

    *file* is an optional attachment (e.g. a rendered hero-card image the embed
    references via ``attachment://``); omitted keeps the embed-only behaviour
    byte-identical. *top* is an extra embed above it, for a picture.

    Returns the sent message so callers that still need the reference can
    use it directly.
    """
    if file is None:
        # A picture the view brings itself, above the text (``views.navigation``).
        card = getattr(view, "help_nav_card", None)
        file = card if isinstance(card, discord.File) else None
    if file is not None and top is not None:
        msg = await ctx.send(embeds=[top, embed], view=view, file=file)
    elif file is not None:
        msg = await ctx.send(embed=embed, view=view, file=file)
    else:
        msg = await ctx.send(embed=embed, view=view)
    view.message = msg
    if getattr(view, "_public", None) is False:
        from views.private_panel import remember_chat_panel

        remember_chat_panel(msg, ctx.author.id)
    return msg


async def handle_view_error(
    view: discord.ui.View | discord.ui.Modal,
    interaction: discord.Interaction,
    error: Exception,
    item: discord.ui.Item | None,  # type: ignore[type-arg]
) -> None:
    """Standard view-error handler: rich-context log + generic ephemeral.

    Used by :meth:`BaseView.on_error`, :meth:`PersistentView.on_error`, and
    the blackjack view subclasses (which extend ``discord.ui.View`` directly).
    Channel-management views in ``views/channels/`` keep their own
    ``on_error`` because they intentionally surface ``type(error).__name__``
    to admins for diagnosability.
    """
    # response_done distinguishes "raised before first response" from
    # "raised after defer" — these need different remediation in callbacks
    # (the former is a missing safe_defer; the latter is a service bug).
    response_done = interaction.response.is_done()
    logger.error(
        "View error | view=%s item_type=%s custom_id=%r label=%r "
        "user=%s guild=%s channel=%s message=%s response_done=%s",
        type(view).__name__,
        type(item).__name__,
        getattr(item, "custom_id", None),
        getattr(item, "label", None),
        getattr(interaction.user, "id", None),
        interaction.guild_id,
        interaction.channel_id,
        interaction.message.id if interaction.message else None,
        response_done,
        exc_info=error,
    )
    text = "An error occurred. Please try again."
    if isinstance(error, discord.Forbidden):
        guild = interaction.guild
        text = forbidden_text(interaction.channel, guild.me if guild else None)
    try:
        if response_done:
            # A callback that deferred first would otherwise end in silence.
            await interaction.followup.send(text, ephemeral=True)
        else:
            await interaction.response.send_message(text, ephemeral=True)
    except Exception:
        pass


async def still_has_permission(
    interaction: discord.Interaction, permission: str
) -> bool:
    """Re-check the opener's permission on a button, select or submitted form.

    A panel or modal can outlive the role that allowed it to open, so the check
    on the command is not enough.  Answers the press itself when it refuses.
    """
    if member_has_perms_or_owner(interaction.user, **{permission: True}):
        return True
    await interaction.response.send_message(
        "Your access changed, so nothing was done. This needs the "
        f"{permission_names([permission])} permission. A server admin can "
        "restore it; `/help` lists what you can still use.",
        ephemeral=True,
    )
    return False


async def _on_modal_error(
    modal: discord.ui.Modal, interaction: discord.Interaction, error: Exception
) -> None:
    await handle_view_error(modal, interaction, error, None)


async def _on_view_error(
    view: discord.ui.View,
    interaction: discord.Interaction,
    error: Exception,
    item: discord.ui.Item,  # type: ignore[type-arg]
) -> None:
    await handle_view_error(view, interaction, error, item)


def install_default_error_handlers() -> None:
    """Answer failures in forms and views that declare no ``on_error``.

    discord.py's own handler only logs, which leaves the member looking at
    "This interaction failed" or an endless "thinking".
    """
    discord.ui.Modal.on_error = _on_modal_error  # type: ignore[method-assign,assignment]
    discord.ui.View.on_error = _on_view_error  # type: ignore[method-assign,assignment]


def interaction_is_admin(interaction: discord.Interaction) -> bool:
    """Return ``True`` when the interacting user holds Discord administrator
    (or is the configured platform owner).

    Matches the ``@has_permissions(administrator=True)`` bar used by the typed
    admin commands.  Use it as a panel-callback authority re-check: a panel's
    entry point may not be admin-gated (e.g. opened via the Help menu), and
    :class:`BaseView` only locks a panel to its invoker, not to an authority.

    The configured **platform owner** (``config.BOT_OWNER_USER_ID``) always
    passes, so the bot owner can use admin config panels (AI, command access,
    setup) in any guild even without Discord permissions there.
    """
    if is_platform_owner(getattr(interaction.user, "id", None)):
        return True
    perms = getattr(interaction.user, "guild_permissions", None)
    return bool(perms is not None and perms.administrator)


def member_is_admin(member: object) -> bool:
    """Return ``True`` when ``member`` holds Discord administrator (or is the
    configured platform owner).

    The member-object counterpart of :func:`interaction_is_admin`, for view
    helpers that hold a ``discord.Member`` / ``discord.User`` rather than an
    ``Interaction``.  Both share the same single-source platform-owner check so
    the bot owner passes every admin config gate regardless of guild role.
    """
    if is_platform_owner(getattr(member, "id", None)):
        return True
    perms = getattr(member, "guild_permissions", None)
    return bool(perms is not None and getattr(perms, "administrator", False))


class LeavesNewScreensAlone:
    """For a view whose timer may run out after its message shows something else.

    Put it before ``discord.ui.View``, set ``message``, and ask :meth:`lost_message`
    before a timer edits that message.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._made_at = next_tick()

    def lost_message(self, message: discord.Message | None) -> bool:
        """Whether another screen took over ``message`` from this one."""
        if message is None:
            return False
        view = cast("discord.ui.View", self)
        return was_replaced(message.id, view, self._made_at) or has_other_view(
            message,
            view,
        )


class BaseView(LeavesNewScreensAlone, discord.ui.View):
    """Standard base for all SuperBot interactive panels.

    Enforces:
    - Invoker restriction (public=False, the default) or public access
    - Disable-on-timeout — never removes the view from the message
    - Message reference tracking for timeout editing
    - Standard nav: when the subclass declares ``SUBSYSTEM`` (and leaves
      ``STANDARD_NAV`` True), a 📚 Help button — and a ↩ Back-to-hub button
      when the subsystem has a ``parent_hub`` — are auto-attached on every
      construction, so a panel reached by *any* command stays one click from
      Help and its mother hub and never loses them on a redraw (owner
      directive 2026-06-23).
    """

    # Declared by panels that should carry standard nav (mirrors the
    # PersistentView contract). Empty ⇒ no auto-nav (confirmations, transient
    # sub-views). Set STANDARD_NAV = False to opt a SUBSYSTEM panel out.
    SUBSYSTEM: str = ""
    STANDARD_NAV: bool = True
    # A Discord permission name. When set, every press re-checks the member
    # still holds it, not only the command that opened the panel.
    REQUIRED_PERMISSION: str | None = None

    def __init__(
        self,
        author: discord.Member | discord.User,
        *,
        public: bool = False,
        timeout: int = 180,
    ) -> None:
        super().__init__(timeout=timeout)
        self._author = author
        self._public = public
        self.message: discord.Message | None = None
        # Optional help-nav image card (visual card engine H3): a
        # ``build_help_menu_view`` hook that renders a showpiece image card sets
        # this so every help-nav render site forwards it (the same card the
        # direct command shows). Default ``None`` = embed-only, the historical
        # behaviour for every panel. See ``views.navigation.help_nav_card``.
        self.help_nav_card: discord.File | None = None
        from views.navigation import attach_standard_nav

        attach_standard_nav(self)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not self._public and interaction.user.id != self._author.id:
            await interaction.response.send_message(
                "This panel isn't yours.",
                ephemeral=True,
            )
            return False
        if self.REQUIRED_PERMISSION:
            return await still_has_permission(interaction, self.REQUIRED_PERMISSION)
        return True

    async def on_timeout(self) -> None:
        if self.lost_message(self.message):
            return  # the message shows another screen by now; leave that alone
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]
        if self.message:
            try:
                await self.message.edit(view=self)
            except Exception as exc:
                logger.debug(
                    "%s.on_timeout: message.edit failed (msg=%s): %s",
                    type(self).__name__,
                    self.message.id,
                    exc,
                )

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item,  # type: ignore[type-arg]
    ) -> None:
        await handle_view_error(self, interaction, error, item)


class HubView(BaseView):
    """Interactive panel hub with the standard 180-second timeout.

    Centralises the ``timeout=180`` default that every hub view duplicated.
    Subclasses pass only ``author`` (or ``author, public=True`` for shared
    panels) — the timeout no longer needs to be repeated per cog.

    Use this for any view that anchors a panel command (e.g. ``!adminmenu``,
    ``!channelmenu``).  For one-off views with different timeouts (e.g. a
    20-second confirmation prompt) keep extending :class:`BaseView` directly.
    """

    DEFAULT_TIMEOUT = 180

    def __init__(
        self,
        author: discord.Member | discord.User,
        *,
        public: bool = False,
    ) -> None:
        super().__init__(author, public=public, timeout=self.DEFAULT_TIMEOUT)
