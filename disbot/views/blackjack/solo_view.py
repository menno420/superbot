"""Blackjack solo/PvP-hand view (S4.5).

``BlackjackView`` drives both solo blackjack (vs. dealer) and the
per-player half of a PvP match.  PvP coordination is done via an
``on_finish`` callback supplied by ``_start_pvp``.  Tournament rounds
use a separate view (``_TournBlackjackView``) because the chip / round
bookkeeping differs.

Solo end-of-hand UX: when a solo hand finishes (i.e. no PvP
``on_finish`` callback and no ``tournament_chips``), ``_finish`` swaps
the live ``BlackjackView`` for a fresh ``_BlackjackSoloResultView`` —
the same disabled hit/stand/double shells on row 0, plus enabled
``🔁 Play again`` / ``◀ Back to Blackjack`` on row 1.  Replacing
the view (instead of appending buttons and calling ``stop()`` on the
original) keeps the terminal-state buttons dispatchable: the original
view's stop unregisters its callbacks from discord.py, and any
buttons still bound to it would fail to respond. PvP and tournament
paths keep their original ``BlackjackView`` until ``stop()`` — they
never expose replay/back.
"""

from __future__ import annotations

import asyncio
import logging

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import economy_service, game_wager_workflow
from services.blackjack_engine import hand_value as _hand_value
from services.blackjack_engine import is_blackjack as _is_blackjack
from services.blackjack_persistence import _clear_solo_game, _save_game_state
from services.blackjack_state import (
    BLACKJACK_SOLO_STAKE_SUBSYSTEM,
    BLACKJACK_SOLO_STAKE_VERSION,
    FREE_WIN_COINS,
    _active,
    _Game,
)
from utils import db
from utils.ui_constants import ECONOMY_COLOR, ERROR_COLOR, GAME_COLOR, SUCCESS_COLOR
from views.base import LeavesNewScreensAlone
from views.base import handle_view_error as _on_view_error
from views.blackjack.embeds import _game_embed

logger = logging.getLogger("bot.views.blackjack")


async def settle_solo_hand(game: _Game, gain: int, reason: str) -> int:
    """Pay what a hand against the dealer gave; return the new balance.

    With a bet the stake was taken at the deal and comes back with the gain. Free
    play has no stake, only a small prize for a win.
    """
    if game.bet > 0:
        done = await game_wager_workflow.settle_solo(
            guild_id=game.guild_id,
            user_id=game.user_id,
            channel_id=game.channel_id or 0,
            subsystem=BLACKJACK_SOLO_STAKE_SUBSYSTEM,
            gain=gain,
            reason=reason,
        )
        if done.new_winner_balance is not None:
            return done.new_winner_balance
    elif gain > 0:
        return await economy_service.credit(
            game.guild_id,
            game.user_id,
            gain,
            reason=reason,
            actor_id=game.user_id,
        )
    return await db.get_coins(game.user_id, game.guild_id)


class BlackjackView(discord.ui.View):
    def __init__(self, game: _Game, on_finish=None):
        super().__init__(timeout=120)
        self.game = game
        self.on_finish = on_finish  # async callback(game, outcome_value)
        self.message: discord.Message | None = None
        self._over = False  # set before anything waits: a hand ends once
        self.double_btn.disabled = not self._can_double()

    def _can_double(self) -> bool:
        """Only the opening two cards of a paid solo hand can be doubled."""
        return (
            self.on_finish is None
            and self.game.tournament_chips is None
            and self.game.bet > 0
            and not self.game.doubled
            and len(self.game.player) == 2
        )

    def _ends_now(self) -> bool:
        """True for the first press that ends the hand, False for every later one."""
        if self._over:
            return False
        self._over = True
        return True

    def _release_seat(self) -> None:
        """Free this hand's seat only; a later game keeps its own."""
        key = (self.game.user_id, self.game.guild_id)
        if _active.get(key) is self.game:
            _active.pop(key)

    async def abort_unshown_deal(self) -> None:
        """Release only this undelivered solo hand, never a later deal."""
        game = self.game
        key = (game.user_id, game.guild_id)
        if _active.get(key) is not game or not self._ends_now():
            return
        self.stop()
        try:
            if game.bet:
                await settle_solo_hand(game, 0, "blackjack:undelivered_refund")
        finally:
            if _active.get(key) is game:
                _active.pop(key)

    async def _finish(
        self,
        interaction: discord.Interaction | None,
        result: str,
        color: discord.Color,
        coin_delta: int,
        hand_value: int,
    ):
        if interaction is not None and not await safe_defer(interaction):
            # Discord did not take our answer; the hand still ends and pays.
            interaction = None
        self._release_seat()
        await _clear_solo_game(self.game)  # PR G2 — game ended naturally
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]

        embed = _game_embed(self.game, reveal=True)
        embed.color = color

        if self.on_finish is not None:
            # A duel: the pot is paid once, by ``_resolve_pvp``, not per hand.
            bust = hand_value < 0
            embed.add_field(
                name="💥 Bust!" if bust else f"✋ You stay at {hand_value}",
                value="The result comes when both players are done.",
                inline=False,
            )
        elif self.game.tournament_chips is None:
            await settle_solo_hand(
                self.game,
                coin_delta,
                "blackjack:solo_win" if coin_delta > 0 else "blackjack:solo_push",
            )
            delta_str = f"+{coin_delta}" if coin_delta >= 0 else str(coin_delta)
            embed.add_field(
                name=result,
                value=f"{delta_str} 🪙",
                inline=False,
            )
        else:
            embed.add_field(name=result, value="​", inline=False)

        # Solo-only: hand the message off to a fresh result view so the
        # Play again / Back buttons remain dispatchable. Calling
        # self.stop() on a view that still exposes enabled buttons
        # un-registers it from discord.py's dispatch table — those
        # buttons would then surface "interaction failed" on click.
        if self.game.tournament_chips is None and self.on_finish is None:
            result_view = _BlackjackSoloResultView(
                self.game.user_id,
                self.game.guild_id,
                self.game.bet,
                self.game,
            )
            result_view.message = self.message
            await self._show(interaction, embed, result_view)
            if interaction is not None:
                result_view.message = interaction.message
        else:
            await self._show(interaction, embed, self)

        self.stop()

        if self.on_finish:
            await self.on_finish(self.game, hand_value)

    async def _show(
        self,
        interaction: discord.Interaction | None,
        embed: discord.Embed,
        view: discord.ui.View,
    ) -> None:
        """Change the message, also when the time ran out and nobody pressed."""
        if interaction is not None:
            await safe_edit(interaction, embed=embed, view=view)
        elif self.message is not None:
            try:
                await self.message.edit(embed=embed, view=view)
            except discord.HTTPException:
                logger.info("blackjack: the message of a finished hand is gone")

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.game.user_id:
            await interaction.response.send_message(
                "This isn't your hand.",
                ephemeral=True,
            )
            return False
        return True

    async def on_timeout(self):
        if not self._ends_now():
            return
        if self.on_finish is None:
            # You stand with what you have. Walking away from a bad hand used to
            # be free, and a good one should not be lost to a slow phone.
            await self._stand(None, "⏰ Time is up, so you stand. ")
            return
        self._release_seat()
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]
        try:
            await self.message.edit(content="Game timed out.", view=self)
        except Exception:
            pass
        await self.on_finish(self.game, -1)  # treat as bust on timeout

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item,  # type: ignore[type-arg]
    ) -> None:
        await _on_view_error(self, interaction, error, item)

    @discord.ui.button(label="Hit", style=discord.ButtonStyle.green, emoji="👊")
    async def hit_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        # Defer up front — _save_game_state below races the 3 s
        # interaction token once the I/O completes.
        if not await safe_defer(interaction):
            return
        if self._over:
            return
        self.game.hit()
        pv = _hand_value(self.game.player)
        if pv > 21:
            self._ends_now()
            effective = self.game.bet * 2 if self.game.doubled else self.game.bet
            await self._finish(
                interaction,
                "💥 Bust — you lose!",
                ERROR_COLOR,
                -effective if effective else 0,
                -1,
            )
            return
        # PR G2/G3 — persist post-hit state.  Solo writes to
        # blackjack_solo; PvP writes the whole match to blackjack_pvp.
        # ``cog_load`` will clear either kind on next restart.
        self.double_btn.disabled = True
        await _save_game_state(self.game)
        if self._over:
            return
        await safe_edit(interaction, embed=_game_embed(self.game), view=self)

    @discord.ui.button(label="Stand", style=discord.ButtonStyle.grey, emoji="✋")
    async def stand_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        await self._resolve(interaction)

    @discord.ui.button(
        label="Double Down",
        style=discord.ButtonStyle.blurple,
        emoji="✌️",
    )
    async def double_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        if self._over:
            return
        # A click can already be in flight while Hit is saving its third card.
        if not self._can_double():
            await safe_followup(
                interaction,
                "Double Down is only for the first two cards in a paid solo game.",
                ephemeral=True,
            )
            return
        if not self._ends_now():
            return
        try:
            await game_wager_workflow.raise_stake(
                guild_id=self.game.guild_id,
                user_id=self.game.user_id,
                channel_id=self.game.channel_id or 0,
                subsystem=BLACKJACK_SOLO_STAKE_SUBSYSTEM,
                version=BLACKJACK_SOLO_STAKE_VERSION,
                extra=self.game.bet,
                reason="blackjack:solo_double",
            )
        except Exception as exc:
            self._over = False
            if not isinstance(exc, economy_service.InsufficientFundsError):
                raise
            bal = await db.get_coins(self.game.user_id, self.game.guild_id)
            await safe_followup(
                interaction,
                f"❌ Doubling costs another {self.game.bet} 🪙 (you have {bal}).",
                ephemeral=True,
            )
            return
        self.game.hit()
        self.game.doubled = True
        if _hand_value(self.game.player) > 21:
            await self._finish(
                interaction,
                "💥 Bust — you lose!",
                ERROR_COLOR,
                -(self.game.bet * 2),
                -1,
            )
            return
        # PR G2/G3 — persist post-double state.  ``_resolve`` will
        # finish synchronously and clear, but if the bot crashes
        # mid-resolve the saved state survives and ``cog_load`` will
        # discard it.
        await _save_game_state(self.game)
        await self._stand(interaction)

    async def _resolve(self, interaction: discord.Interaction):
        if self._ends_now():
            await self._stand(interaction)

    async def _stand(
        self,
        interaction: discord.Interaction | None,
        why: str = "",
    ) -> None:
        self.game.dealer_play()
        pv = _hand_value(self.game.player)
        dv = _hand_value(self.game.dealer)
        effective = self.game.bet * 2 if self.game.doubled else self.game.bet

        if _is_blackjack(self.game.player):
            payout = int(effective * 1.5) if effective else FREE_WIN_COINS
            await self._finish(
                interaction, why + "🎉 Blackjack!", ECONOMY_COLOR, payout, pv
            )
        elif dv > 21:
            payout = effective if effective else FREE_WIN_COINS
            await self._finish(
                interaction,
                why + "🎉 Dealer busts, you win!",
                SUCCESS_COLOR,
                payout,
                pv,
            )
        elif pv > dv:
            payout = effective if effective else FREE_WIN_COINS
            await self._finish(
                interaction, why + "🎉 You win!", SUCCESS_COLOR, payout, pv
            )
        elif pv == dv:
            await self._finish(interaction, why + "🤝 A tie.", GAME_COLOR, 0, pv)
        else:
            loss = -effective if effective else 0
            await self._finish(
                interaction, why + "😞 Dealer wins.", ERROR_COLOR, loss, pv
            )


class _BlackjackSoloResultView(LeavesNewScreensAlone, discord.ui.View):
    """Terminal-state view shown after a solo blackjack hand resolves.

    Replaces the live ``BlackjackView`` once ``_finish`` settles so that
    Play again / Back buttons stay independently dispatchable. The
    previous design appended these buttons to the still-attached
    ``BlackjackView`` and called ``self.stop()`` — which removes the
    view from discord.py's component dispatch table and leaves the
    visible buttons unable to respond (Discord then renders
    "interaction failed" after the 3 s response window).
    """

    def __init__(
        self,
        user_id: int,
        guild_id: int,
        bet: int,
        game: _Game | None,
    ) -> None:
        super().__init__(timeout=120)
        self.user_id = user_id
        self.guild_id = guild_id
        self.bet = bet
        self.game = game
        self.message: discord.Message | None = None

        for label, emoji, style in (
            ("Hit", "👊", discord.ButtonStyle.green),
            ("Stand", "✋", discord.ButtonStyle.grey),
            ("Double Down", "✌️", discord.ButtonStyle.blurple),
        ):
            self.add_item(
                discord.ui.Button(
                    label=label,
                    emoji=emoji,
                    style=style,
                    disabled=True,
                    row=0,
                ),
            )

        replay_btn = discord.ui.Button(  # type: ignore[var-annotated]
            label="🔁 Play again",
            style=discord.ButtonStyle.success,
            custom_id="blackjack:solo:replay",
            row=1,
        )
        replay_btn.callback = self._replay  # type: ignore[method-assign]
        self.add_item(replay_btn)

        # Late import: blackjack_panel imports BlackjackView indirectly
        # via the actions helpers, so importing it at module level
        # would create a cycle.
        from views.games.blackjack_panel import _make_blackjack_back_button

        back_btn = _make_blackjack_back_button()
        back_btn.row = 1
        self.add_item(back_btn)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "This isn't your hand.",
                ephemeral=True,
            )
            return False
        return True

    async def on_timeout(self) -> None:
        if self.message is None or self.lost_message(self.message):
            return
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]
        try:
            await self.message.edit(view=self)
        except Exception:
            pass

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item,  # type: ignore[type-arg]
    ) -> None:
        await _on_view_error(self, interaction, error, item)

    async def _replay(self, interaction: discord.Interaction) -> None:
        """Re-enter ``start_solo_blackjack`` with the same user/guild/bet.

        Delegates to the canonical solo entry point so the active-game
        map (``_active``), persistence, and natural-blackjack auto-payout
        behave identically to a fresh ``!blackjack`` invocation. Balance
        is checked inside ``start_solo_blackjack``; insufficient balance
        surfaces as an ephemeral nudge here.
        """
        if not await safe_defer(interaction):
            return

        # Late imports — actions imports BlackjackView at module level.
        from cogs.blackjack.actions import (
            commit_solo_blackjack,
            start_solo_blackjack,
        )

        user = interaction.user
        guild = interaction.guild
        if guild is None:
            await safe_followup(
                interaction,
                "❌ Replay isn't available in DMs.",
                ephemeral=True,
            )
            return

        result = await start_solo_blackjack(
            user,
            guild,
            interaction.channel,  # type: ignore[arg-type]
            self.bet,
        )
        if result.ephemeral_message is not None:
            await safe_followup(
                interaction,
                result.ephemeral_message,
                ephemeral=True,
            )
            return

        # Natural blackjack auto-payout path: short-circuits with an
        # embed but no playable view. Render the result and stop here.
        if result.view is None:
            await safe_edit(interaction, embed=result.embed, view=None)
            return

        try:
            shown = await safe_edit(interaction, embed=result.embed, view=result.view)
        except (Exception, asyncio.CancelledError):
            await result.view.abort_unshown_deal()
            raise
        if not shown:
            await result.view.abort_unshown_deal()
            return
        await commit_solo_blackjack(result.view, interaction.message)  # type: ignore[arg-type]
