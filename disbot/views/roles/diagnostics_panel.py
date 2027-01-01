from __future__ import annotations

import discord
from discord.ext import commands

from core.runtime import guild_resources, resources
from core.runtime.interaction_helpers import safe_defer
from services import reaction_role_service, role_automation
from utils import db
from utils.db import role_menus
from utils.role_menu_draft import staff_permissions
from utils.ui_constants import WARNING_COLOR
from views.base import BaseView
from views.navigation import attach_back_button, back_to
from views.roles._helpers import RoleAutomationPanel
from views.roles.threshold_repair import RepairButton
from views.roles.timer_review import TimerReviewButton


def _format_pickups(guild: discord.Guild, stats: list[dict]) -> str:
    """Keep the ranking useful after a role is deleted or becomes unavailable."""
    lines: list[str] = []
    missing = 0
    for row in stats:
        role = resources.resolve_role(guild, role_id=int(row["role_id"]))
        if role is None:
            missing += 1
        elif len(lines) < 5:
            name = discord.utils.escape_markdown(
                discord.utils.escape_mentions(role.name)
            )
            lines.append(
                f"**{name}** — {row['picked']} picked · {row['removed']} removed"
            )
    if not lines:
        lines.append("No pickups recorded for current roles.")
    if missing:
        lines.append(f"Unavailable roles excluded from this list: {missing}.")
    return "\n".join(lines)[:1024]


def _format_preflight(pf: role_automation.PreflightResult) -> str:
    """One-line role-automation health summary from a preflight result.

    Shows the same blockers ``role_automation.apply`` now enforces before
    mutating, so an operator can *see* why automation is failing (missing
    permission / role above the bot / configured role gone) instead of finding
    out only from a degraded health snapshot.
    """
    if not pf.bot_has_manage_roles:
        return "🔴 I'm missing the **Manage Roles** permission."
    problems: list[str] = []
    if pf.hierarchy_blockers:
        problems.append("above my top role: " + ", ".join(pf.hierarchy_blockers))
    if pf.missing_roles:
        problems.append("missing: " + ", ".join(pf.missing_roles))
    if not problems:
        return "🟢 I can manage all configured progression roles."
    return "⚠️ " + "; ".join(problems)


async def _published_warning(
    guild: discord.Guild, actor_id: int, bindings: list[dict]
) -> str:
    """Current exposure, including approved staff roles and changes while offline."""
    try:
        ids = await reaction_role_service.published_role_ids(guild.id, bindings)
    except Exception:  # noqa: BLE001 - keep the other diagnostics available
        ids = None
    member = guild_resources.resolve_member(guild, actor_id)
    if not reaction_role_service.can_receive_staff_warning(member):
        return ""
    if ids is None:
        return "Couldn't check posted roles. Please try again."
    lines = []
    for rid in sorted(ids):
        role = resources.resolve_role(guild, role_id=rid)
        if powers := staff_permissions(role):
            lines.append(f"<@&{rid}> (ID {rid}) {powers[0]}")
    if not lines:
        return ""
    visible = lines[:8]
    if len(lines) > 8:
        visible.append(f"…and {len(lines) - 8} more.")
    visible.append(
        "These choices remain active. Review role menus, reactions and holders."
    )
    return "\n".join(visible)


class DiagnosticsPanel(RoleAutomationPanel):
    """Role system diagnostics — counts, exemptions, member cache status."""

    def __init__(self, ctx: commands.Context, parent: BaseView | None = None) -> None:
        super().__init__(ctx.author, timeout=300)
        self.ctx = ctx
        self.parent = parent
        self.add_item(RepairButton())
        self.add_item(TimerReviewButton())

        if parent is not None:
            attach_back_button(
                self,
                label="↩ Back",
                custom_id="role:diagnostics:back",
                parent_builder=back_to(parent),
                row=1,
            )

    async def build_embed(self) -> discord.Embed:
        guild = self.ctx.guild
        thresholds = await db.get_role_thresholds(guild.id)
        xp_rows = [r for r in thresholds if r.get("level_required") is not None]
        reaction_rows = await db.get_all_reaction_roles(guild.id)
        exemptions = await db.get_role_exemptions(guild.id)

        embed = discord.Embed(title="🔧 Role System Diagnostics", color=WARNING_COLOR)
        pending = sum(row.get("role_id") is None for row in thresholds)
        if pending:
            embed.description = f"{pending} name-only rule(s) paused. Choose **Repair rules** to review them."
        # Count the same rows the automation below uses, so "Time roles 1" can
        # never sit beside "(no time-based roles configured)" (re-test #7). One
        # role can be both an XP and a time reward, so these may overlap.
        time_count = len(role_automation.time_thresholds_from_rows(thresholds))
        embed.add_field(name="Time roles", value=str(time_count), inline=True)
        embed.add_field(name="XP roles", value=str(len(xp_rows)), inline=True)
        embed.add_field(
            name="Reaction Roles",
            value=str(len(reaction_rows)),
            inline=True,
        )
        if exemptions:
            exempt_lines = []
            for row in exemptions:
                role = resources.resolve_role(guild, role_id=row["role_id"])
                rname = role.name if role else f"id:{row['role_id']}"
                tags = [
                    tag
                    for tag, on in (
                        ("xp", row["exempt_xp"]),
                        ("time", row["exempt_time"]),
                    )
                    if on
                ]
                exempt_lines.append(f"{rname} ({', '.join(tags)})")
            exempt_value = "\n".join(exempt_lines)[:1024]
        else:
            exempt_value = "*(none)*"
        embed.add_field(name="Role Exemptions", value=exempt_value, inline=False)
        embed.add_field(
            name="Members Cached",
            value=str(len([m for m in guild.members if not m.bot])),
            inline=True,
        )
        embed.add_field(
            name="Total Roles",
            value=str(len(guild.roles) - 1),
            inline=True,
        )

        # Live role-automation health: can the bot actually apply the configured
        # time-based progression roles?  This is the operator's window into the
        # "role_automation.apply failed for member" degradation.
        time_objs = role_automation.time_thresholds_from_rows(thresholds)
        if time_objs:
            linked = role_automation.linked_time_tiers(time_objs)
            skipped = len(time_objs) - len(linked)
            ra_value = _format_preflight(role_automation.check_preflight(guild, linked))
            if skipped:
                warning = (
                    f"⚠️ {skipped} time rule(s) have no role ID. "
                    "Review Time Roles and XP Roles before replacing any rule. "
                    "Previous tiers stay in place until then."
                )
                ra_value = f"{warning}\n{ra_value}"[:1024] if linked else warning
        else:
            ra_value = "*(no time-based roles configured)*"
        embed.add_field(name="Role Automation", value=ra_value, inline=False)

        # Self-role pickup analytics (PR 5, plan §10) — are these self-roles
        # actually used? Aggregate counts only (no per-member history).
        stats = await role_menus.get_pickup_stats(guild.id)
        embed.add_field(
            name="📊 Role Pickups", value=_format_pickups(guild, stats), inline=False
        )
        actor = getattr(self.ctx, "author", None)
        if reaction_role_service.can_receive_staff_warning(actor):
            warning = await _published_warning(guild, actor.id, reaction_rows)
            if warning:
                embed.add_field(
                    name="⚠️ Review self-assignable roles",
                    value=warning,
                    inline=False,
                )
        return embed

    async def _rerender(self) -> None:
        if self.message:
            await self.message.edit(embed=await self.build_embed(), view=self)

    @discord.ui.button(
        label="🔄 Refresh Members",
        style=discord.ButtonStyle.blurple,
        row=0,
    )
    async def refresh_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction, ephemeral=True):
            return
        await interaction.guild.chunk()
        # Re-render the panel in place so the refreshed "Members Cached" count is
        # visible, then confirm out-of-band (the edit-in-place house pattern).
        await self._rerender()
        await interaction.followup.send("✅ Member list refreshed.", ephemeral=True)

    @discord.ui.button(label="▶️ Run Assignment", style=discord.ButtonStyle.grey, row=0)
    async def run_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not await safe_defer(interaction, ephemeral=True):
            return
        cog = interaction.client.get_cog("RoleCog")  # type: ignore[attr-defined]
        count = await cog._assign_roles(interaction.guild) if cog else 0
        await interaction.followup.send(
            f"✅ Assignment complete — {count} role(s) assigned.",
            ephemeral=True,
        )
