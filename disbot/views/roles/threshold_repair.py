"""Administrator-only, short-lived review of old name-only reward settings."""

from __future__ import annotations

import logging
from itertools import islice
from time import monotonic

import discord

from core.runtime.interaction_helpers import is_private, safe_defer
from services import role_automation, threshold_repair
from utils.db import roles
from utils.role_feasibility import evaluate_role
from views.base import BaseView
from views.paginated_select import attach_windowed_select
from views.roles import _review_response
from views.roles._helpers import (
    RoleAutomationPanel,
    require_role_access,
    threshold_access,
)
from views.selectors import attach_role_select

log = logging.getLogger("bot")
_REOPEN = "Reopen **Repair rules** in Time Roles or XP Roles."


def _settings(row: dict) -> str:
    parts = []
    if role_automation.is_time_tier(row):
        parts.append(f"{row['days_required']} days")
    if role_automation.is_xp_reward(row):
        switch = "on" if row["xp_auto_assign"] else "off"
        parts.append(f"level {row['level_required']} (auto-assign {switch})")
    return " · ".join(parts)


def _name(value: str) -> str:
    return discord.utils.escape_markdown(discord.utils.escape_mentions(value))


def _permissions(value: int) -> str:
    enabled = [name.replace("_", " ") for name, on in discord.Permissions(value) if on]
    if value & ~discord.Permissions.all().value:
        enabled.insert(0, "Unknown permissions (check Discord)")
    if not enabled:
        return "None"
    summary = ", ".join(islice(enabled, 10))
    if len(enabled) > 10:
        summary += f" (+{len(enabled) - 10} more)"
    return summary


def _summary(row: dict) -> str:
    name = _name(row["role_name"])
    if row["display_name"] and row["display_name"] != row["role_name"]:
        name += f" (displayed as {_name(row['display_name'])})"
    return f"**{name}** · {_settings(row)}"


def _tie_warning(rows: list[dict], row: dict) -> str:
    warning = ""
    if role_automation.is_time_tier(row) and any(
        r["role_name"] != row["role_name"]
        and role_automation.is_time_tier(r)
        and r["days_required"] == row["days_required"]
        for r in rows
    ):
        warning += " Another time rule uses the same day. While tied, the time reward stays paused. Set different days in Time Roles."
    if row["xp_auto_assign"] and any(
        r["role_name"] != row["role_name"]
        and r["xp_auto_assign"]
        and r["level_required"] == row["level_required"]
        for r in rows
    ):
        warning += " Two active XP rules share a level. Single-role mode cannot choose between them. Check XP Roles."
    return warning


def _explain(guild: discord.Guild, row: dict) -> str:
    matches = role_automation.legacy_role_matches(guild, row["role_name"])
    if not matches:
        return "No name match. The old role may have been renamed or deleted."
    if len(matches) > 1:
        return "Several roles match. Check the ID in Discord before confirming."
    if guild.me is not None:
        verdict = evaluate_role(matches[0], bot_member=guild.me)
        if not verdict.ok:
            return f"I can't assign the matching role. {verdict.reason}"
    return "One name matches. Even an identical name can belong to a replacement."


class RepairButton(discord.ui.Button[RoleAutomationPanel]):
    def __init__(self) -> None:
        super().__init__(label="Repair rules", row=0, style=discord.ButtonStyle.blurple)

    async def callback(self, interaction: discord.Interaction) -> None:
        panel = self.view
        if panel is None or not await safe_defer(
            interaction, thinking=True, ephemeral=True
        ):
            return
        if not await threshold_access(interaction, panel, None):
            return
        try:
            rows = await roles.get_reviewable_thresholds(panel.ctx.guild.id)
        except Exception:
            log.exception("Reward review unavailable")
            await _review_response.show(
                interaction, "I couldn't load these rules. " + _REOPEN
            )
            return
        pending = [row for row in rows if row["role_id"] is None]
        if not pending:
            await _review_response.show(
                interaction,
                "No name-only rules remain. Check linked roles separately in Time Roles and XP Roles.",
            )
            return
        await _review_response.show(
            interaction,
            f"{len(pending)} rule(s) paused without a role ID. "
            "Choose one to review both settings. No changes until you confirm. "
            "If this expires or I restart, check the panel before retrying.",
            _ReviewFlow(panel, rows),
        )


class _ReviewFlow(BaseView):
    """Replace each step with fresh controls. A confirm click can only be used once."""

    def __init__(
        self,
        panel: RoleAutomationPanel,
        rows: list[dict],
        *,
        row: dict | None = None,
        review: threshold_repair.Review | None = None,
        deadline: float | None = None,
    ) -> None:
        super().__init__(panel.ctx.author, timeout=120)
        self.panel = panel
        self.rows = rows
        self.pending = [r for r in rows if r["role_id"] is None]
        self.deadline = deadline if deadline is not None else monotonic() + 120
        self.row = row
        self.review = review
        if review is None:
            self.remove_item(self.confirm)
            if row is None:
                options = [
                    discord.SelectOption(
                        label=r["role_name"][:100],
                        value=str(i),
                        description=_settings(r)[:100],
                    )
                    for i, r in enumerate(self.pending)
                ]
                attach_windowed_select(
                    self,
                    options,
                    self.pick_rule,
                    placeholder="Choose a paused rule",
                    select_row=0,
                    nav_row=1,
                )
            else:
                attach_role_select(
                    self, panel.ctx.guild.roles, self.pick_role, select_row=0, nav_row=1
                )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await super().interaction_check(
            interaction
        ) and await require_role_access(interaction, automation=True)

    async def _take(self, interaction: discord.Interaction) -> bool:
        if not is_private(interaction.message) or not await safe_defer(interaction):
            return False
        if not await threshold_access(interaction, self.panel, self):
            return False
        self.stop()
        if monotonic() >= self.deadline:
            await _review_response.show(interaction, "This review expired. " + _REOPEN)
            return False
        return True

    async def pick_rule(
        self, interaction: discord.Interaction, values: list[str]
    ) -> None:
        if not await self._take(interaction):
            return
        row = next((r for i, r in enumerate(self.pending) if values == [str(i)]), None)
        guild = self.panel.ctx.guild
        if row is None or not any(not r.is_default() for r in guild.roles):
            await _review_response.show(
                interaction, "No available rule or role. " + _REOPEN
            )
            return
        note = _tie_warning(self.rows, row)
        await _review_response.show(
            interaction,
            f"{_summary(row)}\n{_explain(guild, row)}{note}\n"
            "Choose a non-staff role below both your top role and mine.",
            _ReviewFlow(self.panel, self.rows, row=row, deadline=self.deadline),
        )

    async def pick_role(self, interaction: discord.Interaction, role_id: int) -> None:
        if self.row is None or not await self._take(interaction):
            return
        try:
            review = await threshold_repair.inspect_target(
                interaction.client,
                self.panel.ctx.guild.id,
                interaction.user.id,
                self.row,
                role_id,
            )
        except threshold_repair.ReviewDeniedError as exc:
            await _review_response.show(interaction, f"{exc} {_REOPEN}")
            return
        except Exception:
            log.exception("Cannot verify reward role")
            await _review_response.show(
                interaction, "I couldn't verify the role and permissions. " + _REOPEN
            )
            return
        await _review_response.show(
            interaction,
            f"{_summary(self.row)}\nLink to **{_name(review.name)}** · ID {review.role_id}?\n"
            f"Role permissions · {_permissions(review.permissions)}\n"
            "Both saved settings stay unchanged. Enabled rewards can apply on the next "
            "eligible check, including if another admin changes a competing rule. "
            "No immediate grants. Check channel overrides in Discord before confirming."
            + _tie_warning(self.rows, self.row),
            _ReviewFlow(self.panel, self.rows, review=review, deadline=self.deadline),
        )

    @discord.ui.button(label="Cancel", row=2)
    async def cancel(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if await self._take(interaction):
            await _review_response.show(interaction, "Cancelled. No changes.")

    @discord.ui.button(label="Confirm link", style=discord.ButtonStyle.green, row=2)
    async def confirm(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if self.review is None or not await self._take(interaction):
            return
        try:
            audited = await threshold_repair.confirm(
                interaction.client,
                self.review,
                guild_id=interaction.guild_id,
                actor_id=interaction.user.id,
                deadline=self.deadline,
            )
        except (
            threshold_repair.ReviewDeniedError,
            roles.ThresholdConflictError,
        ) as exc:
            await _review_response.show(interaction, f"{exc} {_REOPEN}")
            return
        except Exception:
            log.exception("Unable to confirm reward repair")
            await _review_response.show(
                interaction,
                "I couldn't confirm the save. Check the role ID in "
                "Time Roles and XP Roles before retrying. " + _REOPEN,
            )
            return
        receipt = f"Linked {_summary(self.review.row)} to {_name(self.review.name)} · ID {self.review.role_id}."
        if not audited:
            receipt += " I couldn't confirm staff logging. Do not retry the save."
        try:
            rows = await roles.get_reviewable_thresholds(self.review.guild_id)
            receipt += _tie_warning(rows, self.review.row)
            receipt += f"\nName-only rules remaining: {sum(r['role_id'] is None for r in rows)}."
        except Exception:
            log.exception("Cannot refresh reward review")
        await _review_response.show(
            interaction, receipt + " Reopen the panel for current settings."
        )
