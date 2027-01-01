"""Private, one-shot decisions for interrupted temporary role expiry."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime
from time import monotonic

import discord
from aiohttp import ClientError

from core.runtime.interaction_helpers import is_private, safe_defer, safe_followup
from services import timer_review
from utils.role_feasibility import evaluate_role, remedy_for
from views.base import BaseView
from views.paginated_select import attach_windowed_select
from views.roles._helpers import RoleAutomationPanel, threshold_access

log = logging.getLogger("bot")
_REOPEN = "Reopen **Roles → Diagnostics → Review timers** to check the list."


class _DeniedError(ValueError):
    """Only safe, local instructions belong in this exception."""


@dataclass(frozen=True)
class _Preview:
    row: dict
    actor_joined: datetime
    member_joined: datetime
    name: str
    permissions: int


async def _authority(
    interaction: discord.Interaction, panel: RoleAutomationPanel
) -> tuple[discord.Guild, discord.Member]:
    guild_id = panel.ctx.guild.id
    actor_id = panel.ctx.author.id
    if interaction.guild_id != guild_id or interaction.user.id != actor_id:
        raise _DeniedError("Use your own panel in the original server.")
    guild = await interaction.client.fetch_guild(guild_id)
    if guild.id != guild_id or guild.unavailable:
        raise _DeniedError("I couldn't verify this server.")
    actor = await guild.fetch_member(actor_id)
    if (
        actor.id != actor_id
        or actor.guild is not guild
        or not actor.guild_permissions.administrator
        or actor.is_timed_out()
        or actor.joined_at is None
    ):
        raise _DeniedError("Only a current server administrator can review timers.")
    return guild, actor


async def _inspect(
    interaction: discord.Interaction, panel: RoleAutomationPanel, row: dict
) -> _Preview:
    guild, actor = await _authority(interaction, panel)
    user = interaction.client.user
    if row["guild_id"] != guild.id or user is None:
        raise _DeniedError("I couldn't match this timer to the server.")
    role = next((r for r in guild.roles if r.id == row["role_id"]), None)
    if role is None or role.guild is not guild:
        raise _DeniedError("Role missing. Wait for the next expiry check.")
    me = await guild.fetch_member(user.id)
    if me.id != user.id or me.guild is not guild:
        raise _DeniedError("I couldn't verify my permissions.")
    verdict = evaluate_role(role, bot_member=me, actor=actor)
    if not verdict.ok:
        raise _DeniedError(f"{verdict.reason}. {remedy_for(verdict.code)}")
    member = await guild.fetch_member(row["member_id"])
    if (
        member.guild is not guild
        or member.id != row["member_id"]
        or member.joined_at is None
        or member.joined_at >= row["expires_at"]
        or role not in member.roles
        or actor.joined_at is None
    ):
        raise _DeniedError(
            "Access or membership changed. Wait for the next expiry check."
        )
    return _Preview(
        dict(row), actor.joined_at, member.joined_at, role.name, role.permissions.value
    )


async def _show(
    interaction: discord.Interaction, content: str, view: BaseView | None = None
) -> None:
    mentions = discord.AllowedMentions.none()
    try:
        await interaction.edit_original_response(
            content=content, view=view, allowed_mentions=mentions
        )
    except (discord.HTTPException, ClientError, OSError, asyncio.TimeoutError):
        try:
            await safe_followup(
                interaction,
                content,
                ephemeral=True,
                view=view,
                allowed_mentions=mentions,
            )
        except (ClientError, OSError, asyncio.TimeoutError):
            log.warning("Private timer review response unavailable", exc_info=True)


async def _page(
    interaction: discord.Interaction, panel: RoleAutomationPanel, after: int = 0
) -> None:
    try:
        guild, _ = await _authority(interaction, panel)
        rows = await timer_review.list_interrupted(guild.id, after=after, limit=25)
        if any(r["guild_id"] != guild.id for r in rows):
            raise _DeniedError("I couldn't verify this list.")
    except _DeniedError as exc:
        await _show(interaction, str(exc))
        return
    except Exception:
        log.exception("Unable to load interrupted role timers")
        await _show(interaction, "I couldn't verify access or load timers. " + _REOPEN)
        return
    if not rows:
        await _show(interaction, "No more interrupted timers. " + _REOPEN)
        return
    await _show(
        interaction,
        "An expiry attempt may have succeeded before I lost confirmation. "
        "I paused retries to protect new grants. Choose a timer to review privately. "
        "Nothing changes until you confirm. If a receipt is missing, check this list first.",
        _Review(panel, rows),
    )


class TimerReviewButton(discord.ui.Button[RoleAutomationPanel]):
    def __init__(self) -> None:
        super().__init__(
            label="Review timers", row=0, style=discord.ButtonStyle.blurple
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        panel = self.view
        if panel is None or interaction.response.is_done():
            return
        if not await safe_defer(interaction, thinking=True, ephemeral=True):
            return
        if await threshold_access(interaction, panel, None):
            await _page(interaction, panel)


class _Review(BaseView):
    def __init__(
        self,
        panel: RoleAutomationPanel,
        rows: list[dict],
        preview: _Preview | None = None,
    ) -> None:
        super().__init__(panel.ctx.author, timeout=120)
        self.panel = panel
        self.rows = rows
        self.preview = preview
        self.deadline = monotonic() + 120
        if preview is not None or len(rows) < 25:
            self.remove_item(self.more)
        if preview is None:
            self.remove_item(self.confirm)
            options = [
                discord.SelectOption(
                    label=f"Timer #{r['grant_id']} · member {r['member_id']}",
                    description=f"Role {r['role_id']} · expired {r['expires_at']:%Y-%m-%d %H:%M %Z}",
                    value=str(r["grant_id"]),
                )
                for r in rows
            ]
            attach_windowed_select(
                self,
                options,
                self.pick,
                placeholder="Review a timer",
                select_row=0,
                nav_row=1,
            )

    async def _take(self, interaction: discord.Interaction) -> bool:
        if not is_private(interaction.message) or not await safe_defer(interaction):
            return False
        if not await threshold_access(interaction, self.panel, self):
            return False
        if self.is_finished():
            return False
        self.stop()
        if monotonic() >= self.deadline:
            await _show(interaction, "Review expired. " + _REOPEN)
            return False
        return True

    @discord.ui.button(label="Cancel", row=2)
    async def cancel(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if await self._take(interaction):
            await _show(
                interaction, "Cancelled. I left this review without making changes."
            )

    @discord.ui.button(label="Next timers", row=2)
    async def more(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if await self._take(interaction):
            await _page(interaction, self.panel, self.rows[-1]["grant_id"])

    async def pick(self, interaction: discord.Interaction, values: list[str]) -> None:
        if not await self._take(interaction):
            return
        row = next((r for r in self.rows if values == [str(r["grant_id"])]), None)
        if row is None:
            await _show(interaction, _REOPEN)
            return
        try:
            preview = await _inspect(interaction, self.panel, row)
        except _DeniedError as exc:
            await _show(interaction, f"{exc} {_REOPEN}")
            return
        except Exception:
            log.exception("Unable to verify timer access")
            await _show(
                interaction,
                "I couldn't verify the member, role or permissions. " + _REOPEN,
            )
            return
        name = discord.utils.escape_markdown(
            discord.utils.escape_mentions(preview.name)
        )
        await _show(
            interaction,
            f"**Timer #{row['grant_id']}** · <@{row['member_id']}> currently holds **{name}** (role ID {row['role_id']}).\n"
            f"Started {discord.utils.format_dt(row['created_at'])} · expired {discord.utils.format_dt(row['expires_at'])} · "
            f"removal attempt recorded {discord.utils.format_dt(row['expiry_started_at'])}.\n"
            "I can't tell whether someone granted this role again. Check Discord's audit log and other grants first. "
            "**Close timer** retires only this timer. It never removes or grants a role. "
            "If access should end, cancel and review removal separately. Confirm within two minutes.",
            _Review(self.panel, [], preview),
        )

    @discord.ui.button(
        label="Close timer · keep access", style=discord.ButtonStyle.green, row=2
    )
    async def confirm(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        preview = self.preview
        if preview is None or not await self._take(interaction):
            return

        async def recheck() -> None:
            if await _inspect(interaction, self.panel, preview.row) != preview:
                raise _DeniedError("Your membership, the member or the role changed.")
            if self.panel.is_finished() or self.panel.lost_message(self.panel.message):
                raise _DeniedError("The original panel closed.")

        try:
            audited = await timer_review.resolve_interrupted(
                preview.row,
                guild_id=self.panel.ctx.guild.id,
                actor_id=interaction.user.id,
                deadline=self.deadline,
                recheck=recheck,
            )
        except _DeniedError as exc:
            await _show(interaction, f"{exc} {_REOPEN}")
            return
        except timer_review.StaleTimerError:
            await _show(interaction, "This review changed or expired. " + _REOPEN)
            return
        except Exception:
            log.exception("Unable to verify timer resolution")
            await _show(
                interaction,
                "I couldn't confirm the result. Check before retrying. " + _REOPEN,
            )
            return
        receipt = (
            f"Closed timer #{preview.row['grant_id']}. I made no Discord role changes."
        )
        if not audited:
            receipt += " I couldn't confirm staff logging. Do not retry."
        await _show(interaction, receipt)
