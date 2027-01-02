"""Moderation panel PersistentView — extracted from ``cogs/moderation_cog.py``.

Pattern B placement per ``docs/architecture.md`` §"PersistentView
placement": the view lives in views/ and the cog re-exports for the
persistent-view registry side-effect.

Importing this module triggers the ``@register`` decorator on
``ModPanelView`` so the persistent-view registry is populated before
``on_ready`` runs ``restore_anchors``.  Custom_ids (``mod:warn``,
``mod:timeout``, …) are unchanged from the pre-extraction layout so
existing panel anchors keep dispatching correctly after restart.

ModPanelView has a deliberate ``interaction_check`` override: the
moderation dashboard is a collaborative staff tool, so any member with
Moderate Members permission may interact (not just the invoker).
"""

from __future__ import annotations

import discord

from core.runtime import chat_panel_owners
from core.runtime.persistent_views import PersistentView, register
from core.runtime.ui_permissions import can_execute
from views.moderation.modals import (
    _BanModal,
    _ClearWarningsModal,
    _KickModal,
    _ModLogsModal,
    _TimeoutModal,
    _UnbanModal,
    _WarnModal,
)


@register
class ModPanelView(PersistentView):
    """Persistent moderation dashboard — any staff member with moderate_members can use it.

    Intentional exception to invoker-only ownership: moderation panels are
    collaborative staff tools.  Any moderator in the guild may interact.
    """

    SUBSYSTEM = "moderation"

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        # Behaviour-preserving OR-gate: the historical Moderate Members check OR
        # the moderator-tier capability (e.g. a configured moderator role —
        # ADR-008).  The panel is reachable via the Help menu, which is not
        # admin-gated, so this is the panel's authority boundary
        # (docs/capability-authority.md §4).
        if await chat_panel_owners.refuse_other_member(interaction):
            return False
        perms = getattr(interaction.user, "guild_permissions", None)
        if perms is not None and perms.moderate_members:
            return True
        if await can_execute(interaction, "moderation.warn.apply"):
            return True
        await interaction.response.send_message(
            "❌ You need Moderate Members permission or the configured "
            "moderator role to use this panel.",
            ephemeral=True,
        )
        return False

    @discord.ui.button(
        label="⚠️ Warn",
        style=discord.ButtonStyle.primary,
        row=0,
        custom_id="mod:warn",
    )
    async def warn_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        await _WarnModal().open_for(interaction)

    @discord.ui.button(
        label="⏳ Timeout",
        style=discord.ButtonStyle.primary,
        row=0,
        custom_id="mod:timeout",
    )
    async def timeout_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        await _TimeoutModal().open_for(interaction)

    @discord.ui.button(
        label="👢 Kick",
        style=discord.ButtonStyle.danger,
        row=0,
        custom_id="mod:kick",
    )
    async def kick_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        await _KickModal().open_for(interaction)

    @discord.ui.button(
        label="🚫 Ban",
        style=discord.ButtonStyle.danger,
        row=1,
        custom_id="mod:ban",
    )
    async def ban_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        await _BanModal().open_for(interaction)

    @discord.ui.button(
        label="✅ Unban",
        style=discord.ButtonStyle.success,
        row=1,
        custom_id="mod:unban",
    )
    async def unban_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        await _UnbanModal().open_for(interaction)

    @discord.ui.button(
        label="📋 Mod Logs",
        style=discord.ButtonStyle.grey,
        row=1,
        custom_id="mod:logs",
    )
    async def modlogs_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        await _ModLogsModal().open_for(interaction)

    @discord.ui.button(
        label="⬛ Clear Warnings",
        style=discord.ButtonStyle.grey,
        row=2,
        custom_id="mod:clearwarn",
    )
    async def clearwarn_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ):
        await _ClearWarningsModal().open_for(interaction)
