from __future__ import annotations

import logging

import discord
from discord.ext import commands

from core.runtime import resources
from core.runtime.interaction_helpers import safe_defer, safe_followup
from services import role_automation
from utils import db
from utils.guild_config_accessors import invalidate_xp_threshold_roles
from utils.ui_constants import ECONOMY_COLOR
from views.base import BaseView
from views.navigation import attach_back_button, back_to
from views.paginated_select import PaginatedSelectView
from views.roles._helpers import require_role_access
from views.roles.time_roles_panel import (
    _never_given,
    _row_is_stale,
    send_reward_role_picker,
)
from views.selectors import attach_role_select

logger = logging.getLogger("bot")


def _or_after_days(row: dict) -> str:
    """The same role's time rule, if it has one."""
    if not role_automation.is_time_tier(row):
        return ""
    days = row["days_required"]
    return f" — or after {days} day{'' if days == 1 else 's'} in the server"


class XpRolesPanel(BaseView):
    """XP level-based role automation panel."""

    def __init__(self, ctx: commands.Context, parent: BaseView | None = None) -> None:
        super().__init__(ctx.author, timeout=300)
        self.ctx = ctx
        self.parent = parent

        if parent is not None:
            attach_back_button(
                self,
                label="↩ Back",
                custom_id="role:xp:back",
                parent_builder=back_to(parent),
                row=1,
            )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await super().interaction_check(
            interaction
        ) and await require_role_access(interaction, automation=True)

    async def build_embed(self) -> discord.Embed:
        all_rows = await db.get_role_thresholds(self.ctx.guild.id)
        xp_rows = [r for r in all_rows if r.get("level_required") is not None]
        embed = discord.Embed(title="⚡ XP Role Automation", color=ECONOMY_COLOR)
        if xp_rows:
            lines = []
            stale_any = False
            for r in sorted(xp_rows, key=lambda x: x["level_required"]):
                stale = _row_is_stale(self.ctx.guild, r)
                stale_any = stale_any or stale
                if stale:
                    lines.append(
                        f"⚠️ Level **{r['level_required']}** → **{r['role_name']}** "
                        "— *role missing*",
                    )
                    continue
                status = "✅" if r.get("xp_auto_assign") else "⏸️"
                blocked = _never_given(self.ctx.guild, r)
                if blocked:
                    status = "⚠️"
                    blocked = f" — *I can't give it: {blocked}*"
                lines.append(
                    f"{status} Level **{r['level_required']}** → **{r['role_name']}**"
                    f"{_or_after_days(r)}{blocked}",
                )
            embed.description = "\n".join(lines)
            embed.set_footer(
                text=(
                    "⚠️ a configured role no longer exists — remove or re-add it"
                    if stale_any
                    else "✅ auto-assign active  ⏸️ configured but paused"
                ),
            )
        else:
            embed.description = (
                "No XP threshold roles configured.\n"
                "Use **➕ Add / Edit** to assign a role at a specific XP level."
            )
            embed.set_footer(text="✅ auto-assign active  ⏸️ configured but paused")
        return embed

    async def _rerender(self) -> None:
        if self.message:
            await self.message.edit(embed=await self.build_embed(), view=self)

    @discord.ui.button(label="➕ Add / Edit", style=discord.ButtonStyle.green, row=0)
    async def add_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        await send_reward_role_picker(
            interaction,
            "Pick the role to give at an XP level:",
            lambda roles: _XpRolePickView(self, roles),
        )

    @discord.ui.button(label="➖ Remove", style=discord.ButtonStyle.red, row=0)
    async def remove_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        all_rows = await db.get_role_thresholds(self.ctx.guild.id)
        xp_rows = [r for r in all_rows if r.get("level_required") is not None]
        if not xp_rows:
            await interaction.response.send_message(
                "No XP threshold roles to remove.",
                ephemeral=True,
            )
            return
        options = [
            discord.SelectOption(
                label=r["role_name"],
                value=r["role_name"],
                description=f"Level {r['level_required']}",
            )
            for r in xp_rows
        ]
        await interaction.response.send_message(
            "Select an XP threshold role to remove:",
            view=PaginatedSelectView(
                interaction.user,
                options,
                self._remove_threshold,
                placeholder="Choose an XP threshold to remove…",
            ),
            ephemeral=True,
        )

    async def _remove_threshold(
        self,
        interaction: discord.Interaction,
        values: list[str],
    ) -> None:
        if not await require_role_access(interaction, automation=True):
            return
        role_name = values[0]
        if not await safe_defer(interaction, ephemeral=True):
            return
        # Audited seam: the field-specific clear (preserves any days_required on
        # the row; drops it only when no time tier remains) + audit emit live in
        # role_automation. The cache invalidate also runs there; this local call
        # keeps the panel's invalidator wiring pinned by test_xp_cog_caching.
        await role_automation.clear_xp_threshold(
            guild_id=interaction.guild.id,
            role_name=role_name,
            actor_id=interaction.user.id,
        )
        invalidate_xp_threshold_roles(interaction.guild.id)
        await safe_followup(
            interaction,
            f"✅ Removed XP threshold for **{role_name}**.",
            ephemeral=True,
        )
        await self._rerender()


class _XpRolePickView(BaseView):
    """Ephemeral one-shot picker: choose a role, then enter the XP level."""

    def __init__(self, parent: XpRolesPanel, roles: list[discord.Role]) -> None:
        super().__init__(parent.ctx.author, timeout=120)
        self.parent = parent
        attach_role_select(self, roles, self._on_select)

    async def _on_select(
        self,
        interaction: discord.Interaction,
        role_id: int,
    ) -> None:
        if not await require_role_access(interaction, automation=True):
            return
        role = resources.resolve_role(interaction.guild, role_id=role_id)
        if role is None:
            await interaction.response.send_message(
                "That role no longer exists.",
                ephemeral=True,
            )
            return
        stored = await role_automation.stored_threshold(interaction.guild.id, role)
        await interaction.response.send_modal(XpLevelModal(self.parent, role, stored))


class XpLevelModal(discord.ui.Modal, title="Set XP Threshold"):  # type: ignore[call-arg]
    level = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="XP Level required",
        placeholder="e.g. 5",
        max_length=4,
    )
    auto_assign = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Enable auto-assign? (yes/no)",
        placeholder="yes",
        required=False,
        max_length=3,
    )

    def __init__(
        self,
        parent: XpRolesPanel,
        role: discord.Role,
        stored: dict | None = None,
    ) -> None:
        super().__init__()
        self.parent = parent
        self.role = role
        # A blank auto-assign field means yes, so a paused reward must say no.
        if stored and stored.get("level_required") is not None:
            self.level.default = str(stored["level_required"])
            self.auto_assign.default = "yes" if stored["xp_auto_assign"] else "no"

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not await require_role_access(interaction, automation=True):
            return
        try:
            lvl = int(self.level.value.strip())
            if lvl < 0:
                raise ValueError
        except ValueError:
            await interaction.response.send_message(
                "❌ Level must be a non-negative integer.",
                ephemeral=True,
            )
            return

        raw_auto = self.auto_assign.value.strip().lower()
        enabled = raw_auto not in ("no", "n", "false", "0")

        try:
            # Selector-sourced: the role exists, so persist its id + name snapshot.
            # Audited seam (P0C): write + audit emit + XP-cache invalidation all
            # live in role_automation.set_xp_threshold.
            await role_automation.set_xp_threshold(
                guild_id=interaction.guild.id,
                role_id=self.role.id,
                role_name=self.role.name,
                level=lvl,
                actor_id=interaction.user.id,
                auto_assign=enabled,
            )
        except Exception as exc:
            logger.error("XP threshold save failed: %s", exc, exc_info=True)
            await interaction.response.send_message(
                f"❌ Failed to save: {exc}",
                ephemeral=True,
            )
            return

        invalidate_xp_threshold_roles(interaction.guild.id)
        if not await safe_defer(interaction):
            return
        await self.parent._rerender()
