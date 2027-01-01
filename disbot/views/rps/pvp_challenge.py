"""PvP challenge accept/decline view.

Spawned from ``!rpspvp <opponent>``.  The opponent (only the opponent
can interact) either accepts — which transitions to a
:class:`_RpsPvpPlayView` for both players to pick moves — or declines.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress

import discord

from core.runtime import resources
from core.runtime.interaction_helpers import SourcePanel, safe_defer, safe_edit
from services import economy_service, game_state_service, game_wager_workflow
from utils.rps_rules import DEFAULT_VARIATION
from utils.terminal_guard import SettleOnceMixin
from views.rps._helpers import (
    RPS_PVP_ESCROW_SUBSYSTEM,
    RPS_PVP_ESCROW_VERSION,
    RPS_PVP_PENDING_SUBSYSTEM,
    RPS_PVP_PENDING_VERSION,
    PendingMatch,
    rps_pvp_canonical_user_id,
)

logger = logging.getLogger("bot.rps.pvp_challenge")


class _RpsPvpChallengeView(SettleOnceMixin, discord.ui.View):
    def __init__(
        self,
        challenger: discord.Member,
        opponent: discord.Member,
        guild_id: int,
        bet: int,
        mode: str = DEFAULT_VARIATION,
    ):
        super().__init__(timeout=180)
        self.challenger = challenger
        self.opponent = opponent
        self.guild_id = guild_id
        self.bet = bet
        self.mode = mode
        self.message: discord.Message | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.opponent.id:
            await interaction.response.send_message(
                "This challenge isn't for you.",
                ephemeral=True,
            )
            return False
        return True

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.green, emoji="✅")
    async def accept(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not self.claim_settlement():
            await safe_defer(interaction)  # a second press; the first one counts
            return
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]
        if interaction.channel_id is None or interaction.channel is None:
            await safe_edit(
                interaction, content="Challenge again in a channel.", view=self
            )
            self.stop()
            return
        pending = PendingMatch(
            self.guild_id, interaction.channel_id, self.challenger.id, self.opponent.id
        )
        if not pending.acquire():
            if await safe_edit(
                interaction,
                content="One of you is already playing here. Finish that match, then challenge again.",
                view=self,
            ):
                self.stop()
            else:
                self.rearm_settlement()
            return
        started = False
        try:
            started = await self._start(interaction, pending)
        finally:
            if not started:
                pending.release()

    async def _start(
        self, interaction: discord.Interaction, pending: PendingMatch
    ) -> bool:
        from views.rps.pvp_play import _RpsPvpPlayView

        # Bail if the edit fails: the rest of this handler persists the
        # pending match and spawns the play view in the channel, and
        # an already-failed interaction means the players won't see the
        # accepted state.
        if not await safe_edit(
            interaction,
            content="✅ Challenge accepted — both players, choose your move!",
            view=self,
        ):
            self.rearm_settlement()
            return False
        # A challenger who left can't pick a move, so would only forfeit a stake.
        if (
            self.bet > 0
            and interaction.guild is not None
            and resources.resolve_member(interaction.guild, self.challenger.id) is None
        ):
            await safe_edit(
                interaction,
                content="❌ Challenge cancelled. The challenger has left the server.",
                view=self,
            )
            self.stop()
            return False
        # P0-1 (D1) — escrow both stakes the moment the challenge is
        # accepted.  The pot leaves both wallets atomically here, so the
        # loser cannot be short at settle (the old credit-then-overdraft-
        # debit mint window is gone).  If either player can no longer
        # afford the stake, abort before any move is picked.
        if self.bet > 0:
            try:
                escrow = await game_wager_workflow.open_pvp_wager(
                    guild_id=self.guild_id,
                    channel_id=interaction.channel_id,
                    subsystem=RPS_PVP_ESCROW_SUBSYSTEM,
                    version=RPS_PVP_ESCROW_VERSION,
                    p1_id=self.challenger.id,
                    p2_id=self.opponent.id,
                    stake=self.bet,
                    reason="rps:pvp_escrow",
                )
            except economy_service.InsufficientFundsError:
                await safe_edit(
                    interaction,
                    content=(
                        "❌ Challenge cancelled — both players need "
                        f"**{self.bet}** 🪙 to stake."
                    ),
                    view=self,
                )
                self.stop()
                return False
            except game_wager_workflow.WagerAlreadyOpenError:
                await safe_edit(
                    interaction,
                    content=(
                        "❌ Challenge cancelled. One of you still has a bet open in "
                        "this channel. Finish that game first."
                    ),
                    view=self,
                )
                self.stop()
                return False
        ch = interaction.channel
        play_view = _RpsPvpPlayView(
            self.challenger,
            self.opponent,
            self.guild_id,
            self.bet,
            ch,  # type: ignore[arg-type]
            self.mode,
        )
        play_view.pending = pending
        if self.bet > 0:
            play_view.match_id = escrow.match_id
        try:
            await self._checkpoint(interaction)
            play_view.message = await ch.send(  # type: ignore[union-attr]
                f"{self.challenger.mention} {self.opponent.mention} — click below to "
                "pick your move (only you can see your choice):",
                view=play_view,
            )
        except (asyncio.CancelledError, Exception):
            # Nobody can play a match whose buttons were never confirmed. The
            # outer finally releases both players, so end it completely here:
            # drain the old checkpoint first so it cannot clear a rematch, and
            # give held stakes back before either player can bet again.
            play_view.claim_settlement()
            play_view.stop()
            self.stop()
            await play_view._clear_pending()
            note = "Challenge cancelled. I couldn't start the match. Challenge again."
            if self.bet and not await self._return_stakes(play_view):
                note = (
                    "Challenge cancelled. I couldn't start the match or return "
                    "the stakes yet. They are held and come back automatically; "
                    "tell staff if they don't."
                )
            with suppress(discord.HTTPException, OSError, asyncio.TimeoutError):
                await SourcePanel(interaction).edit(content=note, view=None)
            raise
        self.stop()
        return True

    async def _return_stakes(self, play_view) -> bool:
        """Refund this match's escrow; ``False`` when it could not be done now."""
        try:
            await game_wager_workflow.refund_pvp(
                guild_id=self.guild_id,
                channel_id=play_view.channel.id,
                subsystem=RPS_PVP_ESCROW_SUBSYSTEM,
                p1_id=self.challenger.id,
                p2_id=self.opponent.id,
                match_id=play_view.match_id,
                reason="rps:pvp_refund",
            )
        except Exception:  # noqa: BLE001 — the rows stay for recovery
            logger.exception("rps pvp: refund of an unstarted match failed")
            return False
        return True

    async def _checkpoint(self, interaction: discord.Interaction) -> None:
        # PR G1 — persist the pending match so cog_load can drop
        # stranded rows after a restart.  The view itself cannot be
        # restored (live view objects do not survive a process bounce),
        # so the saved state is recovery telemetry, not a resume
        # surface: cog_load lists and clears.  Failures are non-fatal —
        # the active play view owns choices until settlement.
        try:
            await game_state_service.save(
                guild_id=self.guild_id,
                user_id=rps_pvp_canonical_user_id(
                    self.challenger.id,
                    self.opponent.id,
                ),
                channel_id=interaction.channel_id,
                subsystem=RPS_PVP_PENDING_SUBSYSTEM,
                state={
                    "p1_id": self.challenger.id,
                    "p2_id": self.opponent.id,
                    "guild_id": self.guild_id,
                    "channel_id": interaction.channel_id,
                    "bet": self.bet,
                    "choices": {},
                },
                version=RPS_PVP_PENDING_VERSION,
                fresh_id=True,
            )
        except Exception as exc:
            logger.warning("rps_pvp_pending save (accept) failed: %s", exc)

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.red, emoji="❌")
    async def decline(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not self.claim_settlement():
            await safe_defer(interaction)
            return
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]
        await safe_edit(
            interaction,
            content=f"❌ {self.opponent.display_name} declined the challenge.",
            view=self,
        )
        self.stop()

    async def on_timeout(self):
        if not self.claim_settlement():
            return
        if self.message is None:
            self.stop()
            return
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]
        try:
            await self.message.edit(content="⏰ Challenge timed out.", view=self)
        except Exception:
            pass
        self.stop()
