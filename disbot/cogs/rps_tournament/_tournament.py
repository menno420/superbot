"""One Rock Paper Scissors tournament of one server, from sign-up to payout.

The cog keeps one of these per server. Every way it can stop goes through
:meth:`RpsTournament._win` (the pot is paid) or :meth:`RpsTournament.cancel`
(everybody gets their entry fee back), and every wait has an end: sign-up closes by
itself, and a player who does not move in time loses the match.
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Callable
from dataclasses import dataclass, field

import discord
from aiohttp import ClientError

from cogs.rps_tournament._helpers import (
    add_player_to_db,
    create_match_channel,
    update_player_stats,
)
from cogs.rps_tournament._persistence import (
    RPS_TOURNAMENT_SUBSYSTEM,
    RPS_TOURNAMENT_VERSION,
)
from core.runtime import resources, tasks, usage
from services import economy_service, game_wager_workflow, tournament_state_service
from utils.channels import delete_later
from utils.rps_rules import (
    determine_winner,
    label,
    normalize_move,
    tell,
    variation,
)
from utils.terminal_guard import SettleOnceMixin
from utils.ui_constants import INFO_COLOR
from views.rps import RpsMatchView, _RpsRegistrationView
from views.rps._helpers import PendingMatch

logger = logging.getLogger("bot.cogs.rps_tournament")

MIN_PLAYERS = 2
REGISTRATION_SECONDS = 600
MOVE_SECONDS = 300
FREE_REWARD = 100
JOIN_EMOJI = "✅"

SIGN_UP, PLAYING, OVER = "sign_up", "playing", "over"


@dataclass
class Match:
    """Two players in their own channel; they choose with a button, in private."""

    tournament: RpsTournament
    players: tuple[discord.Member, discord.Member]
    channel: discord.TextChannel
    moves: dict[int, str] = field(default_factory=dict)
    wins: dict[int, int] = field(default_factory=dict)
    clock: asyncio.Task | None = None
    # Both players count as playing here until the match is forgotten.
    seats: PendingMatch | None = None

    def other(self, player: discord.Member) -> discord.Member:
        first, second = self.players
        return second if player.id == first.id else first

    @property
    def mode(self) -> str:
        return self.tournament.mode

    def refusal(self, user_id: int) -> str | None:
        """Why this member cannot choose now, or ``None``."""
        if self.tournament.matches.get(self.channel.id) is not self:
            return "This match is over."
        if user_id not in {p.id for p in self.players}:
            return "You don't play in this match."
        if user_id in self.moves:
            return "You have already chosen. Wait for the other player."
        return None

    async def record_choice(self, user_id: int, move: str) -> str | None:
        """Take a choice; the round is played when both are there."""
        refused = self.refusal(user_id)
        if refused:
            return refused
        self.moves[user_id] = move
        await self.tournament.chosen(self, user_id)
        return None


class RpsTournament(SettleOnceMixin):
    """The state and the course of one tournament."""

    def __init__(
        self,
        guild: discord.Guild,
        channel: discord.abc.Messageable,
        *,
        mode: str,
        best_of: int,
        entry_fee: int = 0,
        role: discord.Role | None = None,
        on_over: Callable[[RpsTournament], None],
    ) -> None:
        self.guild = guild
        self.channel = channel
        self.mode = mode
        self.best_of = best_of
        self.entry_fee = entry_fee
        self.role = role
        self.stage = SIGN_UP
        self.players: dict[int, discord.Member] = {}
        self.waiting: list[discord.Member] = []  # through to the next round
        self.matches: dict[int, Match] = {}  # by channel
        self.message: discord.Message | None = None
        self._on_over = on_over
        self._pairing = False
        self._joining = asyncio.Lock()
        self._sign_up_clock: asyncio.Task | None = None

    # ------------------------------------------------------------- sign-up

    async def open(self) -> None:
        """Post the sign-up message and start its clock."""
        embed = discord.Embed(
            title="🎮 Rock Paper Scissors Tournament",
            description=(
                f"Click **Join** or react {JOIN_EMOJI} to sign up!\n"
                f"It starts in {REGISTRATION_SECONDS // 60} minutes, with "
                f"{MIN_PLAYERS} players or more."
            ),
            color=INFO_COLOR,
        )
        fee = f"**{self.entry_fee}** 🪙" if self.entry_fee else "Free"
        embed.add_field(name="Entry fee", value=fee)
        embed.add_field(name="Variation", value=variation(self.mode).title)
        embed.add_field(name="Matches", value=f"Best of {self.best_of}")
        if self.role is not None:
            embed.add_field(name="Attention", value=self.role.mention, inline=False)
        try:
            self.message = await self.channel.send(
                embed=embed,
                view=_RpsRegistrationView(self),
            )
        except (discord.HTTPException, OSError, ClientError):
            await self.cancel("I could not post the sign-up.")
            return
        self._sign_up_clock = tasks.spawn(
            f"rps:countdown:{self.guild.id}", self._count_down()
        )
        try:
            await self.message.add_reaction(JOIN_EMOJI)
        except (discord.HTTPException, OSError, ClientError):
            logger.debug("rps: no reaction on the sign-up", exc_info=True)

    async def _count_down(self) -> None:
        await asyncio.sleep(REGISTRATION_SECONDS / 2)
        who = f"{self.role.mention}, sign-up" if self.role else "Sign-up"
        await self._say(
            f"⏰ {who} for the Rock Paper Scissors tournament is still open for "
            f"{REGISTRATION_SECONDS // 120} minutes.",
            allowed_mentions=discord.AllowedMentions(
                everyone=False, users=False, roles=[self.role] if self.role else False
            ),
        )
        await asyncio.sleep(REGISTRATION_SECONDS / 2)
        await self.begin()

    async def join(self, user: discord.Member) -> tuple[bool, str]:
        """Sign ``user`` up and take the fee: whether it worked, and what to say."""
        async with self._joining:  # a click and a reaction at the same time
            if self.stage != SIGN_UP:
                return False, "Registration is no longer open."
            if user.id in self.players:
                return False, "You're already registered!"
            if self.entry_fee > 0:
                try:
                    await game_wager_workflow.enter_tournament(
                        guild_id=self.guild.id,
                        user_id=user.id,
                        channel_id=0,  # the whole server, not one channel
                        subsystem=RPS_TOURNAMENT_SUBSYSTEM,
                        version=RPS_TOURNAMENT_VERSION,
                        fee=self.entry_fee,
                        reason="rps:entry_fee",
                    )
                except game_wager_workflow.WagerAlreadyOpenError:
                    return (
                        False,
                        "An earlier entry fee is still held. Please ask staff to check it.",
                    )
                except economy_service.InsufficientFundsError:
                    return False, f"❌ You need **{self.entry_fee}** 🪙 to enter."
            self.players[user.id] = user
        await add_player_to_db(user, self.guild.id)
        return True, f"✅ Registered! (Players so far: {len(self.players)})"

    # ------------------------------------------------------------- rounds

    async def begin(self, mode: str | None = None, best_of: int | None = None) -> None:
        """Close the sign-up and play, or give the fees back with too few players."""
        async with self._joining:
            if self.stage != SIGN_UP:
                return
            self.stage = PLAYING
        tasks.cancel_other(self._sign_up_clock)
        self.mode, self.best_of = mode or self.mode, best_of or self.best_of
        if self.message is not None:
            try:
                await self.message.edit(view=None)
            except (discord.HTTPException, OSError, ClientError):
                logger.debug("rps: sign-up message not closed", exc_info=True)
        if len(self.players) < MIN_PLAYERS:
            await self.cancel(
                f"It needs {MIN_PLAYERS} players, and {len(self.players)} signed up."
            )
            return
        self.waiting = list(self.players.values())
        random.shuffle(self.waiting)
        await self._say(
            f"🎮 The tournament starts with {len(self.players)} players: "
            f"{variation(self.mode).title}, best of {self.best_of}."
        )
        await self._start_round()

    async def _start_round(self) -> None:
        # A quick pair can be done before the last channel exists: nobody may
        # look at who is left until every pair is made.
        self._pairing = True
        waiting, self.waiting = self.waiting, []
        players = [p for p in waiting if resources.resolve_member(self.guild, p.id)]
        if not players:
            await self.cancel("Nobody is left to play.")
            return
        if len(players) % 2:
            lucky = players.pop()
            self.waiting.append(lucky)
            await self._say(
                f"{lucky.display_name} has no opponent and goes to the next round."
            )
        try:
            while players:
                if not await self.pair(players.pop(), players.pop()):
                    await self.cancel("I could not make a channel for a match.")
                    return
        finally:
            self._pairing = False
        await self._go_on()

    async def pair(self, first: discord.Member, second: discord.Member) -> bool:
        """Open a match between two players. ``False``: no channel could be made."""
        channel = await create_match_channel(self.guild, first, second)
        if channel is None:
            return False
        if self.stage != PLAYING:
            tasks.spawn(f"rps:delete:{channel.id}", delete_later(channel, 0))
            return False
        match = Match(self, (first, second), channel)
        match.seats = PendingMatch(self.guild.id, channel.id, first.id, second.id)
        match.seats.acquire()  # a new channel: nobody can be playing in it yet
        self.matches[channel.id] = match
        self._wind(match)
        await self._say(
            f"{first.mention} vs {second.mention}\n"
            f"**{variation(self.mode).title}**, best of {self.best_of}: "
            f"{', '.join(label(m) for m in variation(self.mode).moves)}.\n"
            "Press the button; your opponent does not see what you choose. "
            f"Who does not choose within {MOVE_SECONDS // 60} minutes loses the match.",
            channel,
            view=RpsMatchView(match, MOVE_SECONDS),
        )
        return True

    async def pair_waiting(self, first: discord.Member, second: discord.Member) -> str:
        """An admin puts two players who are waiting together now."""
        ids = {m.id for m in self.waiting}
        if self.stage != PLAYING or self._pairing or first.id == second.id:
            return "That is not possible right now."
        if first.id not in ids or second.id not in ids:
            return "Both players must be in the tournament and waiting for a match."
        self.waiting = [m for m in self.waiting if m.id not in (first.id, second.id)]
        if await self.pair(first, second):
            return f"⚔️ {first.display_name} and {second.display_name} play now."
        self.waiting += [first, second]
        return "I could not make a channel for that match."

    # ------------------------------------------------------------- a match

    def _wind(self, match: Match) -> None:
        """Start the clock for the next move."""
        tasks.cancel_other(match.clock)
        match.clock = tasks.spawn(f"rps:match:{match.channel.id}", self._run_out(match))

    async def _run_out(self, match: Match) -> None:
        await asyncio.sleep(MOVE_SECONDS)
        moved = [p for p in match.players if p.id in match.moves]
        winner = moved[0] if len(moved) == 1 else random.choice(match.players)
        slow = match.other(winner)
        why = (
            f"⏳ {slow.display_name} did not move in time."
            if moved
            else "⏳ Nobody moved in time, so the dice decided."
        )
        await self._end_match(match, winner, why)

    async def play(self, message: discord.Message) -> bool:
        """A message in a match channel. ``True`` when it was in one of ours.

        A typed choice does not count: the opponent would read it.
        """
        match = self.matches.get(message.channel.id)
        if match is None:
            return False
        if message.author.id in {p.id for p in match.players} and normalize_move(
            message.content, self.mode
        ):
            await self._say(
                f"{message.author.mention}, everybody can read that, so it does not "
                "count. Press **Make your choice** instead.",
                match.channel,
                view=RpsMatchView(match, MOVE_SECONDS),
            )
        return True

    async def chosen(self, match: Match, user_id: int) -> None:
        """Go on after a choice: wait for the other player, or play the round."""
        if len(match.moves) == 2:
            await self._resolve(match)
            return
        player = next(p for p in match.players if p.id == user_id)
        await self._say(
            f"✅ {player.display_name} has chosen. "
            f"{match.other(player).mention}, your turn!",
            match.channel,
        )

    async def _resolve(self, match: Match) -> None:
        first, second = match.players
        move1, move2 = match.moves[first.id], match.moves[second.id]
        match.moves = {}  # before the first await: nobody plays this round twice
        result = determine_winner(move1, move2, self.mode)
        if result == 0:
            self._wind(match)
            for player in match.players:
                update_player_stats(player, "tie")
            await self._say(
                f"{tell(move1, move2, self.mode)}: a tie! Choose again.",
                match.channel,
                view=RpsMatchView(match, MOVE_SECONDS),
            )
            return
        winner = first if result == 1 else second
        update_player_stats(winner, "win")
        update_player_stats(match.other(winner), "loss")
        match.wins[winner.id] = match.wins.get(winner.id, 0) + 1
        told = (
            f"{first.display_name}: {label(move1)}. "
            f"{second.display_name}: {label(move2)}.\n"
            f"**{tell(move1, move2, self.mode)}**, so "
            f"{winner.mention} wins this round! "
            f"({match.wins.get(first.id, 0)}-{match.wins.get(second.id, 0)})"
        )
        if match.wins[winner.id] > self.best_of // 2:
            await self._end_match(match, winner, told)
            return
        self._wind(match)
        await self._say(
            f"{told}\nNext round!",
            match.channel,
            view=RpsMatchView(match, MOVE_SECONDS),
        )

    async def _end_match(self, match: Match, winner: discord.Member, why: str) -> None:
        if self.matches.pop(match.channel.id, None) is None:
            return
        if match.seats is not None:
            match.seats.release()
        tasks.cancel_other(match.clock)
        self.waiting.append(winner)
        await self._say(f"{why}\n🏅 {winner.mention} wins the match!", match.channel)
        tasks.spawn(f"rps:delete:{match.channel.id}", delete_later(match.channel))
        await self._say(
            f"🏅 {winner.display_name} beat {match.other(winner).display_name}."
        )
        await self._go_on()

    async def _go_on(self) -> None:
        """The next round or the end, once every match of this round is done."""
        if self.stage != PLAYING or self._pairing or self.matches:
            return
        if len(self.waiting) == 1:
            await self._win(self.waiting[0])
        elif self.waiting:
            await self._start_round()

    # ------------------------------------------------------------- the end

    async def _win(self, winner: discord.Member) -> None:
        if not self.claim_settlement():
            return
        try:
            result = await game_wager_workflow.payout_tournament(
                guild_id=self.guild.id,
                subsystem=RPS_TOURNAMENT_SUBSYSTEM,
                winner_id=winner.id,
                reason="rps:tournament_win",
                expected_players=set(self.players) if self.entry_fee else set(),
                free_reward=0 if self.entry_fee else FREE_REWARD,
                free_reason="rps:tournament_free_reward",
            )
        except Exception:  # noqa: BLE001 — the pot is still held: give it back
            logger.exception("rps: payout failed in guild %s", self.guild.id)
            await self.cancel("The prize could not be paid.")
            return
        lines = [f"🏆 **{winner.display_name}** has won the RPS Tournament! 🏆"]
        if result.paid:
            usage.committed(self.guild.id, "game.rps.tournament")
        if result.paid and self.entry_fee > 0:
            lines.append(f"💰 Prize: **{result.amount}** 🪙")
        elif result.paid:
            lines.append(f"🎁 Free tournament reward: **{result.amount}** 🪙")
        else:
            lines.append(
                "No new payout was confirmed. Please ask staff to check the result."
            )
        await self._close()
        await self._say("\n".join(lines))

    async def cancel(self, reason: str) -> None:
        """Stop, and give everybody their entry fee back."""
        # Keep the guild slot until the refund scan is done. Otherwise it
        # could consume fees from a replacement tournament in the same guild.
        async with self._joining:
            if self.stage == OVER:
                return
            self.stage = OVER
        back = 0
        try:
            if self.entry_fee:
                back = await game_wager_workflow.recover_escrow(
                    RPS_TOURNAMENT_SUBSYSTEM,
                    reason="rps_tournament:cancelled",
                    guild_id=self.guild.id,
                )
        finally:
            await self._close()
        paid = ""
        if self.entry_fee and self.players:
            paid = (
                " Everybody got their entry fee back."
                if back == len(self.players)
                else f" Confirmed refunds: {back}. Please ask staff about any missing fee."
            )
        await self._say(f"❌ The RPS tournament is cancelled. {reason}{paid}")

    async def _close(self) -> None:
        self.stage = OVER
        self.drop()
        for match in self.matches.values():
            tasks.spawn(
                f"rps:delete:{match.channel.id}", delete_later(match.channel, 0)
            )
        self.matches.clear()
        self._on_over(self)
        await tournament_state_service.clear_active(self.guild.id)

    def drop(self) -> None:
        """Stop every clock (also when the bot left the server)."""
        self.stage = OVER
        tasks.cancel_other(self._sign_up_clock)
        for match in self.matches.values():
            tasks.cancel_other(match.clock)

    async def _say(
        self,
        text: str,
        channel: discord.abc.Messageable | None = None,
        **kwargs,
    ) -> None:
        """A message that cannot be sent must not stop the tournament."""
        try:
            await (channel or self.channel).send(text, **kwargs)
        except (discord.HTTPException, OSError, ClientError):
            logger.warning("rps: message not sent", exc_info=True)


__all__ = ["OVER", "PLAYING", "SIGN_UP", "Match", "RpsTournament"]
