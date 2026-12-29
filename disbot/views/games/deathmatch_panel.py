"""Deathmatch hub panel: fight the bot, an endless run, or challenge a member.

A duel against the bot is only for fun: it writes nothing (no leaderboard, no XP,
no gear wear), so nobody can farm it.
"""

from __future__ import annotations

import logging
import random
from typing import TYPE_CHECKING

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit
from services import character_service, command_reach
from services.fights import minds
from services.fights.duel import Duel, DuelError, Duelist
from utils.characters import CHARACTERS
from utils.terminal_guard import SettleOnceMixin
from utils.ui_constants import GAME_COLOR
from views.base import HubView
from views.games.common import BackToPanelButton
from views.games.fight_screen import (
    add_moves,
    paint_moves,
    rules_text,
    side,
    specials_text,
    styles_text,
)

if TYPE_CHECKING:
    # Views may not import cogs at runtime above; the functions below do it late.
    from cogs.deathmatch_cog import Deathmatch

logger = logging.getLogger("bot.views.games.deathmatch_panel")


# ---------------------------------------------------------------------------
# Embed builders
# ---------------------------------------------------------------------------


def build_deathmatch_overview_embed() -> discord.Embed:
    embed = discord.Embed(
        title="⚔️ Duels",
        description=(
            "You both choose a move in secret. Then you see what happens.\n\n"
            "🤖 **Fight Bot:** one duel, just for fun.\n"
            "🏃 **Endless run:** how many bots can you beat before your "
            "lives are gone?\n"
            "👤 **Challenge Player:** a duel with another member. An equal duel "
            "counts for the leaderboard, one with your own gear does not."
        ),
        color=GAME_COLOR,
    )
    embed.set_footer(text="Only you can interact with this panel.")
    return embed


def build_deathmatch_rules_embed() -> discord.Embed:
    embed = discord.Embed(
        title="⚔️ Duels — Rules",
        description=(
            "You both choose a move in secret. When both chose, the round is "
            "played. Who has no health left loses.\n\n" + rules_text()
        ),
        color=GAME_COLOR,
    )
    embed.add_field(
        name="Your special move comes from your character",
        value=specials_text() + "\n-# Choose your character with `!characters`.",
        inline=False,
    )
    embed.add_field(
        name="Staff, bow and robe (only with your own gear)",
        value=styles_text(),
        inline=False,
    )
    embed.add_field(
        name="Two kinds of duels",
        value=(
            "⚖️ **Equal duel:** the same health and hits for both. Counts for the "
            "leaderboard.\n"
            "🎒 **Own gear:** your gear, stats, skills and learned moves count. Better "
            "gear helps, but playing well can beat it. It does not count for the "
            "leaderboard, and your gear wears.\n"
            "-# An endless run has its own leaderboard, and is equal for everybody."
        ),
        inline=False,
    )
    return embed


def build_bot_duel_embed(duel: Duel) -> discord.Embed:
    return discord.Embed(
        title=f"⚔️ Duel with the bot · round {duel.round}",
        description="\n".join(
            [
                *(side(duel, who) for who in duel.duelists),
                "",
                *(duel.lines or ["Your move! The bot chooses in secret too."]),
            ],
        ),
        color=discord.Color.dark_red(),
    )


def build_bot_duel_result_embed(duel: Duel, note: str = "") -> discord.Embed:
    winner = duel.winner
    text = [*duel.lines, "", *(side(duel, who) for who in duel.duelists), ""]
    if note:
        text.append(note)
    elif winner is None:
        text.append("🤝 **A draw!**")
    else:
        text.append(f"🏆 **{duel.name(winner)}** wins!")
        if duel.both_fell:
            text.append("-# You both fell, but the winner had more health left.")
    return discord.Embed(
        title="⚔️ The duel is over",
        description="\n".join(text),
        color=discord.Color.gold(),
    ).set_footer(text="Just for fun: does not count for the leaderboard.")


async def start_bot_duel(interaction: discord.Interaction) -> None:
    """A new duel with the bot, on the message the button is on."""
    bot_user = interaction.client.user
    if bot_user is None:
        await interaction.response.send_message(
            "The bot is still starting. Try again in a moment.",
            ephemeral=True,
        )
        return
    await safe_defer(interaction)
    me = await character_service.duelist(
        interaction.guild_id or 0,
        interaction.user.id,
        interaction.user.display_name,
        own=True,
    )
    # A fair fight: the bot has the same gear, and any character.
    bot = Duelist(
        bot_user.id,
        bot_user.display_name,
        random.choice(list(CHARACTERS)),  # noqa: S311
        me.stats,
        me.spell,
        me.perks,
        me.learned,
    )
    view = _BotDuelView(interaction.user, Duel(me, bot))
    view.message = interaction.message
    await safe_edit(interaction, embed=build_bot_duel_embed(view.duel), view=view)


def build_deathmatch_challenge_picker_embed() -> discord.Embed:
    return discord.Embed(
        title="⚔️ Duels — Challenge Player",
        description=(
            "Pick the player you want to challenge. They'll see an "
            "Accept / Decline prompt with 30 seconds to respond."
        ),
        color=GAME_COLOR,
    )


def build_deathmatch_challenge_embed(
    challenger: discord.Member | discord.User,
    opponent: discord.Member | discord.User,
) -> discord.Embed:
    """The Accept/Decline challenge prompt — one builder for every entry
    point (panel opponent-select + the PvP-result rematch), so the copy
    can't drift between them.
    """
    embed = discord.Embed(
        title="⚔️ Duel challenge",
        description=(
            f"{challenger.mention} has challenged {opponent.mention} to a "
            "duel!\n\n"
            "⚖️ **Equal duel:** the same health and hits for both. Counts for the "
            "leaderboard.\n"
            "🎒 **Own gear:** with your own gear, stats and skills, just for fun.\n\n"
            f"{opponent.mention}, you choose."
        ),
        color=discord.Color.red(),
    )
    embed.set_footer(text="You have 30 seconds to respond.")
    return embed


# ---------------------------------------------------------------------------
# Bot-duel view
# ---------------------------------------------------------------------------


class _BotDuelView(SettleOnceMixin, discord.ui.View):
    """A member against the bot, that chooses its moves like a good player."""

    def __init__(self, player: discord.Member | discord.User, duel: Duel) -> None:
        super().__init__(timeout=120.0)
        self.player = player
        self.duel = duel
        self.message: discord.Message | None = None
        add_moves(self, self._pressed, duel.fighter(player.id).learned)
        paint_moves(self, duel, player.id)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.player.id:
            await interaction.response.send_message(
                "This duel isn't yours.",
                ephemeral=True,
            )
            return False
        return True

    async def _pressed(self, interaction: discord.Interaction, move: str) -> None:
        duel = self.duel
        me, bot = duel.fighters
        try:
            duel.choose(me.key, move)
        except DuelError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        duel.choose(
            bot.key,
            minds.duelist(
                bot.special,
                bot.rest,
                me.special,
                me.rest,
                duel.dice,
                bot.learned,
                bot.weapon.key,
            ),
        )
        duel.play()
        if duel.is_over:
            # Claimed before any await: a double click or a timeout at the same
            # moment must not show a second result.
            if not self.claim_settlement():
                return
            self.stop()
            await interaction.response.edit_message(
                embed=build_bot_duel_result_embed(duel),
                view=_BotDuelResultView(self.player),
            )
            return
        paint_moves(self, duel, me.key)
        await interaction.response.edit_message(
            embed=build_bot_duel_embed(duel),
            view=self,
        )

    async def on_timeout(self) -> None:
        if not self.claim_settlement() or self.message is None:
            return
        try:
            await self.message.edit(
                embed=build_bot_duel_result_embed(
                    self.duel,
                    "⌛ You did not choose a move, so the duel stopped.",
                ),
                view=_BotDuelResultView(self.player),
            )
        except discord.HTTPException as exc:
            logger.debug("bot duel: the timeout could not be shown: %s", exc)


class _BotDuelResultView(HubView):
    """After a duel with the bot: again, or on to Help and Games."""

    SUBSYSTEM = "deathmatch"

    def __init__(self, player: discord.Member | discord.User) -> None:
        super().__init__(player)

    @discord.ui.button(
        label="🔁 Play again",
        style=discord.ButtonStyle.success,
        custom_id="bot_duel_result:again",
        row=0,
    )
    async def btn_again(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        self.stop()
        await start_bot_duel(interaction)


class _PvpDuelResultView(HubView):
    """Terminal screen after a human-vs-human duel / resolved challenge —
    never a dead-end.

    A ``HubView`` with ``SUBSYSTEM = "deathmatch"`` so
    :func:`views.navigation.attach_standard_nav` auto-attaches **📚 Help** and
    **↩ Games** (row 4) — neither fighter is ever stranded on a dead embed
    (owner directive 2026-06-23, previously applied only to the bot path via
    :class:`_BotDuelResultView`). The **🔁 Rematch** button re-challenges: the
    clicker challenges the *other* fighter, who re-confirms via the normal
    Accept/Decline prompt (consent preserved). Used by the PvP duel-finish /
    timeout / decline / expire paths in ``cogs.deathmatch_cog``.

    Both duelists may interact (``interaction_check`` allows either id) — a
    duel has two owners, unlike the single-player bot result view.
    """

    SUBSYSTEM = "deathmatch"

    def __init__(
        self,
        cog: Deathmatch,
        player1: discord.Member | discord.User,
        player2: discord.Member | discord.User,
    ) -> None:
        # ``player1`` is the nominal author (BaseView needs one); the override
        # below widens access to both fighters.
        super().__init__(player1)
        self.cog = cog
        self.player1 = player1
        self.player2 = player2

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id in (self.player1.id, self.player2.id):
            return True
        await interaction.response.send_message(
            "Only the two duelists can use this.",
            ephemeral=True,
        )
        return False

    @discord.ui.button(
        label="🔁 Rematch",
        style=discord.ButtonStyle.success,
        custom_id="deathmatch_pvp_result:rematch",
        row=0,
    )
    async def btn_rematch(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        # Lazy imports — the rematch reuses the cog's ``_ChallengeView`` and the
        # ``actions`` duel-key/guard helpers; keeping them function-body keeps
        # the panel free of a module-level ``views → cogs`` edge.
        from cogs.deathmatch.actions import has_existing_duel, make_duel_key
        from cogs.deathmatch_cog import _ChallengeView

        # The clicker becomes the new challenger; the other fighter is the
        # opponent (re-confirms via Accept/Decline).
        if interaction.user.id == self.player1.id:
            challenger, opponent = self.player1, self.player2
        else:
            challenger, opponent = self.player2, self.player1
        if not isinstance(challenger, discord.Member) or not isinstance(
            opponent,
            discord.Member,
        ):
            await interaction.response.send_message(
                "A rematch needs both players to be server members.",
                ephemeral=True,
            )
            return
        cog = self.cog
        conflict = has_existing_duel(cog, challenger.id, opponent.id)
        if conflict:
            await interaction.response.send_message(conflict, ephemeral=True)
            return
        duel_key = make_duel_key(challenger.id, opponent.id)
        from services import member_menu

        if not interaction.guild_id or not await member_menu.allows_challenges(
            opponent.id, interaction.guild_id, game=member_menu.DUELS
        ):
            await interaction.response.send_message(
                "This player is unavailable for challenges.", ephemeral=True
            )
            return
        challenge_view = _ChallengeView(cog, challenger, opponent, duel_key)
        await interaction.response.edit_message(
            embed=build_deathmatch_challenge_embed(challenger, opponent),
            view=challenge_view,
        )
        challenge_view.message = interaction.message


# ---------------------------------------------------------------------------
# Challenge-picker sub-view
# ---------------------------------------------------------------------------


class _DeathmatchChallengeSelectView(HubView):
    def __init__(self, author: discord.Member | discord.User) -> None:
        super().__init__(author)
        self.add_item(_DeathmatchOpponentSelect())
        self.add_item(_make_deathmatch_back_button())


class _DeathmatchOpponentSelect(discord.ui.UserSelect):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Choose an opponent to invite in this channel.",
            min_values=1,
            max_values=1,
            custom_id="deathmatch_panel:opponent_select",
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        # Lazy imports — the PvP-challenge path reuses the deathmatch cog's
        # ``_ChallengeView`` and the ``actions`` validation helpers. Importing
        # them in the function body keeps the panel free of a module-level
        # ``views → cogs`` edge.
        from cogs.deathmatch.actions import (
            can_challenge_human,
            has_existing_duel,
            make_duel_key,
        )
        from cogs.deathmatch_cog import _ChallengeView

        opponent = self.values[0]
        if not isinstance(opponent, discord.Member):
            await interaction.response.send_message(
                "Opponent must be a server member.",
                ephemeral=True,
            )
            return
        challenger = interaction.user
        if not isinstance(challenger, discord.Member):
            await interaction.response.send_message(
                "Challenger must be a server member.",
                ephemeral=True,
            )
            return
        error = can_challenge_human(challenger, opponent)
        if error:
            await interaction.response.send_message(error, ephemeral=True)
            return
        cog = _resolve_deathmatch_cog(interaction)
        if cog is None:
            await interaction.response.send_message(
                "Duels are not available right now.",
                ephemeral=True,
            )
            return
        duel_key = make_duel_key(challenger.id, opponent.id)
        conflict = has_existing_duel(cog, challenger.id, opponent.id)
        if conflict:
            await interaction.response.send_message(conflict, ephemeral=True)
            return
        from services import member_menu

        if not interaction.guild_id or not await member_menu.allows_challenges(
            opponent.id, interaction.guild_id, game=member_menu.DUELS
        ):
            await interaction.response.send_message(
                "This player is unavailable for challenges.", ephemeral=True
            )
            return
        refusal = await command_reach.public_refusal(
            "deathmatch", interaction.channel, challenger
        )
        if refusal:
            await interaction.response.send_message(refusal, ephemeral=True)
            return
        challenge_view = _ChallengeView(cog, challenger, opponent, duel_key)
        await interaction.response.send_message(
            ephemeral=False,
            embed=build_deathmatch_challenge_embed(challenger, opponent),
            view=challenge_view,
        )
        challenge_view.message = await interaction.original_response()


def _resolve_deathmatch_cog(
    interaction: discord.Interaction,
) -> Deathmatch | None:
    # Lazy imports — the ``Deathmatch`` cog type is needed at runtime for the
    # isinstance narrowing; importing it (and the help-cog resolver) in the
    # function body keeps the panel free of a module-level ``views → cogs`` edge.
    from cogs.deathmatch_cog import Deathmatch
    from cogs.help_cog import _cog_for_subsystem

    cog = _cog_for_subsystem(interaction.client, "deathmatch")  # type: ignore[arg-type]
    if isinstance(cog, Deathmatch):
        return cog
    return None


def _make_deathmatch_back_button() -> BackToPanelButton:
    """Return a fresh "◀ Back to Duels" button for any Deathmatch
    sub-view. Follow-up to PR 7 — Deathmatch now uses the shared
    helper from ``views.games.common`` alongside RPS and Blackjack.
    """
    return BackToPanelButton(
        label="◀ Back to Duels",
        custom_id="deathmatch_panel:back",
        panel_builder=DeathmatchPanelView,
        overview_builder=build_deathmatch_overview_embed,
    )


# ---------------------------------------------------------------------------
# Main panel
# ---------------------------------------------------------------------------


class DeathmatchPanelView(HubView):
    """Actionable Deathmatch hub (PR 6).

    Three buttons: Fight Bot, Challenge Player, Rules. PR 6 replaces
    the empty ``discord.ui.View()`` that ``Deathmatch.
    build_help_menu_view`` previously returned.
    """

    SUBSYSTEM = "deathmatch"

    def __init__(self, author: discord.Member | discord.User) -> None:
        super().__init__(author)

    @discord.ui.button(
        label="🤖 Fight Bot",
        style=discord.ButtonStyle.success,
        custom_id="deathmatch_panel:fight_bot",
        row=0,
    )
    async def btn_fight_bot(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await start_bot_duel(interaction)

    @discord.ui.button(
        label="🏃 Endless run",
        style=discord.ButtonStyle.success,
        custom_id="deathmatch_panel:endless_run",
        row=0,
    )
    async def btn_endless(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        from views.games.deathmatch_run import open_setup

        await open_setup(interaction)

    @discord.ui.button(
        label="👤 Challenge Player",
        style=discord.ButtonStyle.primary,
        custom_id="deathmatch_panel:challenge",
        row=0,
    )
    async def btn_challenge(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await interaction.response.edit_message(
            embed=build_deathmatch_challenge_picker_embed(),
            view=_DeathmatchChallengeSelectView(interaction.user),
        )

    @discord.ui.button(
        label="📖 Rules",
        style=discord.ButtonStyle.secondary,
        custom_id="deathmatch_panel:rules",
        row=0,
    )
    async def btn_rules(
        self,
        interaction: discord.Interaction,
        _button: discord.ui.Button,
    ) -> None:
        await interaction.response.edit_message(
            embed=build_deathmatch_rules_embed(),
            view=self,
        )


__all__ = [
    "DeathmatchPanelView",
    "build_deathmatch_challenge_embed",
    "build_deathmatch_overview_embed",
    "build_deathmatch_rules_embed",
]
