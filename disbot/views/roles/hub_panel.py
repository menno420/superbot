"""Role Hub — the persistent ``!roles`` panel and its embed.

Moved out of ``cogs/role_cog.py`` (2026-12-21) when the re-test's Self-Roles
and Temp Roles entries pushed the cog past the 800-LOC decomposition gate.
``cogs.role_cog`` re-exports every name here, so existing imports keep working.
"""

from __future__ import annotations

import discord

from core.runtime.component_registry import stats_block
from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from core.runtime.permission_checks import member_has_perms_or_owner
from core.runtime.persistent_views import PersistentView, register
from utils.ui_constants import ROLE_COLOR
from views.navigation import attach_back_button, back_to
from views.private_panel import private_response


def _build_role_hub_embed() -> discord.Embed:
    # Every way a member can get a role, side by side (2026-12-21 re-test: the
    # self-assign menu was buried three screens deep under Reaction Roles, and
    # temporary roles had no button at all).
    embed = stats_block(
        "🎭 Role Hub",
        [
            (
                "🧾 Role Menus",
                "Create or edit a button or dropdown menu here. Shortcut · `!rolemenu`.",
                False,
            ),
            (
                "💬 Reaction Roles",
                "React to a message with an emoji to get a role.",
                False,
            ),
            ("📝 Create", "Make one role or a group of roles", True),
            ("🗂️ Manage", "Rename, recolour or delete roles", True),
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

    @classmethod
    def for_actor(cls, actor: discord.Member | discord.User) -> RoleHubPanelView:
        """Filter this render only. Restart registration still needs every handler."""
        view = cls()
        manage = member_has_perms_or_owner(actor, manage_roles=True)
        admin = member_has_perms_or_owner(actor, administrator=True)
        for item in list(view.children):
            key = getattr(item, "custom_id", None)
            if not key or not key.startswith("role:") or "help" in key:
                continue
            if key == "role:choose":
                if manage or admin:
                    view.remove_item(item)
                continue
            admin_only = key in {
                "role:time",
                "role:xp",
                "role:diagnostics",
                "role:exemptions",
            }
            if not (admin if admin_only else manage):
                view.remove_item(item)
        return view

    def build_embed(self) -> discord.Embed:
        embed = _build_role_hub_embed()
        total = len(embed.fields)
        labels = {getattr(item, "label", None) for item in self.children}
        for index, field in reversed(list(enumerate(embed.fields))):
            if field.name not in labels:
                embed.remove_field(index)
        if not embed.fields:
            embed.description = (
                "**Looking for a role?** Press **Choose roles** for private links "
                "to menus here and help with reactions that didn’t change your roles.\n\n"
                "Check an existing role with `!roleinfo Role Name`."
            )
            embed.set_footer(text="Creating or changing roles requires Manage Roles.")
        elif len(embed.fields) < total:
            embed.set_footer(
                text="You and SuperBot can manage only roles below your highest roles."
            )
        if len(embed.fields) == total:
            embed.description = (
                "**Give roles on join** · `!settings` → Welcome → Entry role.\n"
                "**Manage roles** · Create or Manage below. `!assignroles` runs time rewards for everyone."
            )
        return embed

    @discord.ui.button(
        label="Choose roles",
        style=discord.ButtonStyle.green,
        row=0,
        custom_id="role:choose",
    )
    async def choose_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        """Show only this member the published menus in the current channel."""
        from views.roles.role_places import role_places_embed

        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        embed = await role_places_embed(interaction, here_only=True)
        await safe_followup(
            interaction,
            embed=embed,
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @discord.ui.button(
        label="📝 Create",
        style=discord.ButtonStyle.green,
        row=1,
        custom_id="role:create",
    )
    async def create_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not member_has_perms_or_owner(interaction.user, manage_roles=True):
            await interaction.response.send_message(
                "❌ You need **Manage Roles**. Reopen `!roles` for your current options.",
                ephemeral=True,
            )
            return
        from views.roles.creation_panel import RoleCreatePanel

        panel = RoleCreatePanel(_CtxAdapter(interaction))
        attach_back_button(
            panel,
            label="Back to Roles",
            custom_id="role:create:back",
            parent_builder=back_to(self),
            row=3,
        )
        await private_response(interaction, panel.build_embed(), panel)

    @discord.ui.button(
        label="🗂️ Manage",
        style=discord.ButtonStyle.blurple,
        row=1,
        custom_id="role:manage",
    )
    async def manage_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not member_has_perms_or_owner(interaction.user, manage_roles=True):
            await interaction.response.send_message(
                "❌ You need **Manage Roles**. Reopen `!roles` for your current options.",
                ephemeral=True,
            )
            return
        from views.roles.management_panel import ManagementPanel

        panel = ManagementPanel(_CtxAdapter(interaction), parent=self)
        await private_response(interaction, await panel.build_embed(), panel)

    @discord.ui.button(
        label="⏱️ Time Roles",
        style=discord.ButtonStyle.blurple,
        row=2,
        custom_id="role:time",
    )
    async def time_roles_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not member_has_perms_or_owner(interaction.user, administrator=True):
            await interaction.response.send_message(
                "❌ You need **Administrator**. Reopen `!roles` for your current options.",
                ephemeral=True,
            )
            return
        from views.roles.time_roles_panel import TimeRolesPanel

        panel = TimeRolesPanel(_CtxAdapter(interaction), parent=self)
        await private_response(interaction, await panel.build_embed(), panel)

    @discord.ui.button(
        label="⚡ XP Roles",
        style=discord.ButtonStyle.blurple,
        row=2,
        custom_id="role:xp",
    )
    async def xp_roles_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not member_has_perms_or_owner(interaction.user, administrator=True):
            await interaction.response.send_message(
                "❌ You need **Administrator**. Reopen `!roles` for your current options.",
                ephemeral=True,
            )
            return
        from views.roles.xp_roles_panel import XpRolesPanel

        panel = XpRolesPanel(_CtxAdapter(interaction), parent=self)
        await private_response(interaction, await panel.build_embed(), panel)

    @discord.ui.button(
        label="💬 Reaction Roles",
        style=discord.ButtonStyle.blurple,
        row=0,
        custom_id="role:reaction",
    )
    async def reaction_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not member_has_perms_or_owner(interaction.user, manage_roles=True):
            await interaction.response.send_message(
                "You need **Manage Roles**. Reopen `!roles` for your current options.",
                ephemeral=True,
            )
            return
        from views.roles.reaction_panel import ReactionRolesPanel

        if not await safe_defer(interaction):
            return
        panel = ReactionRolesPanel(_CtxAdapter(interaction), parent=self, summary=True)
        await safe_edit(
            interaction,
            embed=await panel.build_embed(),
            view=panel,
            attachments=[],
            replace_panel=True,
        )

    @discord.ui.button(
        label="🔧 Diagnostics",
        style=discord.ButtonStyle.grey,
        row=3,
        custom_id="role:diagnostics",
    )
    async def diagnostics_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not member_has_perms_or_owner(interaction.user, administrator=True):
            await interaction.response.send_message(
                "❌ You need **Administrator**. Reopen `!roles` for your current options.",
                ephemeral=True,
            )
            return
        from views.roles.diagnostics_panel import DiagnosticsPanel

        panel = DiagnosticsPanel(_CtxAdapter(interaction), parent=self)
        await private_response(interaction, await panel.build_embed(), panel)

    @discord.ui.button(
        label="🧾 Role Menus",
        style=discord.ButtonStyle.green,
        row=0,
        custom_id="role:selfroles",
    )
    async def self_roles_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not member_has_perms_or_owner(interaction.user, manage_roles=True):
            await interaction.response.send_message(
                "❌ You need **Manage Roles**. Reopen `!roles` for your current options.",
                ephemeral=True,
            )
            return
        from views.roles.role_menu_builder import RoleMenuListView

        view = RoleMenuListView(
            interaction.user,
            interaction.guild,
            interaction.channel,
            parent=self,
        )
        await view.show_list(interaction)

    @discord.ui.button(
        label="⏳ Temp Roles",
        style=discord.ButtonStyle.blurple,
        row=1,
        custom_id="role:temp",
    )
    async def temp_roles_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not member_has_perms_or_owner(interaction.user, manage_roles=True):
            await interaction.response.send_message(
                "❌ You need **Manage Roles**. Reopen `!roles` for your current options.",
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
        attach_back_button(
            view,
            label="Back to Roles",
            custom_id="role:temp:back",
            parent_builder=back_to(self),
        )
        await private_response(interaction, view.build_embed(), view)

    @discord.ui.button(
        label="🚫 Exemptions",
        style=discord.ButtonStyle.grey,
        row=3,
        custom_id="role:exemptions",
    )
    async def exemptions_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not member_has_perms_or_owner(interaction.user, administrator=True):
            await interaction.response.send_message(
                "❌ You need **Administrator**. Reopen `!roles` for your current options.",
                ephemeral=True,
            )
            return
        from views.roles.exemptions_panel import RoleExemptionsPanel

        panel = RoleExemptionsPanel(_CtxAdapter(interaction), parent=self)
        await private_response(interaction, await panel.build_embed(), panel)
