"""Settle-once retrofits for the three unguarded money/stat settlement paths.

Pins the FINAL-REVIEW §6.3 fixes (2026-07-07):

1. **deathmatch `_DuelView`**: see ``test_deathmatch_member_duel.py``.
2. **blackjack `_check_tourn_done`** — every player's ``_finish_round`` (and
   ``on_timeout``) awaits between recording its result and the all-finished
   check, so two concurrent finishers both reached the payout; the paid path
   is row-consumption idempotent but the FREE-reward leg has no escrow rows,
   so the claim is its only double-pay guard.
3. **rps tournament** — the same shape; see ``test_rps_tournament_play.py``.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest
from tests.support.acks import one_answer

_DISBOT = Path(__file__).parents[3] / "disbot"
if str(_DISBOT) not in sys.path:
    sys.path.insert(0, str(_DISBOT))


def _player(id_: int, name: str = "P") -> SimpleNamespace:
    return SimpleNamespace(id=id_, display_name=name, mention=f"<@{id_}>", bot=False)


def _stub_interaction(user) -> MagicMock:
    interaction = MagicMock(spec=discord.Interaction)
    interaction.user = user
    interaction.guild_id = 0
    interaction.message = AsyncMock()
    interaction.response = MagicMock()
    interaction.response.edit_message = AsyncMock()
    interaction.response.send_message = AsyncMock()
    return one_answer(interaction)


# ---------------------------------------------------------------------------
# 2. blackjack _check_tourn_done
# ---------------------------------------------------------------------------


def _bj_tournament():
    from services.blackjack_state import _BjTournament

    tourn = _BjTournament(
        host_id=1,
        guild_id=10,
        announce_id=20,
        entry_fee=0,  # FREE tournament — the unguarded leg
        rounds=1,
        duration_mins=5,
    )
    tourn.players = [1, 2]
    tourn.results = {1: 20, 2: 18}
    return tourn


@pytest.mark.asyncio
async def test_free_tournament_pays_once_across_concurrent_checks():
    from views.blackjack import tournament_views

    tourn = _bj_tournament()
    bot = MagicMock()
    bot.get_channel.return_value = None
    bot.get_guild.return_value = None
    settle = SimpleNamespace(paid=True, amount=200, new_winner_balance=200)

    with (
        patch.object(
            tournament_views.game_wager_workflow,
            "payout_tournament",
            new_callable=AsyncMock,
            return_value=settle,
        ) as payout,
        patch.object(
            tournament_views.tournament_state_service,
            "clear_active",
            new_callable=AsyncMock,
        ),
    ):
        # Two players' _finish_round callbacks both pass the all-finished
        # check before either pays — the claim lets exactly one through.
        await tournament_views._check_tourn_done(tourn, bot)
        await tournament_views._check_tourn_done(tourn, bot)

    payout.assert_awaited_once()


@pytest.mark.asyncio
async def test_unfinished_tournament_never_takes_the_claim():
    from views.blackjack import tournament_views

    tourn = _bj_tournament()
    tourn.results = {1: 20}  # one player still playing
    bot = MagicMock()

    with patch.object(
        tournament_views.game_wager_workflow,
        "payout_tournament",
        new_callable=AsyncMock,
    ) as payout:
        await tournament_views._check_tourn_done(tourn, bot)

    payout.assert_not_awaited()
    assert not tourn.is_settled
