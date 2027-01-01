from __future__ import annotations

import logging

import discord
from discord.ext import commands

from core.runtime import resources
from core.runtime.interaction_helpers import safe_defer, safe_followup
from services import role_automation
from utils import db
from utils.db.roles import ThresholdConflictError
from utils.guild_config_accessors import invalidate_xp_threshold_roles
from utils.ui_constants import ECONOMY_COLOR
from views.base import BaseView
from views.navigation import attach_back_button, back_to
from views.paginated_select import PaginatedSelectView
from views.roles._helpers import (
    RoleAutomationPanel,
    finish_role_picker,
    parse_xp_auto_assign,
    require_role_access,
    retry_threshold,
    threshold_access,
)
from views.roles.threshold_repair import RepairButton
from views.roles.time_roles_panel import (
    _never_given,
    _row_is_stale,
    _rule_summary,
    _threshold_label,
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


class XpRolesPanel(RoleAutomationPanel):
    """XP level-based role automation panel."""

    def __init__(self, ctx: commands.Context, parent: BaseView | None = None) -> None:
        super().__init__(ctx.author, timeout=300)
        self.ctx = ctx
        self.parent = parent
        self.add_item(RepairButton())

        if parent is not None:
            attach_back_button(
                self,
                label="↩ Back",
                custom_id="role:xp:back",
                parent_builder=back_to(parent),
                row=1,
            )

    async def build_embed(self) -> discord.Embed:
        all_rows = await db.get_role_thresholds(self.ctx.guild.id)
        xp_rows = [r for r in all_rows if r.get("level_required") is not None]
        embed = discord.Embed(title="⚡ XP Role Automation", color=ECONOMY_COLOR)
        if xp_rows:
            lines = []
            stale_any = False
            for r in sorted(xp_rows, key=lambda x: x["level_required"]):
                name = _threshold_label(self.ctx.guild, r)
                if r.get("role_id") is None:
                    stale_any = True
                    setting = "on" if r.get("xp_auto_assign") else "off"
                    days = (
                        f" · time rule {r['days_required']} days"
                        if r.get("days_required")
                        else ""
                    )
                    lines.append(
                        f"⏸️ Level **{r['level_required']}** → **{name}** "
                        f"— *paused, no role ID* · saved auto-assign {setting}{days}"
                    )
                    continue
                stale = _row_is_stale(self.ctx.guild, r, xp=True)
                stale_any = stale_any or stale
                if stale:
                    lines.append(
                        f"⚠️ Level **{r['level_required']}** → **{name}** "
                        "— *role missing or ambiguous*",
                    )
                    continue
                status = "✅" if r.get("xp_auto_assign") else "⏸️"
                blocked = _never_given(self.ctx.guild, r)
                if blocked:
                    status = "⚠️"
                    blocked = f" — *I can't give it: {blocked}*"
                lines.append(
                    f"{status} Level **{r['level_required']}** → **{name}**"
                    f"{_or_after_days(r)}{blocked}",
                )
            embed.description = _rule_summary(lines)
            embed.set_footer(
                text=(
                    "Check Time Roles too. Name only rules stay paused. "
                    "Adding a role does not link an existing rule. Use Repair rules."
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
            embed = await self.build_embed()
            if not self.is_finished() and not self.lost_message(self.message):
                await self.message.edit(embed=embed, view=self)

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
        labels = {r["role_name"]: _threshold_label(self.ctx.guild, r) for r in xp_rows}
        options = [
            discord.SelectOption(
                label=labels[r["role_name"]],
                value=r["role_name"],
                description=(
                    f"Level {r['level_required']} · saved auto-assign {'on' if r.get('xp_auto_assign') else 'off'}"
                    + (f" · ID {r['role_id']}" if r.get("role_id") else " · Name only")
                ),
            )
            for r in xp_rows
        ]

        identities = {r["role_name"]: r.get("role_id") for r in xp_rows}

        async def remove(press: discord.Interaction, values: list[str]) -> None:
            if not values or values[0] not in identities:
                await press.response.send_message("Reopen the list.", ephemeral=True)
                return
            await self._remove_threshold(
                press,
                values,
                picker,
                role_id=identities[values[0]],
                label=labels[values[0]],
            )

        picker = PaginatedSelectView(
            interaction.user,
            options,
            remove,
            placeholder="Choose an XP threshold to remove…",
        )
        await interaction.response.send_message(
            "Select an XP threshold role to remove:",
            view=picker,
            ephemeral=True,
        )

    async def _remove_threshold(
        self,
        interaction: discord.Interaction,
        values: list[str],
        picker: PaginatedSelectView | None = None,
        *,
        role_id: int | None = None,
        label: str | None = None,
    ) -> None:
        if not await require_role_access(interaction, automation=True):
            return
        role_name = values[0]
        if not await safe_defer(interaction, ephemeral=True):
            return
        if not await threshold_access(interaction, self, picker):
            return
        # The field-specific clear keeps the other threshold on a shared row.
        try:
            await role_automation.clear_xp_threshold(
                guild_id=interaction.guild.id,
                role_name=role_name,
                role_id=role_id,
                actor_id=interaction.user.id,
            )
        except ThresholdConflictError as exc:
            await safe_followup(interaction, str(exc), ephemeral=True)
            return
        except Exception:
            logger.exception("Could not clear XP threshold")
            await safe_followup(
                interaction, "Check the list to confirm removal.", ephemeral=True
            )
            return
        invalidate_xp_threshold_roles(interaction.guild.id)
        name = discord.utils.escape_markdown(label or role_name)
        await finish_role_picker(
            interaction, picker, f"✅ Removed the XP rule for **{name}**."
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
        await interaction.response.send_modal(
            XpLevelModal(self.parent, role, stored, picker=self)
        )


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
        max_length=5,
    )

    def __init__(
        self,
        parent: XpRolesPanel,
        role: discord.Role,
        stored: dict | None = None,
        *,
        picker: BaseView | None = None,
    ) -> None:
        super().__init__()
        self.picker = picker
        self.parent = parent
        self.role = role
        # A blank auto-assign field means yes, so a paused reward must say no.
        if stored and stored.get("level_required") is not None:
            self.level.default = str(stored["level_required"])
            self.auto_assign.default = "yes" if stored["xp_auto_assign"] else "no"

    def _retry(self) -> XpLevelModal:
        form = XpLevelModal(self.parent, self.role, picker=self.picker)
        form.level.default = self.level.value
        form.auto_assign.default = self.auto_assign.value
        return form

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not await require_role_access(interaction, automation=True):
            return
        try:
            lvl = int(self.level.value.strip())
            if lvl < 0:
                raise ValueError
        except ValueError:
            await retry_threshold(
                interaction,
                self.picker,
                self.role,
                "❌ Level must be a non-negative integer.",
                self._retry,
            )
            return

        enabled = parse_xp_auto_assign(self.auto_assign.value)
        if enabled is None:
            await retry_threshold(
                interaction,
                self.picker,
                self.role,
                "Use yes or no (ja or nee) for auto-assign. Nothing changed.",
                self._retry,
            )
            return

        if not await safe_defer(interaction, ephemeral=True):
            return
        if not await threshold_access(interaction, self.parent, self.picker):
            return
        role = resources.resolve_role(interaction.guild, role_id=self.role.id)
        if role is None:
            await safe_followup(
                interaction, "That role no longer exists.", ephemeral=True
            )
            return
        try:
            await role_automation.set_xp_threshold(
                guild_id=interaction.guild.id,
                role_id=role.id,
                role_name=role.name,
                level=lvl,
                actor_id=interaction.user.id,
                auto_assign=enabled,
            )
        except ThresholdConflictError as exc:
            await safe_followup(interaction, str(exc), ephemeral=True)
            return
        except Exception:
            logger.exception("Could not save XP threshold")
            await safe_followup(
                interaction, "Check the list to confirm the save.", ephemeral=True
            )
            return
        invalidate_xp_threshold_roles(interaction.guild.id)
        name = discord.utils.escape_markdown(role.name)
        status = "on" if enabled else "paused"
        receipt = f"✅ Saved **{name}** at XP level {lvl}. Auto-assign is {status}."
        await finish_role_picker(interaction, self.picker, receipt)
        await self.parent._rerender()
