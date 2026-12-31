"""Blackjack PvP challenge + match orchestration (S4.5).

The challenge view collects accept/decline from the opponent.  When
accepted, ``_start_pvp`` deals both hands and creates the per-player
``BlackjackView`` instances.  ``_resolve_pvp`` runs once both players
finish (or both natural-blackjack out) and applies the bet-swap.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress

import discord

from core.runtime import resources, usage
from core.runtime.interaction_helpers import safe_defer, safe_edit
from services import economy_service, game_wager_workflow
from services.blackjack_engine import is_blackjack as _is_blackjack
from services.blackjack_persistence import _clear_pvp_match, _save_pvp_match
from services.blackjack_state import (
    BLACKJACK_PVP_ESCROW_SUBSYSTEM,
    BLACKJACK_PVP_ESCROW_VERSION,
    _active,
    _Game,
    _pvp,
    _PvPState,
)
from utils.terminal_guard import SettleOnceMixin
from utils.ui_constants import ECONOMY_COLOR, GAME_COLOR
from views.base import handle_view_error as _on_view_error
from views.blackjack.embeds import _game_embed
from views.blackjack.solo_view import BlackjackView
from views.wager_notices import COINS_UNCONFIRMED

logger = logging.getLogger("bot.views.blackjack.pvp")


class _ChallengeView(SettleOnceMixin, discord.ui.View):
    def __init__(
        self,
        challenger: discord.Member,
        opponent: discord.Member,
        guild_id: int,
        bet: int,
    ):
        super().__init__(timeout=60)
        self.challenger = challenger
        self.opponent = opponent
        self.guild_id = guild_id
        self.bet = bet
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
        # Bail if the edit fails: _start_pvp deals both hands and sends
        # per-player messages to the channel — if the accept edit was
        # rejected by Discord (token expired, channel gone) we'd end up
        # with two live blackjack hands and no acknowledged challenge.
        if not await safe_edit(
            interaction,
            content="✅ Challenge accepted — dealing hands…",
            view=self,
        ):
            self.rearm_settlement()
            return
        self.stop()
        await _start_pvp(
            interaction,
            self.challenger,
            self.opponent,
            self.guild_id,
            self.bet,
        )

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

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item,  # type: ignore[type-arg]
    ) -> None:
        await _on_view_error(self, interaction, error, item)


async def _start_pvp(
    interaction: discord.Interaction,
    p1: discord.Member,
    p2: discord.Member,
    guild_id: int,
    bet: int,
):
    channel = interaction.channel
    # A challenger who left can't play, so would only forfeit a stake.
    if (
        bet > 0
        and interaction.guild is not None
        and resources.resolve_member(interaction.guild, p1.id) is None
    ):
        await channel.send(  # type: ignore[union-attr]
            "❌ Match cancelled. The challenger has left the server.",
        )
        return
    key = frozenset({p1.id, p2.id})
    # One blackjack game per player: a second challenge, or a hand still open
    # against the dealer, must not be overwritten. Check and take both seats
    # before anything waits.
    if key in _pvp or any((p.id, guild_id) in _active for p in (p1, p2)):
        await channel.send(  # type: ignore[union-attr]
            "❌ Match cancelled. One of you already has a blackjack game "
            "running. Finish it, then challenge again.",
        )
        return
    state = _PvPState(p1.id, p2.id, guild_id, bet, channel.id)
    games: dict[int, _Game] = {}
    for uid, peer in ((p1.id, p2.id), (p2.id, p1.id)):
        game = _Game(uid, guild_id, bet, channel_id=channel.id)
        game.pvp_peer_id = peer
        game.pvp_state = state
        games[uid] = game
        _active[(uid, guild_id)] = game
    _pvp[key] = state
    views: list[BlackjackView] = []
    try:
        # P0-1 (D1) — escrow both stakes before dealing.  If either player
        # can no longer afford the stake, abort the match without dealing
        # (the old flow dealt both hands then minted/short-paid at resolve).
        if bet > 0:
            try:
                escrow = await game_wager_workflow.open_pvp_wager(
                    guild_id=guild_id,
                    channel_id=channel.id,
                    subsystem=BLACKJACK_PVP_ESCROW_SUBSYSTEM,
                    version=BLACKJACK_PVP_ESCROW_VERSION,
                    p1_id=p1.id,
                    p2_id=p2.id,
                    stake=bet,
                    reason="blackjack:pvp_escrow",
                )
            except economy_service.InsufficientFundsError:
                _release_seats(state, games)
                await channel.send(  # type: ignore[union-attr]
                    f"❌ Match cancelled — both players need **{bet}** 🪙 to stake.",
                )
                return
            except game_wager_workflow.WagerAlreadyOpenError:
                _release_seats(state, games)
                await channel.send(  # type: ignore[union-attr]
                    "❌ Match cancelled. One of you still has a bet open in this "
                    "channel. Finish that game first.",
                )
                return
            state.match_id = escrow.match_id

        for player in (p1, p2):
            await _deal_pvp_hand(player, games[player.id], state, channel, views)
    except (Exception, asyncio.CancelledError):
        await _abort_pvp(state, games, views, channel)
        raise

    # PR G3 — initial PvP match save once both views are live (or
    # both players hit natural blackjack and we're about to resolve).
    await _save_pvp_match(state)

    # If both got instant blackjack
    if len(state.results) == 2:
        await _resolve_pvp(state, channel)  # type: ignore[arg-type]


async def _deal_pvp_hand(
    player: discord.Member,
    game: _Game,
    state: _PvPState,
    channel,
    views: list[BlackjackView],
) -> None:
    uid, key = player.id, (player.id, game.guild_id)
    if _is_blackjack(game.player):
        embed = _game_embed(
            game,
            reveal=True,
            title=f"🃏 {player.display_name}'s hand",
        )
        embed.color = ECONOMY_COLOR
        embed.add_field(
            name="Blackjack!",
            value="Waiting for opponent…",
            inline=False,
        )
        msg = await channel.send(content=player.mention, embed=embed)
        state.messages[uid] = msg
        state.results[uid] = 21
        _active.pop(key, None)
        return

    async def _pvp_finish(g: _Game, hand_val: int):
        state.results[g.user_id] = hand_val
        if len(state.results) == 2:
            await _resolve_pvp(state, channel)

    view = BlackjackView(game, on_finish=_pvp_finish)
    views.append(view)
    embed = _game_embed(game, title=f"🃏 {player.display_name}'s hand")
    msg = await channel.send(content=player.mention, embed=embed, view=view)
    view.message = msg
    state.messages[uid] = msg


def _release_seats(state: _PvPState, games: dict[int, _Game]) -> None:
    """Free only the seats this match took, never a newer game's."""
    for uid, game in games.items():
        if _active.get((uid, state.guild_id)) is game:
            _active.pop((uid, state.guild_id))
    key = frozenset({state.p1, state.p2})
    if _pvp.get(key) is state:
        _pvp.pop(key)


async def _abort_pvp(
    state: _PvPState,
    games: dict[int, _Game],
    views: list[BlackjackView],
    channel,
) -> None:
    """A match that could not be dealt: no hand stays live and no coins stay held."""
    if not state.claim_settlement():
        return
    for view in views:
        view._over = True
        view.stop()
    _release_seats(state, games)
    await _clear_pvp_match(state)
    note = "❌ Match cancelled. I couldn't deal both hands. Challenge again."
    if state.bet > 0 and state.match_id is not None:
        try:
            await game_wager_workflow.refund_pvp(
                guild_id=state.guild_id,
                channel_id=state.channel_id,
                subsystem=BLACKJACK_PVP_ESCROW_SUBSYSTEM,
                p1_id=state.p1,
                p2_id=state.p2,
                match_id=state.match_id,
                reason="blackjack:pvp_refund",
            )
        except Exception:  # noqa: BLE001 — the rows stay for recovery
            logger.exception("blackjack pvp: refund of an undealt match failed")
            note = f"{note}\n{COINS_UNCONFIRMED}"
    with suppress(discord.HTTPException, OSError, asyncio.TimeoutError):
        await channel.send(note)


async def _resolve_pvp(state: _PvPState, channel: discord.TextChannel):
    # Settle-once: ``_resolve_pvp`` is reachable from both players' finish
    # callbacks and the instant-blackjack path; a re-entry (a per-player
    # ``BlackjackView`` firing ``on_finish`` twice, or a late duplicate) would
    # post a second result embed and re-call the (idempotent) wager settle.
    # Claim the terminal transition synchronously before any await so the second
    # caller short-circuits. (The ``_pvp.pop`` below stays — it drops the live
    # match registry entry — but is no longer the de-facto double-settle guard.)
    if not state.claim_settlement():
        return
    key = frozenset({state.p1, state.p2})
    if _pvp.get(key) is state:
        _pvp.pop(key)
    # PR G3 — match is fully resolved; drop the persisted gameplay row.
    # The escrow settle below is a separate, atomic transaction, so a
    # clear failure here is non-fatal (the 24h game_state GC sweeps it).
    await _clear_pvp_match(state)

    v1 = state.results.get(state.p1, -1)
    v2 = state.results.get(state.p2, -1)

    if v1 == -1 and v2 == -1:
        result = "🤝 Both busted — tie! No coins exchanged."
        winner_id = None
    elif v1 == -1:
        winner_id = state.p2
        result = f"<@{state.p2}> wins (opponent busted)!"
    elif v2 == -1:
        winner_id = state.p1
        result = f"<@{state.p1}> wins (opponent busted)!"
    elif v1 > v2:
        winner_id = state.p1
        result = f"<@{state.p1}> wins with **{v1}** vs **{v2}**!"
    elif v2 > v1:
        winner_id = state.p2
        result = f"<@{state.p2}> wins with **{v2}** vs **{v1}**!"
    else:
        result = f"🤝 Tie — both had **{v1}**. No coins exchanged."
        winner_id = None

    # P0-1 (D1) — stakes were escrowed at accept.  Pay the pot to the
    # winner, or return both stakes on a tie, atomically + idempotently
    # through the wager workflow (no mint window, no short-pay).
    if state.bet > 0:
        kwargs = {
            "guild_id": state.guild_id,
            "channel_id": state.channel_id,
            "subsystem": BLACKJACK_PVP_ESCROW_SUBSYSTEM,
            "p1_id": state.p1,
            "p2_id": state.p2,
            "match_id": state.match_id,
        }
        try:
            if winner_id:
                settlement = await game_wager_workflow.settle_pvp(
                    **kwargs,
                    winner_id=winner_id,
                    reason="blackjack:pvp_win",
                )
            else:
                settlement = await game_wager_workflow.refund_pvp(
                    **kwargs,
                    reason="blackjack:pvp_refund",
                )
        except Exception:  # noqa: BLE001 — the players must still hear it
            logger.exception("blackjack pvp: settling %s failed", state.match_id)
            settlement = None
            result += f"\n{COINS_UNCONFIRMED}"
    if not state.bet or (settlement is not None and settlement.paid):
        usage.committed(state.guild_id, "game.blackjack.pvp")

    embed = discord.Embed(
        title="🃏 Blackjack PvP Result",
        description=result,
        color=ECONOMY_COLOR if winner_id else GAME_COLOR,
    )
    embed.add_field(
        name=f"<@{state.p1}>",
        value=f"**{v1 if v1 >= 0 else 'Bust'}**",
        inline=True,
    )
    embed.add_field(
        name=f"<@{state.p2}>",
        value=f"**{v2 if v2 >= 0 else 'Bust'}**",
        inline=True,
    )
    await channel.send(embed=embed)
