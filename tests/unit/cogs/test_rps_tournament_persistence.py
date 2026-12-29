"""PR G6 — RPS tournament persists per-player entry fees.

Mirrors PR G5 for the blackjack tournament path: entry fees debited at
``try_register_player`` and refunded on cog_load / on_guild_remove if
the bot crashed before ``check_tournament_progress`` settled the pot.

Per-player rows are keyed with ``channel_id=0`` (sentinel) because an
RPS tournament is guild-wide, not channel-local.  The natural
game_state UNIQUE constraint on
``(guild_id, user_id, channel_id, subsystem)`` then enforces "one
tournament entry per user per guild", which is also the cog's
in-memory invariant.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _tournament_row(id_=1, version=1, *, guild_id=111, user_id=222, bet=50):
    return {
        "id": id_,
        "guild_id": guild_id,
        "user_id": user_id,
        "channel_id": 0,
        "subsystem": "rps_tournament",
        "state": {"bet": bet},
        "version": version,
        "updated_at": "2025-01-01",
    }


def test_rps_tournament_subsystem_constants_exist():
    """Defensive check: the subsystem string and version must match
    what cog_load recovery looks for.  A typo here would silently
    leave entries stranded forever.
    """
    from cogs.rps_tournament_cog import RPS_TOURNAMENT_SUBSYSTEM, RPS_TOURNAMENT_VERSION

    assert RPS_TOURNAMENT_SUBSYSTEM == "rps_tournament"
    assert RPS_TOURNAMENT_VERSION == 1


def test_try_register_player_wires_through_save():
    """Source-level check that the rps_tournament persistence helper
    calls ``game_state_service.save`` with the documented payload shape.

    Pre-S4.6: the literal strings (``game_state_service.save``,
    ``RPS_TOURNAMENT_SUBSYSTEM``, ``RPS_TOURNAMENT_VERSION``, ``"bet":``)
    lived inside ``RPSTournamentCog.try_register_player``.  S4.6 moved
    the save call into ``cogs.rps_tournament._persistence.save_tournament_entry``
    so the invariant moves with it — same intent, same literal-string
    check, new location.
    """
    import inspect

    from cogs.rps_tournament._persistence import save_tournament_entry

    src = inspect.getsource(save_tournament_entry)
    assert "game_state_service.save" in src
    assert "RPS_TOURNAMENT_SUBSYSTEM" in src
    assert "RPS_TOURNAMENT_VERSION" in src
    # bet field name matches the G0 GC convention.
    assert '"bet":' in src or "'bet':" in src


@pytest.mark.asyncio
async def test_recover_rps_tournament_refunds_each_row():
    from cogs.rps_tournament_cog import RPSTournamentCog

    cog = RPSTournamentCog.__new__(RPSTournamentCog)
    rows = [
        _tournament_row(1, user_id=222, bet=100),
        _tournament_row(2, user_id=333, bet=50, version=999),
        _tournament_row(3, user_id=444, bet=0),
    ]
    with (
        patch("services.game_state_service.list_active_for_subsystem", return_value=rows),
        patch("services.game_wager_workflow.db.transaction", return_value=MagicMock()),
        patch("services.game_state_service.consume_for_recovery", return_value=True) as take,
        patch("services.economy_service.credit_in_txn", return_value=100) as credit,
        patch("services.game_wager_workflow._emit_balance", new=AsyncMock()),
    ):
        await cog._recover_rps_tournament()
    assert [c.args[0] for c in take.await_args_list] == rows
    # The fee survives a schema change. Free entries only need cleanup.
    assert [c.args[1:] for c in credit.await_args_list] == [(111, 222, 100), (111, 333, 50)]
    for call in credit.await_args_list:
        assert call.kwargs["reason"] == "rps_tournament:restart_refund"


@pytest.mark.asyncio
async def test_on_guild_remove_scopes_tournament_refunds():
    from cogs.rps_tournament_cog import RPSTournamentCog

    cog = RPSTournamentCog.__new__(RPSTournamentCog)
    guild = MagicMock(id=999)
    with (
        patch("services.game_state_service.list_active_for_subsystem", return_value=[]),
        patch("services.game_wager_workflow.recover_escrow") as recover,
    ):
        await cog.on_guild_remove(guild)
    recover.assert_any_await(
        "rps_tournament", guild_id=999, reason="rps_tournament:guild_remove_refund",
    )
