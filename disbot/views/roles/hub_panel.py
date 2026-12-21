"""Role Hub — the persistent ``!roles`` panel and its embed.

Moved out of ``cogs/role_cog.py`` (2026-12-21) when the re-test's Self-Roles
and Temp Roles entries pushed the cog past the 800-LOC decomposition gate.
``cogs.role_cog`` re-exports every name here, so existing imports keep working.
"""

from __future__ import annotations

import discord

from core.runtime.component_registry import stats_block
from core.runtime.permission_checks import member_has_perms_or_owner
from core.runtime.persistent_views import PersistentView, register
from utils.ui_constants import ROLE_COLOR


def _build_role_hub_embed() -> discord.Embed:
    # Every way a member can get a role, side by side (2026-12-21 re-test: the
    # self-assign menu was buried three screens deep under Reaction Roles, and
    # temporary roles had no button at all).
    embed = stats_block(
        "🎭 Role Hub",
        [
            ("📝 Create", "Make a role, or several at once", True),
            ("🗂️ Manage", "Rename, recolour or delete roles", True),
            ("🧾 Self-Roles", "A dropdown or buttons members use to pick roles", True),
            ("💬 Reaction Roles", "Members react to a message to get a role", True),
            ("⏳ Temp Roles", "Give someone a role for a limited time", True),
            ("⚡ XP Roles", "Reward a role at a chat level", True),
            ("⏱️ Time Roles", "Reward a role after days in the server", True),
            ("🔧 Diagnostics", "Why a role isn't being given", True),
            ("🚫 Exemptions", "Roles that XP/time rewards skip", True),
        ],
        ROLE_COLOR,
    )
    embed.set_footer(
        text="Role for new members: !settings → Welcome → entry role "
        "(or /setup). Moving SuperBot's role higher lets it manage more roles.",
    )
    return embed


class _CtxAdapter:
    """Duck-type adapter exposing the ctx fields that role sub-panels need.

    Role sub-panels were written against commands.Context and access
    ctx.guild, ctx.author, and ctx.bot.  This adapter lets them work
    from an interaction without requiring a full sub-panel rewrite.
    """

    def __init__(self, interaction: discord.Interaction) -> None:
        self.guild = interaction.guild
        self.author = interaction.user
        self.bot = interaction.client


@register
class RoleHubPanelView(PersistentView):
    """Persistent role management hub — one panel per user per channel."""

    SUBSYSTEM = "role"
    # RC-3 / ADR-004: owner-scoped mutating panel (role management) — fail closed
    # when the anchor (ownership) cannot be verified, rather than allow any user.
    FAIL_CLOSED_ON_MISSING_ANCHOR = True

    def build_embed(self) -> discord.Embed:
        return _build_role_hub_embed()

    @discord.ui.button(
        label="📝 Create",
        style=discord.ButtonStyle.green,
        row=0,
        custom_id="role:create",
    )
    async def create_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not member_has_perms_or_owner(interaction.user, manage_roles=True):
            await interaction.response.send_message(
                "❌ You need **Manage Roles** permission.",
                ephemeral=True,
            )
            return
        from views.roles.creation_panel import RoleCreatePanel

        panel = RoleCreatePanel(_CtxAdapter(interaction))
        await interaction.response.send_message(
            embed=panel.build_embed(),
            view=panel,
            ephemeral=True,
        )

    @discord.ui.button(
        label="🗂️ Manage",
        style=discord.ButtonStyle.blurple,
        row=0,
        custom_id="role:manage",
    )
    async def manage_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not member_has_perms_or_owner(interaction.user, manage_roles=True):
            await interaction.response.send_message(
                "❌ You need **Manage Roles** permission.",
                ephemeral=True,
            )
            return
        from views.roles.management_panel import ManagementPanel

        self.message = interaction.message
        panel = ManagementPanel(_CtxAdapter(interaction), parent=self)
        panel.message = interaction.message
        await interaction.response.edit_message(
            embed=await panel.build_embed(),
            view=panel,
        )

    @discord.ui.button(
        label="⏱️ Time Roles",
        style=discord.ButtonStyle.blurple,
        row=0,
        custom_id="role:time",
    )
    async def time_roles_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not member_has_perms_or_owner(interaction.user, administrator=True):
            await interaction.response.send_message(
                "❌ You need **Administrator** permission.",
                ephemeral=True,
            )
            return
        from views.roles.time_roles_panel import TimeRolesPanel

        self.message = interaction.message
        panel = TimeRolesPanel(_CtxAdapter(interaction), parent=self)
        panel.message = interaction.message
        await interaction.response.edit_message(
            embed=await panel.build_embed(),
            view=panel,
        )

    @discord.ui.button(
        label="⚡ XP Roles",
        style=discord.ButtonStyle.blurple,
        row=1,
        custom_id="role:xp",
    )
    async def xp_roles_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not member_has_perms_or_owner(interaction.user, administrator=True):
            await interaction.response.send_message(
                "❌ You need **Administrator** permission.",
                ephemeral=True,
            )
            return
        from views.roles.xp_roles_panel import XpRolesPanel

        self.message = interaction.message
        panel = XpRolesPanel(_CtxAdapter(interaction), parent=self)
        panel.message = interaction.message
        await interaction.response.edit_message(
            embed=await panel.build_embed(),
            view=panel,
        )

    @discord.ui.button(
        label="💬 Reaction Roles",
        style=discord.ButtonStyle.blurple,
        row=1,
        custom_id="role:reaction",
    )
    async def reaction_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        from views.roles.reaction_panel import ReactionRolesPanel

        self.message = interaction.message
        panel = ReactionRolesPanel(_CtxAdapter(interaction), parent=self)
        panel.message = interaction.message
        await interaction.response.edit_message(
            embed=await panel.build_embed(),
            view=panel,
        )

    @discord.ui.button(
        label="🔧 Diagnostics",
        style=discord.ButtonStyle.grey,
        row=1,
        custom_id="role:diagnostics",
    )
    async def diagnostics_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not member_has_perms_or_owner(interaction.user, administrator=True):
            await interaction.response.send_message(
                "❌ You need **Administrator** permission.",
                ephemeral=True,
            )
            return
        from views.roles.diagnostics_panel import DiagnosticsPanel

        self.message = interaction.message
        panel = DiagnosticsPanel(_CtxAdapter(interaction), parent=self)
        panel.message = interaction.message
        await interaction.response.edit_message(
            embed=await panel.build_embed(),
            view=panel,
        )

    @discord.ui.button(
        label="🧾 Self-Roles",
        style=discord.ButtonStyle.green,
        row=2,
        custom_id="role:selfroles",
    )
    async def self_roles_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not member_has_perms_or_owner(interaction.user, manage_roles=True):
            await interaction.response.send_message(
                "❌ You need **Manage Roles** permission.",
                ephemeral=True,
            )
            return
        from views.roles.role_menu_builder import RoleMenuListView

        self.message = interaction.message
        view = RoleMenuListView(
            interaction.user,
            interaction.guild,
            interaction.channel,
            parent=self,
        )
        await interaction.response.edit_message(
            embed=await view.build_embed(),
            view=view,
        )
        view.message = interaction.message
        view._panel_interaction = interaction

    @discord.ui.button(
        label="⏳ Temp Roles",
        style=discord.ButtonStyle.blurple,
        row=2,
        custom_id="role:temp",
    )
    async def temp_roles_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not member_has_perms_or_owner(interaction.user, manage_roles=True):
            await interaction.response.send_message(
                "❌ You need **Manage Roles** permission.",
                ephemeral=True,
            )
            return
        from views.roles.temp_role_grant import TempRoleGrantView

        view = TempRoleGrantView(interaction.user, interaction.guild)
        if not view.has_roles:
            await interaction.response.send_message(
                "There are no roles I can give yet. Create one with **📝 Create**, "
                "or move SuperBot's role higher in Server Settings → Roles.",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=view.build_embed(),
            view=view,
            ephemeral=True,
        )

    @discord.ui.button(
        label="🚫 Exemptions",
        style=discord.ButtonStyle.grey,
        row=2,
        custom_id="role:exemptions",
    )
    async def exemptions_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not member_has_perms_or_owner(interaction.user, administrator=True):
            await interaction.response.send_message(
                "❌ You need **Administrator** permission.",
                ephemeral=True,
            )
            return
        from views.roles.exemptions_panel import RoleExemptionsPanel

        self.message = interaction.message
        panel = RoleExemptionsPanel(_CtxAdapter(interaction), parent=self)
        panel.message = interaction.message
        await interaction.response.edit_message(
            embed=await panel.build_embed(),
            view=panel,
        )
