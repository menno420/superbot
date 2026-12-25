"""One round against the bot, in any variation.

A press on a choice decides the round: the bet is not held before it, the press checks
that the coins are still there, and then a win credits and a loss debits.

After that the message gets a new view, ``_RpsSoloResultView``: the old one is stopped,
and buttons on a stopped view no longer answer.
"""

from __future__ import annotations

import random

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import economy_service
from utils import db as global_db
from utils.rps_rules import (
    DEFAULT_VARIATION,
    determine_winner,
    label,
    tell,
    variation,
)
from utils.ui_constants import ERROR_COLOR, GAME_COLOR, SUCCESS_COLOR
from views.rps._helpers import _FREE_WIN
from views.rps.move_picker import add_move_buttons


class _RpsView(discord.ui.View):
    def __init__(
        self,
        user: discord.Member,
        guild_id: int,
        bet: int,
        mode: str = DEFAULT_VARIATION,
    ):
        super().__init__(timeout=60)
        self.mode = mode
        add_move_buttons(self, mode, self._play)
        self.user = user
        self.guild_id = guild_id
        self.bet = bet
        self.message: discord.Message | None = None
        self._over = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message(
                "This game isn't yours.",
                ephemeral=True,
            )
            return False
        return True

    async def _play(self, interaction: discord.Interaction, player_move: str):
        # Defer up front — the economy write below races the 3 s
        # interaction token under load.
        if self._over:
            return
        self._over = True  # before anything waits: a second press plays nothing
        if not await safe_defer(interaction):
            self._over = False
            return
        if self.bet > 0:
            bal = await global_db.get_coins(self.user.id, self.guild_id)
            if bal < self.bet:
                self._over = False
                await safe_followup(
                    interaction,
                    f"❌ You need **{self.bet}** 🪙 for this bet (you have **{bal}**).",
                    ephemeral=True,
                )
                return

        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]

        bot_move = random.choice(variation(self.mode).moves)
        winner = determine_winner(player_move, bot_move, self.mode)

        if winner == 0:
            result = "🤝 Tie!"
            coin_delta = 0
            color = GAME_COLOR
        elif winner == 1:
            payout = self.bet if self.bet else _FREE_WIN
            result = f"🎉 You win! +{payout} 🪙"
            coin_delta = payout
            color = SUCCESS_COLOR
        else:
            loss = -self.bet if self.bet else 0
            result = f"😞 Bot wins. {loss} 🪙" if self.bet else "😞 Bot wins."
            coin_delta = loss
            color = ERROR_COLOR

        # Single-player RPS: bet was not pre-deducted, outcome is applied
        # directly. Positive coin_delta = win (credit), negative = loss (debit
        # with overdraft to preserve the original floor-at-zero behaviour).
        if coin_delta > 0:
            new_bal = await economy_service.credit(
                self.guild_id,
                self.user.id,
                coin_delta,
                reason="rps:solo_win",
                actor_id=self.user.id,
            )
        elif coin_delta < 0:
            new_bal = await economy_service.debit(
                self.guild_id,
                self.user.id,
                -coin_delta,
                reason="rps:solo_loss",
                actor_id=self.user.id,
                allow_overdraft=True,
            )
        else:
            new_bal = await global_db.get_coins(self.user.id, self.guild_id)
        embed = discord.Embed(
            title=f"✂️ Rock Paper Scissors: {variation(self.mode).name}",
            description=(
                f"You: **{label(player_move)}**  vs  Bot: **{label(bot_move)}**\n"
                f"{tell(player_move, bot_move, self.mode)}.\n\n"
                f"{result}\n"
                f"Balance: **{new_bal}** 🪙"
            ),
            color=color,
        )

        result_view = _RpsSoloResultView(self.user, self.guild_id, self.bet, self.mode)
        await safe_edit(interaction, embed=embed, view=result_view)
        result_view.message = interaction.message
        self.stop()

    async def on_timeout(self):
        if self.message is None:
            return
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]
        try:
            await self.message.edit(content="Game timed out.", view=self)
        except Exception:
            pass


class _RpsSoloResultView(discord.ui.View):
    """Terminal-state view shown after a solo RPS round resolves.

    Replaces the live ``_RpsView`` once ``_play`` settles so that Play
    again / Back stay independently dispatchable. The previous design
    appended these buttons to the still-attached ``_RpsView`` and
    called ``self.stop()`` on it — which removes the view from
    discord.py's component dispatch table and leaves the visible
    buttons unable to respond (Discord renders "interaction failed").
    """

    def __init__(
        self,
        user: discord.Member,
        guild_id: int,
        bet: int,
        mode: str = DEFAULT_VARIATION,
    ) -> None:
        super().__init__(timeout=180)
        self.mode = mode
        self.user = user
        self.guild_id = guild_id
        self.bet = bet
        self.message: discord.Message | None = None

        replay_btn = discord.ui.Button(  # type: ignore[var-annotated]
            label="🔁 Play again",
            style=discord.ButtonStyle.success,
            custom_id="rps:solo:replay",
        )
        replay_btn.callback = self._replay  # type: ignore[method-assign]
        self.add_item(replay_btn)

        # Late import: rps_panel imports _RpsView, so a module-level
        # import would create a cycle.
        from views.games.rps_panel import _make_rps_back_button

        back_btn = _make_rps_back_button(mode=mode)
        back_btn.row = 0
        self.add_item(back_btn)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message(
                "This game isn't yours.",
                ephemeral=True,
            )
            return False
        return True

    async def on_timeout(self) -> None:
        if self.message is None:
            return
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]
        try:
            await self.message.edit(view=self)
        except Exception:
            pass

    async def _replay(self, interaction: discord.Interaction) -> None:
        """Spawn a fresh ``_RpsView`` with the same user/guild/bet.

        Mirrors the canonical RPS solo start shape used by
        ``cogs.rps_tournament._quickplay`` and
        ``views.games.rps_panel`` — balance check when ``bet > 0``
        then construct ``_RpsView(user, guild_id, bet)``. No public
        ``start_solo_rps`` exists; this construction *is* the
        canonical entry surface (helper-policy: single caller).
        """
        if not await safe_defer(interaction):
            return

        if self.bet > 0:
            bal = await global_db.get_coins(self.user.id, self.guild_id)
            if bal < self.bet:
                await safe_followup(
                    interaction,
                    (
                        f"❌ Need **{self.bet}** 🪙 to replay at the same bet "
                        f"(you have **{bal}**). Use **↩ Back to RPS** to pick "
                        "a new bet or play free."
                    ),
                    ephemeral=True,
                )
                return

        from views.games.rps_panel import build_rps_solo_embed

        new_view = _RpsView(self.user, self.guild_id, self.bet, self.mode)
        await safe_edit(
            interaction,
            embed=build_rps_solo_embed(self.bet, self.mode),
            view=new_view,
        )
        new_view.message = interaction.message
