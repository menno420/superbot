"""Blackjack tournament views + round orchestration (S4.5).

Three pieces:

  _TournRegistrationView  — the persistent "Join" button on the
                            registration message
  _TournBlackjackView     — one-view-per-round-per-player game view
  _start_tourn_round      — deals a fresh hand for one player's round
  _check_tourn_done       — runs when every player has finished;
                            ranks results, pays out the pot, cleans up
                            channels, drops persisted entries.
"""

from __future__ import annotations

import logging

import discord
from discord.ext import commands

from core.runtime import resources, usage
from services import game_wager_workflow, tournament_state_service
from services.blackjack_engine import hand_value as _hand_value
from services.blackjack_engine import is_blackjack as _is_blackjack
from services.blackjack_state import (
    BLACKJACK_TOURNAMENT_SUBSYSTEM,
    TOURN_BET_PER_ROUND,
    _active,
    _BjTournament,
    _Game,
    _tournaments,
    _TournPlayerState,
)
from utils.channels import delete_later
from utils.ui_constants import ECONOMY_COLOR, ERROR_COLOR, GAME_COLOR, SUCCESS_COLOR
from views.base import handle_view_error as _on_view_error
from views.blackjack.embeds import _game_embed, _update_tourn_embed

logger = logging.getLogger("bot")


class _TournRegistrationView(discord.ui.View):
    def __init__(self, tournament: _BjTournament):
        super().__init__(timeout=tournament.duration_mins * 60 + 10)
        self.tourn = tournament

    @discord.ui.button(
        label="Join Tournament",
        style=discord.ButtonStyle.green,
        emoji="🃏",
    )
    async def join_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        ok, msg = await self.tourn.try_join(interaction.user.id)
        await interaction.response.send_message(msg, ephemeral=True)
        if ok:
            await _update_tourn_embed(self.tourn)

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item,  # type: ignore[type-arg]
    ) -> None:
        await _on_view_error(self, interaction, error, item)


class _TournBlackjackView(discord.ui.View):
    """One view per round per player in a tournament."""

    def __init__(
        self,
        game: _Game,
        player_state: _TournPlayerState,
        channel: discord.TextChannel,
        tourn: _BjTournament,
        bot: commands.Bot,
    ):
        super().__init__(timeout=120)
        self.game = game
        self.ps = player_state
        self.channel = channel
        self.tourn = tourn
        self.bot = bot
        self.message: discord.Message | None = None
        self._closed = False

    async def _finish_round(
        self,
        interaction: discord.Interaction,
        result: str,
        color: discord.Color,
        chip_delta: int,
        reveal: bool = True,
    ):
        if not self._claim_round():
            return
        self.ps.chips = max(0, self.ps.chips + chip_delta)
        embed = _game_embed(self.game, reveal=reveal)
        embed.color = color
        embed.add_field(
            name=result,
            value=f"Chips: **{self.ps.chips}** | Rounds left: **{self.ps.rounds_left - 1}**",
            inline=False,
        )
        try:
            await interaction.response.edit_message(embed=embed, view=self)
        except (discord.HTTPException, discord.InteractionResponded, OSError) as exc:
            logger.warning("Blackjack tournament: result edit failed: %s", exc)
        await self._advance(notify=True)

    def _claim_round(self) -> bool:
        """A timeout and a button can arrive before either updates Discord."""
        if self._closed:
            return False
        self._closed = True
        self.stop()
        key = (self.game.user_id, self.game.guild_id)
        if _active.get(key) is self.game:
            _active.pop(key)
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]
        return True

    async def _advance(self, *, notify: bool) -> None:
        self.ps.rounds_left -= 1
        if self.ps.chips > 0 and self.ps.rounds_left > 0:
            try:
                await _start_tourn_round(self.ps, self.channel, self.tourn, self.bot)
                return
            except (discord.HTTPException, OSError) as exc:
                logger.warning("Blackjack tournament: next deal failed: %s", exc)
                self.tourn.undelivered.add(self.ps.user_id)
        else:
            self.tourn.results[self.ps.user_id] = self.ps.chips
            if notify:
                try:
                    await self.channel.send(
                        f"✅ You finished the tournament with **{self.ps.chips}** chips!",
                    )
                except (discord.HTTPException, OSError) as exc:
                    logger.warning(
                        "Blackjack tournament: finish notice failed: %s", exc
                    )
        self.ps.done = True
        await _check_tourn_done(self.tourn, self.bot)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.game.user_id:
            await interaction.response.send_message("Not your game.", ephemeral=True)
            return False
        return not self._closed

    async def on_timeout(self):
        if not self._claim_round():
            return
        self.ps.chips = max(0, self.ps.chips - TOURN_BET_PER_ROUND)
        try:
            await self.message.edit(content="⏰ Timed out — hand forfeited.", view=self)
        except Exception:
            pass
        await self._advance(notify=False)

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item,  # type: ignore[type-arg]
    ) -> None:
        await _on_view_error(self, interaction, error, item)

    @discord.ui.button(label="Hit", style=discord.ButtonStyle.green, emoji="👊")
    async def hit(self, interaction: discord.Interaction, _: discord.ui.Button):
        self.game.hit()
        if _hand_value(self.game.player) > 21:
            await self._finish_round(
                interaction,
                "💥 Bust!",
                ERROR_COLOR,
                -TOURN_BET_PER_ROUND,
            )
            return
        await interaction.response.edit_message(embed=_game_embed(self.game), view=self)

    @discord.ui.button(label="Stand", style=discord.ButtonStyle.grey, emoji="✋")
    async def stand(self, interaction: discord.Interaction, _: discord.ui.Button):
        await self._resolve(interaction)

    async def _resolve(self, interaction: discord.Interaction):
        self.game.dealer_play()
        pv = _hand_value(self.game.player)
        dv = _hand_value(self.game.dealer)
        bet = TOURN_BET_PER_ROUND

        if _is_blackjack(self.game.player):
            await self._finish_round(
                interaction,
                "🎉 Blackjack!",
                ECONOMY_COLOR,
                int(bet * 1.5),
            )
        elif dv > 21:
            await self._finish_round(
                interaction,
                "🎉 Dealer busts!",
                SUCCESS_COLOR,
                bet,
            )
        elif pv > dv:
            await self._finish_round(interaction, "🎉 You win!", SUCCESS_COLOR, bet)
        elif pv == dv:
            await self._finish_round(interaction, "🤝 Push.", GAME_COLOR, 0)
        else:
            await self._finish_round(interaction, "😞 Dealer wins.", ERROR_COLOR, -bet)


async def _start_tourn_round(
    ps: _TournPlayerState,
    channel: discord.TextChannel,
    tourn: _BjTournament,
    bot: commands.Bot,
):
    game = _Game(
        ps.user_id,
        ps.guild_id,
        0,
        tournament_chips=ps.chips,
        channel_id=channel.id,
    )
    _active[(ps.user_id, ps.guild_id)] = game
    member = resources.resolve_member(channel.guild, ps.user_id)
    mention = member.mention if member else f"<@{ps.user_id}>"

    embed = _game_embed(
        game,
        title=f"🃏 Round {tourn.rounds - ps.rounds_left + 1}/{tourn.rounds}",
    )
    view = _TournBlackjackView(game, ps, channel, tourn, bot)
    try:
        view.message = await channel.send(content=mention, embed=embed, view=view)
    finally:
        if view.message is None:
            view.stop()
            key = (ps.user_id, ps.guild_id)
            if _active.get(key) is game:
                _active.pop(key)


async def _cancel_tournament(
    tourn: _BjTournament,
    announce,
    *,
    reason: str = "I could not make a channel for every player. Please check Manage Channels.",
) -> None:
    """Void the tournament and return held fees once."""
    if not tourn.claim_settlement():
        return
    refunded = 0
    if tourn.entry_fee:
        refunded = await game_wager_workflow.recover_escrow(
            BLACKJACK_TOURNAMENT_SUBSYSTEM,
            reason="tournament:cancelled",
            guild_id=tourn.guild_id,
        )
    await _release_tournament(tourn)
    if announce:
        fees = ""
        if tourn.entry_fee:
            fees = (
                f" Confirmed refunds: {refunded} of {len(tourn.players)}."
                if refunded <= len(tourn.players)
                else f" Confirmed refunds: {refunded}."
            )
        await announce.send(f"❌ Tournament cancelled — {reason}{fees}")


async def _check_tourn_done(tourn: _BjTournament, bot: commands.Bot):
    if not set(tourn.players).issubset(tourn.results.keys() | tourn.undelivered):
        return  # not all players finished

    # A missing hand is not a zero-chip finish. Do not spend a pot with
    # undelivered hands. In free play, rank only those who could finish.
    if tourn.undelivered and (tourn.entry_fee or not tourn.results):
        await _cancel_tournament(
            tourn,
            bot.get_channel(tourn.announce_id),
            reason="I could not deliver every required hand.",
        )
        return

    # Settle-once: two players finishing concurrently (or a timeout racing the
    # last hand) each reach here past the all-finished check; claim before any
    # await so exactly one caller runs the payout. The paid path is already
    # row-consumption idempotent, but the FREE-tournament reward leg has no
    # escrow rows to consume — this claim is its only double-pay guard.
    if not tourn.claim_settlement():
        return

    announce = bot.get_channel(tourn.announce_id)
    guild = bot.get_guild(tourn.guild_id)

    # Rank players
    ranking = sorted(tourn.results.items(), key=lambda x: x[1], reverse=True)
    lines = []
    medals = ["🥇", "🥈", "🥉"]
    for i, (uid, chips) in enumerate(ranking):
        icon = medals[i] if i < 3 else f"#{i + 1}"
        name = resources.member_display(guild, uid) if guild else f"<@{uid}>"
        lines.append(f"{icon} **{name}** — {chips} chips")

    winner_id = ranking[0][0] if ranking else None

    embed = discord.Embed(
        title="🏆 Blackjack Tournament Results",
        description="\n".join(lines),
        color=ECONOMY_COLOR,
    )
    # P0-1 — pay the winner the escrowed pot (the sum of the actual entry
    # rows) and release those rows in ONE idempotent transaction.  This
    # replaces the credit-then-separate-clear pair: a re-run finds no
    # rows and cannot double-pay, and recovery cannot refund an
    # already-settled tournament.
    result = await game_wager_workflow.payout_tournament(
        guild_id=tourn.guild_id,
        subsystem=BLACKJACK_TOURNAMENT_SUBSYSTEM,
        winner_id=winner_id,
        reason="blackjack:tournament_win",
        expected_players=set(tourn.players) if tourn.entry_fee else set(),
        free_reward=0 if tourn.entry_fee else 200,
        free_reason="blackjack:tournament_free_reward",
    )
    if result.paid:
        usage.committed(tourn.guild_id, "game.blackjack.tournament")
    if result.paid and tourn.entry_fee > 0:
        embed.add_field(
            name="Winner's payout",
            value=f"<@{winner_id}> receives **{result.amount}** 🪙",
            inline=False,
        )
    elif result.paid:
        embed.add_field(
            name="Winner's reward",
            value=f"<@{winner_id}> receives **{result.amount}** 🪙",
            inline=False,
        )

    else:
        embed.add_field(
            name="Payout",
            value="No new payout was confirmed. Please ask staff to check the result.",
        )
    # Settlement has returned. Even a failed results post must release
    # registration and the active marker so another game can start.
    try:
        if announce:
            await announce.send(embed=embed)  # type: ignore[union-attr]
    finally:
        await _release_tournament(tourn)


async def _release_tournament(tourn: _BjTournament) -> None:
    """A shared category can include channels that predate this tournament."""
    try:
        for channel in tourn.match_channels.values():
            await delete_later(channel, 0)
    finally:
        if _tournaments.get(tourn.guild_id) is tourn:
            del _tournaments[tourn.guild_id]
            await tournament_state_service.clear_active(tourn.guild_id)
