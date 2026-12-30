"""Open the one panel where a thing is configured or used, by its short name.

Setup's "More to set up" list and the plain-language finder both have to land
people on a panel. This is the single place that turns a destination into that
panel, so the same task ends in the same place wherever it was started:

* ``settings:<feature>``: the feature's editable ``!settings`` page (admins).
* ``config:<name>``: one of the setup panels in
  :mod:`views.settings.domain_openers` (admins).
* ``hub:<name>``: the Settings home, command access, or AI in this channel
  (admins).
* ``panel:<feature>``: the feature's own panel, the one Help opens.
* ``member:<name>``: something about the person asking, for everyone; also
  ``member:<feature>.<preference>`` for one declared choice.

Opening is navigation only. The panel that opens re-checks authority on every
click, as it does when it is opened by its command.
"""

from __future__ import annotations

import logging

import discord

from core.runtime import participation_schema
from services.task_finder import TASKS, Entry
from views.base import BaseView, interaction_is_admin
from views.private_panel import privileged
from views.scope_panel import ScopeError, open_scope

logger = logging.getLogger("bot.views.settings.destinations")

_CONFIG_OPENERS: dict[str, str] = {
    "help_desk": "open_ticket_config",
    "starboard": "open_starboard_config",
    "blocked_words": "open_prohibited_words",
    "xp": "open_xp_config",
    "help_appearance": "open_help_editor",
}

_ADMIN_KINDS = frozenset({"settings", "config", "hub"})


class DestinationError(Exception):
    """The panel cannot be opened; ``str(exc)`` is safe to show the person."""


def needs_admin(destination: str) -> bool:
    """True when only server admins can open ``destination``."""
    return destination.partition(":")[0] in _ADMIN_KINDS


async def open_destination(
    interaction: discord.Interaction,
    destination: str,
) -> tuple[discord.Embed, discord.ui.View]:
    """Build the ``(embed, view)`` of ``destination`` for the clicking person.

    Raises :class:`DestinationError` when they may not open it or it
    could not be built. Permission is read now, not when the list was drawn.
    """
    kind, _, name = destination.partition(":")
    if interaction.guild is None:
        raise DestinationError("This only works inside a server.")
    if needs_admin(destination) and not interaction_is_admin(interaction):
        raise DestinationError("Only server admins can open that.")
    try:
        if kind == "settings":
            return await _open_settings(interaction, name)
        if kind == "config":
            from views.settings import domain_openers

            build = getattr(domain_openers, _CONFIG_OPENERS[name])
            return await build(interaction)  # type: ignore[no-any-return]
        if kind == "hub":
            return await _open_hub(interaction, name)
        if kind == "member":
            return await _open_member(interaction, name)
        if kind == "panel":
            return await _open_panel(interaction, name)
    except DestinationError:
        raise
    except ScopeError as exc:
        raise DestinationError(str(exc)) from exc
    except Exception as exc:
        logger.warning("could not open %r", destination, exc_info=True)
        raise DestinationError(
            "That panel could not be opened just now. Please try again.",
        ) from exc
    raise DestinationError("That panel no longer exists.")


async def _open_settings(
    interaction: discord.Interaction,
    subsystem: str,
) -> tuple[discord.Embed, discord.ui.View]:
    from views.settings.open_settings import (
        build_settings_page,
        settings_manager_enabled,
    )

    if not await settings_manager_enabled(interaction.guild_id or 0):
        raise DestinationError("Settings are turned off for this server.")
    return await build_settings_page(interaction, subsystem)


async def _open_hub(
    interaction: discord.Interaction,
    name: str,
) -> tuple[discord.Embed, discord.ui.View]:
    guild_id = interaction.guild_id
    if name == "command_access":
        from views.settings.edit_command_access import open_command_access

        return await open_command_access(interaction)
    if name == "settings":
        from views.settings.hub import SettingsHubView

        view = await SettingsHubView.create(interaction.user, guild_id)
        return SettingsHubView.build_embed(), view
    if name == "ai_server":
        from views.ai.policy.server import ServerAI

        return await open_scope(interaction, ServerAI())
    if name == "ai_pictures":
        from views.ai.policy.pictures import SeesPictures

        return await open_scope(interaction, SeesPictures())
    if name == "ai_here":
        from views.ai.policy.where import AIReplies

        # In a thread, its channel: threads follow it.
        channel = interaction.channel
        return await open_scope(
            interaction,
            AIReplies(getattr(channel, "parent", None) or channel),
        )
    raise DestinationError("That panel no longer exists.")


async def _open_member(
    interaction: discord.Interaction,
    name: str,
) -> tuple[discord.Embed, discord.ui.View]:
    if name == "roles":
        from views.roles.role_places import build_role_places

        return await build_role_places(interaction)
    if name.partition(".")[0] == "guide":
        from views.guide import build_guide

        return await build_guide(interaction, name.partition(".")[2] or "member")
    if name == "news":
        from views.whats_new import WhatsNewView

        news = WhatsNewView(interaction.user, staff=interaction_is_admin(interaction))
        return news.embed(), news
    if name == "preferences":
        from views.profile.home import build_home

        return await build_home(interaction)
    feature, _, preference = name.partition(".")
    schema = participation_schema.get_schema(feature)
    for spec in schema.preference_specs if schema is not None else ():
        if spec.name == preference:
            from views.profile.preference_scope import MyPreference

            return await open_scope(interaction, MyPreference(feature, spec))
    raise DestinationError("That panel no longer exists.")


def task_available(entry: Entry, viewer_id: int | None) -> bool:
    """An authorized panel may hide the specific control a search promises."""
    if entry.action == "schedule_post":
        from views.server_management.hub import posts_visible

        return posts_visible(viewer_id)
    return True


async def open_task_action(
    interaction: discord.Interaction, entry: Entry, *, results: BaseView | None = None
) -> tuple[discord.Embed, discord.ui.View]:
    from services.help_projection import advertises_action

    if (
        entry not in TASKS
        or entry.destination != f"panel:{entry.subsystem}"
        or not await advertises_action(
            interaction, entry.subsystem, entry.panel_permission
        )
        or not task_available(entry, interaction.user.id)
    ):
        raise DestinationError(
            "That action is no longer available here. Open `/help` for current options."
        )
    if entry.action in {"role_menu", "role_reaction"}:
        from views.roles.hub_panel import _CtxAdapter
        from views.roles.reaction_panel import ReactionRolesPanel
        from views.roles.role_menu_builder import RoleMenuListView

        if interaction.guild is None:
            raise DestinationError("Open this inside a server.")
        if entry.action == "role_menu":
            menus = RoleMenuListView(
                interaction.user,
                interaction.guild,
                interaction.channel,
                parent=results,
                back_label="↩ Back to results",
            )
            return await menus.build_embed(), menus
        reactions = ReactionRolesPanel(_CtxAdapter(interaction))
        return await reactions.build_embed(), reactions
    return await _build_panel(interaction, entry.subsystem)


async def _open_panel(
    interaction: discord.Interaction,
    subsystem: str,
) -> tuple[discord.Embed, discord.ui.View]:
    if privileged(subsystem):
        from services import governance_service
        from services.governance_service import GovernanceContext

        visibility = await governance_service.resolve_visibility(
            GovernanceContext.from_interaction(interaction)
        )
        if subsystem not in visibility.visible_subsystems:
            raise DestinationError("That panel is not available to you here.")
    return await _build_panel(interaction, subsystem)


async def _build_panel(
    interaction: discord.Interaction, subsystem: str
) -> tuple[discord.Embed, discord.ui.View]:
    from views.settings.subsystem_view import _resolve_cog_for_subsystem

    cog = _resolve_cog_for_subsystem(interaction.client, subsystem)
    hook = getattr(cog, "build_help_menu_view", None) if cog else None
    if not callable(hook):
        raise DestinationError("That feature has no panel right now.")
    return await hook(interaction)  # type: ignore[no-any-return]


__all__ = ["DestinationError", "needs_admin", "open_destination"]
