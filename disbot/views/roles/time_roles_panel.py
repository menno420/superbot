from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime

import discord
from discord.ext import commands

from core.runtime import resources
from core.runtime.interaction_helpers import safe_defer, safe_followup
from services import role_automation
from utils import db
from utils.db.roles import ThresholdConflictError
from utils.guild_config_accessors import invalidate_xp_threshold_roles
from utils.role_feasibility import (
    evaluate_role,
    manageable_roles,
    summarize_exclusions,
)
from utils.ui_constants import ROLE_COLOR
from views.base import BaseView
from views.navigation import attach_back_button, back_to
from views.paginated_select import PaginatedSelectView
from views.roles._helpers import (
    RoleAutomationPanel,
    finish_role_picker,
    require_role_access,
    retry_threshold,
    threshold_access,
)
from views.roles.threshold_repair import RepairButton
from views.selectors import attach_role_select

logger = logging.getLogger("bot")


def _rule_summary(lines: list[str]) -> str:
    """Keep complete rule descriptions within Discord's embed limit."""
    shown: list[str] = []
    used = 0
    for line in lines:
        used += len(line.encode("utf-16-le")) // 2 + 1
        if used > 3950:
            shown.append(
                f"… {len(lines) - len(shown)} more rule(s). "
                "Open Remove to see all names and IDs. Selecting a rule deletes it."
            )
            break
        shown.append(line)
    return "\n".join(shown)


async def _confirmed_role_ids(guild: discord.Guild) -> set[int] | None:
    """A missing cache entry alone cannot authorize bulk cleanup."""
    if guild.unavailable:
        return None
    try:
        roles = await guild.fetch_roles()
        ids = {role.id for role in roles}
        if (
            guild.unavailable
            or guild.id not in ids
            or len(ids) != len(roles)
            or any(role.guild is not guild for role in roles)
            or any(type(rid) is not int or rid <= 0 for rid in ids)
        ):
            return None
    except Exception:
        logger.warning(
            "Cannot verify missing time roles in guild %d", guild.id, exc_info=True
        )
        return None
    return ids


def _row_is_stale(guild: discord.Guild, row: dict, *, xp: bool = False) -> bool:
    """True if a threshold row's role can no longer be resolved.

    Id-first (PR6 migration 056): a row that stored a ``role_id`` is stale only
    when that id no longer resolves (a rename is fine — the id still resolves).
    Legacy rows (no id) fall back to a name lookup.
    """
    rid = row.get("role_id")
    if rid is not None:
        return resources.resolve_role(guild, role_id=rid) is None
    if xp:
        # XP requires one exact name. Time cleanup must preserve ambiguous rows.
        return sum(role.name == row["role_name"] for role in guild.roles) != 1
    return not role_automation.legacy_role_matches(guild, row["role_name"])


def _threshold_label(guild: discord.Guild, row: dict) -> str:
    """The storage key may predate a rename. Never look up a namesake."""
    if row.get("role_id") is not None:
        role = resources.resolve_role(guild, role_id=row["role_id"])
        if role is not None:
            return role.name
    return row.get("display_name") or row["role_name"]


def _never_given(guild: discord.Guild, row: dict) -> str:
    """Why the bot cannot give this row's role, or ``""`` when it can."""
    role = resources.resolve_role(
        guild, role_id=row.get("role_id"), name=row["role_name"]
    )
    if role is None or guild.me is None:
        return ""
    return evaluate_role(role, bot_member=guild.me).reason


async def send_reward_role_picker(
    interaction: discord.Interaction,
    text: str,
    build: Callable[[list[discord.Role]], discord.ui.View],
) -> None:
    """Offer only the roles the bot can give, and say what was left out."""
    guild = interaction.guild
    roles, excluded = manageable_roles(
        [role for role in guild.roles if not role.is_default()],
        bot_member=guild.me,
    )
    left_out = summarize_exclusions(excluded)
    if not roles:
        await interaction.response.send_message(
            "There is no role I can give. I need **Manage Roles**, and my own role "
            "must be above the reward role in Server Settings."
            + (f"\n-# {left_out}" if left_out else ""),
            ephemeral=True,
        )
        return
    await interaction.response.send_message(
        text + (f"\n-# I can't give every role. {left_out}" if left_out else ""),
        view=build(roles),
        ephemeral=True,
    )


def _days(count: int) -> str:
    return "1 day" if count == 1 else f"{count} days"


def _time_rule(row: dict) -> str:
    """When this role is given: its day count, and its level if it has one."""
    days = _days(row["days_required"])
    if row.get("level_required") is None:
        return days
    if row.get("xp_auto_assign"):
        return f"{days} **or** level {row['level_required']}, whichever comes first"
    return f"{days} (its level {row['level_required']} reward is paused)"


class TimeRolesPanel(RoleAutomationPanel):
    """Days-in-server threshold management panel."""

    def __init__(self, ctx: commands.Context, parent: BaseView | None = None) -> None:
        super().__init__(ctx.author, timeout=300)
        self.ctx = ctx
        self.parent = parent
        self.add_item(RepairButton())

        if parent is not None:
            attach_back_button(
                self,
                label="↩ Back",
                custom_id="role:time:back",
                parent_builder=back_to(parent),
                row=1,
            )

    async def _time_rows(self) -> list[dict]:
        """The rows given for days in the server (XP-only rewards left out)."""
        rows = await db.get_role_thresholds(self.ctx.guild.id)
        return [row for row in rows if role_automation.is_time_tier(row)]

    async def build_embed(self) -> discord.Embed:
        thresholds = await self._time_rows()
        embed = discord.Embed(title="⏱️ Time-Based Roles", color=ROLE_COLOR)
        if thresholds:
            lines = []
            stale_any = False
            unlinked = False
            for r in thresholds:
                if r.get("role_id") is None:
                    unlinked = True
                    name = _threshold_label(self.ctx.guild, r)
                    lines.append(
                        f"⏸️ **{name}** — {_time_rule(r)} — *paused, no role ID*"
                    )
                    continue
                stale = _row_is_stale(self.ctx.guild, r)
                stale_any = stale_any or stale
                blocked = "" if stale else _never_given(self.ctx.guild, r)
                marker = "⚠️ " if stale or blocked else ""
                suffix = "  — *role missing*" if stale else ""
                if blocked:
                    suffix = f"  — *I can't give it: {blocked}*"
                name = _threshold_label(self.ctx.guild, r)
                lines.append(
                    f"{marker}**{name}** — {_time_rule(r)}{suffix}",
                )
            embed.description = _rule_summary(lines)
            if unlinked:
                embed.set_footer(
                    text="Name only rules stay paused. Check both Time Roles and XP Roles. "
                    "Adding a role does not link an existing rule. Use Repair rules. Keep both settings for review."
                )
            elif stale_any:
                embed.set_footer(
                    text="⚠️ A configured role no longer exists. "
                    "Check its ID under Remove.",
                )
            else:
                embed.set_footer(text="Roles auto-assigned based on days in server.")
        else:
            embed.description = (
                "No role is given for days in the server yet.\n"
                "Roles given for reaching a level are under **XP Roles**."
            )
            embed.set_footer(text="Roles auto-assigned based on days in server.")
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
            "Pick the role to give after some days:",
            lambda roles: _TimeRolePickView(self, roles),
        )

    @discord.ui.button(label="➖ Remove", style=discord.ButtonStyle.red, row=0)
    async def remove_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        thresholds = await self._time_rows()
        if not thresholds:
            await interaction.response.send_message(
                "No thresholds to remove.",
                ephemeral=True,
            )
            return
        labels = {
            r["role_name"]: _threshold_label(self.ctx.guild, r) for r in thresholds
        }
        options = [
            discord.SelectOption(
                label=labels[r["role_name"]],
                value=r["role_name"],
                description=(
                    _days(r["days_required"])
                    + (f" · ID {r['role_id']}" if r.get("role_id") else " · Name only")
                ),
            )
            for r in thresholds
        ]

        identities = {r["role_name"]: r.get("role_id") for r in thresholds}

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
            placeholder="Choose a threshold to remove…",
        )
        await interaction.response.send_message(
            "Select a threshold to remove:",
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
            await role_automation.clear_time_threshold(
                guild_id=interaction.guild.id,
                role_name=role_name,
                role_id=role_id,
                actor_id=interaction.user.id,
            )
        except ThresholdConflictError as exc:
            await safe_followup(interaction, str(exc), ephemeral=True)
            return
        except Exception:
            logger.exception("Could not clear time threshold")
            await safe_followup(
                interaction, "Check the list to confirm removal.", ephemeral=True
            )
            return
        invalidate_xp_threshold_roles(interaction.guild.id)
        name = discord.utils.escape_markdown(label or role_name)
        await finish_role_picker(
            interaction, picker, f"✅ Removed the time rule for **{name}**."
        )
        await self._rerender()

    @discord.ui.button(label="🧹 Clear Missing", style=discord.ButtonStyle.grey, row=0)
    async def clear_missing_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not await require_role_access(interaction, automation=True):
            return
        # A renamed unlinked rule looks missing too. Only a stored Discord
        # ID can identify the deleted role for this bulk operation.
        thresholds = await self._time_rows()
        stale = [
            r
            for r in thresholds
            if type(r.get("role_id")) is int
            and r["role_id"] > 0
            and _row_is_stale(self.ctx.guild, r)
        ]
        note = (
            " Name only rules stay paused for review in Time Roles and XP Roles."
            if any(r.get("role_id") is None for r in thresholds)
            else ""
        )
        if not stale:
            await interaction.response.send_message(
                "No missing-role thresholds to clear." + note,
                ephemeral=True,
            )
            return
        if not await safe_defer(interaction, ephemeral=True):
            return
        if not await threshold_access(interaction, self, None):
            return
        current = await _confirmed_role_ids(interaction.guild)
        if current is None:
            await safe_followup(
                interaction,
                "I couldn't verify the current roles with Discord. Nothing was cleared. Try again later.",
                ephemeral=True,
            )
            return
        cleared = 0
        for r in stale:
            if not await threshold_access(interaction, self, None):
                if cleared:
                    await safe_followup(
                        interaction,
                        f"Stopped after clearing {cleared} missing-role threshold(s).",
                        ephemeral=True,
                    )
                return
            if interaction.guild.unavailable:
                break
            if r["role_id"] in current or not _row_is_stale(self.ctx.guild, r):
                continue
            try:
                await role_automation.clear_time_threshold(
                    guild_id=interaction.guild.id,
                    role_name=r["role_name"],
                    role_id=r.get("role_id"),
                    expected_days=r["days_required"],
                    actor_id=interaction.user.id,
                )
            except ThresholdConflictError:
                continue
            cleared += 1
        invalidate_xp_threshold_roles(interaction.guild.id)
        await self._rerender()
        message = f"🧹 Cleared {cleared} missing-role threshold(s)." + note
        if cleared != len(stale):
            message += (
                " Some rules could not be verified. Reopen the list to check them."
            )
        await interaction.followup.send(message, ephemeral=True)

    @discord.ui.button(label="▶️ Run Now", style=discord.ButtonStyle.blurple, row=1)
    async def run_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if not await require_role_access(interaction, automation=True):
            return
        if not await safe_defer(interaction, ephemeral=True):
            return
        cog = interaction.client.get_cog("RoleCog")  # type: ignore[attr-defined]
        if cog:
            count = await cog._assign_roles(interaction.guild)
            await interaction.followup.send(
                f"✅ Assignment complete — {count} role(s) assigned.",
                ephemeral=True,
            )

    @discord.ui.button(label="⏳ My Temp Roles", style=discord.ButtonStyle.grey, row=1)
    async def temp_roles_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        # Surfaces the `!temproles` listing (the member's own active *temporary*
        # role grants — RoleGrantsCog) inside the role hub, so the command is
        # reachable by clicking through (command-reachability audit). Navigates
        # in place to a read-only listing with a Back button to this panel.
        listing = _TempRolesView(self)
        listing.message = self.message
        await interaction.response.edit_message(
            embed=await listing.build_embed(interaction),
            view=listing,
        )


def temporary_role_summary(
    grants: list[tuple[discord.Role, datetime]], whose: str
) -> str:
    """Distinguish a lapsed timer from a role that Discord has removed."""
    from services.role_grants_service import SWEEP_MINUTES

    if not grants:
        return f"📭 {whose} no active temp roles."
    now = discord.utils.utcnow()
    pending = sum(expires <= now for _, expires in grants)
    active = len(grants) - pending
    header = f"⏳ {whose} {active} active temp role(s)"
    if pending:
        header = (
            f"{header} · {pending} awaiting removal"
            if active
            else f"⏳ {whose} {pending} awaiting removal"
        )
    lines = [header]
    for index, (role, expires) in enumerate(grants):
        state = "expired" if expires <= now else "expires"
        line = f"• {role.mention} — {state} <t:{int(expires.timestamp())}:R>"
        if len("\n".join(lines)) + len(line) > 1760:
            lines.append(f"… and {len(grants) - index} more.")
            break
        lines.append(line)
    lines.append(f"Removal checks run every {SWEEP_MINUTES} minutes.")
    if pending:
        lines.append("If a role stays after the next check, ask staff to review it.")
    return "\n".join(lines)


class _TempRolesView(BaseView):
    """Read-only listing of the viewer's active *temporary* role grants.

    The in-hub surface for ``!temproles`` (RoleGrantsCog): it shows the acting
    member's own active temp grants — the no-argument form of the command —
    reached by clicking through the role hub rather than typing the command.
    A Back button returns to the time-roles panel.
    """

    def __init__(self, parent: TimeRolesPanel) -> None:
        super().__init__(parent.ctx.author, timeout=300)
        self.parent = parent

        attach_back_button(
            self,
            label="↩ Back",
            custom_id="role:temproles:back",
            parent_builder=back_to(parent),
            row=0,
        )

    async def build_embed(self, interaction: discord.Interaction) -> discord.Embed:
        from services import role_grants_service

        embed = discord.Embed(title="⏳ My Temp Roles", color=ROLE_COLOR)
        try:
            grants = await role_grants_service.list_active_grants(
                interaction.guild,
                interaction.user.id,
                include_pending=True,
            )
        except role_grants_service.GrantUnavailableError as exc:
            embed.description = str(exc)
            return embed
        embed.description = temporary_role_summary(grants, "You have")
        if not grants:
            embed.set_footer(
                text="Staff grant temporary roles with !temprole @member 2h @role.",
            )
        return embed


class _TimeRolePickView(BaseView):
    """Ephemeral one-shot picker: choose a role, then enter the day threshold."""

    def __init__(self, parent: TimeRolesPanel, roles: list[discord.Role]) -> None:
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
            TimeDaysModal(self.parent, role, stored, picker=self)
        )


class TimeDaysModal(discord.ui.Modal, title="Set Day Threshold"):  # type: ignore[call-arg]
    days = discord.ui.TextInput(  # type: ignore[var-annotated]
        label="Days in server required",
        placeholder="0",
        max_length=5,
    )

    def __init__(
        self,
        parent: TimeRolesPanel,
        role: discord.Role,
        stored: dict | None = None,
        *,
        picker: BaseView | None = None,
    ) -> None:
        super().__init__()
        self.picker = picker
        self.parent = parent
        self.role = role
        if stored and role_automation.is_time_tier(stored):
            self.days.default = str(stored["days_required"])

    def _retry(self) -> TimeDaysModal:
        form = TimeDaysModal(self.parent, self.role, picker=self.picker)
        form.days.default = self.days.value
        return form

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not await require_role_access(interaction, automation=True):
            return
        try:
            d = int(self.days.value)
            if d < 0:
                raise ValueError
        except ValueError:
            await retry_threshold(
                interaction,
                self.picker,
                self.role,
                "Days must be a non-negative integer.",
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
            await role_automation.set_time_threshold(
                guild_id=interaction.guild.id,
                role_id=role.id,
                role_name=role.name,
                days=d,
                actor_id=interaction.user.id,
            )
        except ThresholdConflictError as exc:
            await safe_followup(interaction, str(exc), ephemeral=True)
            return
        except Exception:
            logger.exception("Could not save time threshold")
            await safe_followup(
                interaction, "Check the list to confirm the save.", ephemeral=True
            )
            return
        invalidate_xp_threshold_roles(interaction.guild.id)
        name = discord.utils.escape_markdown(role.name)
        receipt = f"✅ Saved **{name}** after {_days(d)} in the server."
        await finish_role_picker(interaction, self.picker, receipt)
        await self.parent._rerender()
