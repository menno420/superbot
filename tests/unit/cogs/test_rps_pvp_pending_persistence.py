"""PR G1 — RPS PvP pending matches persist to game_state across restarts.

Pending choice telemetry is separate from the wager escrow.

  * Save on every state-changing event (challenge accept, each move
    pick).
  * Clear on natural resolution.
  * On cog_load, list active rows and clear — live views cannot be
    re-attached after a process bounce so resume is impossible; the
    cancel-and-clear semantics match the audit's Option 2.
  * On ``on_guild_remove``, wipe rows for the departing guild.

What this PR does NOT verify (deferred to later cogs):
  * Refund-on-restart belongs to the separate escrow recovery tests.
  * Two-player concurrent state writes from different processes —
    out of scope until a multi-process deploy lands.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _row(id_, version=1, **kwargs):
    base = {
        "id": id_,
        "guild_id": kwargs.get("guild_id", 111),
        "user_id": kwargs.get("user_id", 100),
        "channel_id": kwargs.get("channel_id", 999),
        "subsystem": "rps_pvp_pending",
        "state": kwargs.get("state", {"p1_id": 100, "p2_id": 200, "choices": {}}),
        "version": version,
        "updated_at": "2025-01-01",
    }
    base.update(
        {
            k: v
            for k, v in kwargs.items()
            if k not in {"state", "guild_id", "user_id", "channel_id"}
        },
    )
    return base


def test_pvp_challenge_accept_wired_to_save():
    """Source-level check: the accept callback calls ``game_state_service.save``
    with the canonical user id and the constants from ``_helpers``.

    Direct invocation is awkward because discord.py wraps the button
    callback in an ``_ItemCallback``; a source-grep is sufficient
    given how small and well-scoped the wiring is.  ``record_choice``
    and ``_resolve`` are regular methods and ARE invoked directly in
    the tests below.
    """
    import inspect

    from views.rps import pvp_challenge

    src = inspect.getsource(pvp_challenge)
    # Save is called with the canonical user id helper.
    assert "rps_pvp_canonical_user_id" in src
    assert "game_state_service.save" in src
    assert "RPS_PVP_PENDING_SUBSYSTEM" in src
    assert "RPS_PVP_PENDING_VERSION" in src


@pytest.mark.asyncio
async def test_record_choice_updates_persisted_state():
    """Every time a player picks a move, the persisted choices update."""
    from views.rps.pvp_play import _RpsPvpPlayView

    p1 = MagicMock()
    p1.id = 100
    p2 = MagicMock()
    p2.id = 200
    channel = MagicMock()
    channel.id = 999
    view = _RpsPvpPlayView(p1, p2, guild_id=111, bet=50, channel=channel)
    view.message = MagicMock()
    view.message.edit = AsyncMock()
    channel.send = AsyncMock()

    with (
        patch(
            "views.rps.pvp_play.game_state_service.save",
            new_callable=AsyncMock,
        ) as mock_save,
        patch(
            "views.rps.pvp_play.game_state_service.clear",
            new_callable=AsyncMock,
        ),
        patch(
            "views.rps.pvp_play.game_wager_workflow.settle_pvp",
            new_callable=AsyncMock,
        ),
        patch(
            "views.rps.pvp_play.game_wager_workflow.refund_pvp",
            new_callable=AsyncMock,
        ),
    ):
        await view.record_choice(100, "rock")
        # First save: one choice recorded.
        first = mock_save.await_args_list[0].kwargs
        assert first["fresh_id"] is True
        assert first["state"]["choices"] == {"100": "rock"}
        # No resolve yet — second player hasn't picked.
        await view.record_choice(200, "paper")
        # Second save: both choices recorded.
        second = mock_save.await_args_list[1].kwargs
        assert second["state"]["choices"] == {"100": "rock", "200": "paper"}


@pytest.mark.asyncio
async def test_resolve_clears_persisted_state():
    """After both players pick and the result lands, the persisted row
    is removed via clear (natural completion).
    """
    from views.rps.pvp_play import _RpsPvpPlayView

    p1 = MagicMock()
    p1.id = 100
    p1.mention = "<@100>"
    p2 = MagicMock()
    p2.id = 200
    p2.mention = "<@200>"
    channel = MagicMock()
    channel.id = 999
    channel.send = AsyncMock()
    view = _RpsPvpPlayView(p1, p2, guild_id=111, bet=50, channel=channel)
    view.message = MagicMock()
    view.message.edit = AsyncMock()

    with (
        patch(
            "views.rps.pvp_play.game_state_service.save",
            new_callable=AsyncMock,
        ),
        patch(
            "views.rps.pvp_play.game_state_service.clear",
            new_callable=AsyncMock,
        ) as mock_clear,
        patch(
            "views.rps.pvp_play.game_wager_workflow.settle_pvp",
            new_callable=AsyncMock,
        ),
        patch(
            "views.rps.pvp_play.game_wager_workflow.refund_pvp",
            new_callable=AsyncMock,
        ),
    ):
        await view.record_choice(100, "rock")
        await view.record_choice(200, "scissors")  # rock beats scissors
    mock_clear.assert_awaited_once()
    kwargs = mock_clear.await_args.kwargs
    assert kwargs["guild_id"] == 111
    assert kwargs["user_id"] == 100  # canonical = min(p1, p2)
    assert kwargs["channel_id"] == 999
    assert kwargs["subsystem"] == "rps_pvp_pending"


@pytest.mark.asyncio
async def test_resolve_settles_once_no_double_payout_or_post():
    """``_resolve`` is reachable twice (both-picks race · timeout racing a final
    pick). The settle-once guard must claim the terminal transition exactly once:
    a second ``_resolve`` short-circuits — no duplicate result post, no second
    (idempotent) wager settle, no second state clear.
    """
    from views.rps.pvp_play import _RpsPvpPlayView

    p1 = MagicMock()
    p1.id = 100
    p1.mention = "<@100>"
    p2 = MagicMock()
    p2.id = 200
    p2.mention = "<@200>"
    channel = MagicMock()
    channel.id = 999
    channel.send = AsyncMock()
    view = _RpsPvpPlayView(p1, p2, guild_id=111, bet=50, channel=channel)
    view.message = MagicMock()
    view.message.edit = AsyncMock()
    view.choices = {100: "rock", 200: "scissors"}  # rock beats scissors

    with (
        patch(
            "views.rps.pvp_play.game_state_service.save",
            new_callable=AsyncMock,
        ),
        patch(
            "views.rps.pvp_play.game_state_service.clear",
            new_callable=AsyncMock,
        ) as mock_clear,
        patch(
            "views.rps.pvp_play.game_wager_workflow.settle_pvp",
            new_callable=AsyncMock,
        ) as mock_settle,
        patch(
            "views.rps.pvp_play.game_wager_workflow.refund_pvp",
            new_callable=AsyncMock,
        ),
    ):
        await view._resolve()
        assert view.is_settled is True
        # A racing duplicate resolution must do nothing.
        await view._resolve()

    mock_settle.assert_awaited_once()
    channel.send.assert_awaited_once()
    mock_clear.assert_awaited_once()


@pytest.mark.asyncio
async def test_timeout_after_resolve_does_not_double_settle():
    """If a timeout fires after both players already resolved, ``on_timeout``'s
    ``_resolve`` shares the claim and short-circuits — no second settlement."""
    from views.rps.pvp_play import _RpsPvpPlayView

    p1 = MagicMock()
    p1.id = 100
    p1.mention = "<@100>"
    p2 = MagicMock()
    p2.id = 200
    p2.mention = "<@200>"
    channel = MagicMock()
    channel.id = 999
    channel.send = AsyncMock()
    view = _RpsPvpPlayView(p1, p2, guild_id=111, bet=50, channel=channel)
    view.message = MagicMock()
    view.message.edit = AsyncMock()
    view.choices = {100: "rock", 200: "scissors"}

    with (
        patch(
            "views.rps.pvp_play.game_state_service.save",
            new_callable=AsyncMock,
        ),
        patch(
            "views.rps.pvp_play.game_state_service.clear",
            new_callable=AsyncMock,
        ),
        patch(
            "views.rps.pvp_play.game_wager_workflow.settle_pvp",
            new_callable=AsyncMock,
        ) as mock_settle,
        patch(
            "views.rps.pvp_play.game_wager_workflow.refund_pvp",
            new_callable=AsyncMock,
        ),
    ):
        await view._resolve()
        await view.on_timeout()  # late timeout → forfeits fill, then _resolve no-ops

    mock_settle.assert_awaited_once()
    channel.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_cog_load_clears_orphan_rows():
    """On cog_load, _recover_rps_pvp_pending lists every active row and
    clears each by id.  Wager recovery uses separate escrow rows.
    """
    from cogs.rps_tournament_cog import RPSTournamentCog

    cog = RPSTournamentCog.__new__(RPSTournamentCog)

    stale = [_row(7), _row(8), _row(9)]
    with (
        patch(
            "services.game_state_service.list_active_for_subsystem",
            new_callable=AsyncMock,
            return_value=stale,
        ),
        patch(
            "services.game_state_service.clear_by_id",
            new_callable=AsyncMock,
        ) as mock_clear,
    ):
        await cog._recover_rps_pvp_pending()
    assert mock_clear.await_count == 3
    cleared_ids = {c.args[0] for c in mock_clear.await_args_list}
    assert cleared_ids == {7, 8, 9}


@pytest.mark.asyncio
async def test_cog_load_drops_version_mismatch_rows():
    """A row whose stored version doesn't match the current
    RPS_PVP_PENDING_VERSION is cleared, not resumed.  Live view
    objects can't be reconstructed anyway, so version-aware behaviour
    only diverges in log output.
    """
    from cogs.rps_tournament_cog import RPSTournamentCog

    cog = RPSTournamentCog.__new__(RPSTournamentCog)
    stale = [_row(42, version=99)]  # future-version payload
    with (
        patch(
            "services.game_state_service.list_active_for_subsystem",
            new_callable=AsyncMock,
            return_value=stale,
        ),
        patch(
            "services.game_state_service.clear_by_id",
            new_callable=AsyncMock,
        ) as mock_clear,
    ):
        await cog._recover_rps_pvp_pending()
    mock_clear.assert_awaited_once_with(42)


@pytest.mark.asyncio
async def test_cog_load_no_rows_is_noop():
    from cogs.rps_tournament_cog import RPSTournamentCog

    cog = RPSTournamentCog.__new__(RPSTournamentCog)
    with (
        patch(
            "services.game_state_service.list_active_for_subsystem",
            new_callable=AsyncMock,
            return_value=[],
        ),
        patch(
            "services.game_state_service.clear_by_id",
            new_callable=AsyncMock,
        ) as mock_clear,
    ):
        await cog._recover_rps_pvp_pending()
    mock_clear.assert_not_called()


@pytest.mark.asyncio
async def test_cog_load_list_failure_is_logged_not_raised():
    from cogs.rps_tournament_cog import RPSTournamentCog

    cog = RPSTournamentCog.__new__(RPSTournamentCog)
    with patch(
        "services.game_state_service.list_active_for_subsystem",
        new_callable=AsyncMock,
        side_effect=RuntimeError("DB down"),
    ):
        # Must not raise.
        await cog._recover_rps_pvp_pending()


@pytest.mark.asyncio
async def test_on_guild_remove_wipes_pending_rows_for_guild():
    """After G1 + G6, ``on_guild_remove`` covers BOTH the pvp_pending
    (clear-only) and rps_tournament (refund + clear) subsystems.  This
    test focuses on the pvp_pending leg; the tournament-refund
    behaviour is exercised in the tournament test pack.
    """
    from cogs.rps_tournament_cog import RPSTournamentCog

    cog = RPSTournamentCog.__new__(RPSTournamentCog)
    guild = MagicMock()
    guild.id = 999

    async def fake_list(subsystem, *, guild_id):
        assert guild_id == 999
        if subsystem == "rps_pvp_pending":
            return [_row(1, guild_id=999), _row(2, guild_id=999)]
        # rps_tournament: empty in this test.
        return []

    with (
        patch(
            "services.game_state_service.list_active_for_subsystem",
            side_effect=fake_list,
        ),
        patch(
            "services.game_state_service.clear_by_id",
            new_callable=AsyncMock,
        ) as mock_clear,
        patch(
            "services.economy_service.refund",
            new_callable=AsyncMock,
        ),
    ):
        await cog.on_guild_remove(guild)
    cleared_ids = {c.args[0] for c in mock_clear.await_args_list}
    assert {1, 2} <= cleared_ids


@pytest.mark.asyncio
@pytest.mark.parametrize("timeout", [False, True])
async def test_delayed_pick_cannot_restore_a_finished_match(timeout):
    from views.rps import pvp_play as play

    channel = MagicMock(id=999, send=AsyncMock())
    view = play._RpsPvpPlayView(MagicMock(id=100), MagicMock(id=200), 111, 0, channel)
    view.message = MagicMock(edit=AsyncMock())
    started, release = asyncio.Event(), asyncio.Event()
    writes = []
    channel.send.side_effect = lambda **kwargs: writes.append("result")

    async def save(**kwargs):
        count = len(kwargs["state"]["choices"])
        if count == 1:
            started.set()
            await release.wait()
        writes.append(count)

    async def clear(**kwargs):
        writes.append("clear")

    with (
        patch.object(play.game_state_service, "save", save),
        patch.object(play.game_state_service, "clear", clear),
        patch.object(play.usage, "committed"),
    ):
        first = asyncio.create_task(view.record_choice(100, "rock"))
        await asyncio.wait_for(started.wait(), 3)
        final = asyncio.create_task(view.on_timeout() if timeout else view.record_choice(200, "paper"))
        await asyncio.sleep(0)
        release.set()
        await asyncio.wait_for(asyncio.gather(first, final), 3)
    assert writes == ([1, "clear", "result"] if timeout else [1, 2, "clear", "result"])
    channel.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_cancelled_pending_cleanup_can_retry_before_result_failure():
    from views.rps import pvp_play as play

    channel = MagicMock(id=999, send=AsyncMock(side_effect=RuntimeError("delivery")))
    view = play._RpsPvpPlayView(MagicMock(id=100), MagicMock(id=200), 111, 0, channel)
    view.message = MagicMock(edit=AsyncMock())
    with patch.object(
        play.game_state_service, "clear", AsyncMock(side_effect=[asyncio.CancelledError, None])
    ) as clear:
        with pytest.raises(asyncio.CancelledError):
            await view.on_timeout()
        channel.send.assert_not_awaited()
        with pytest.raises(RuntimeError, match="delivery"):
            await view.on_timeout()
        await view.on_timeout()
    assert clear.await_count == 2
    channel.send.assert_awaited_once()


async def test_released_view_cannot_save_over_or_clear_a_rematch(monkeypatch):
    from views.rps import pvp_play as play
    from views.rps._helpers import PendingMatch

    save, clear = AsyncMock(), AsyncMock()
    monkeypatch.setattr(play.game_state_service, "save", save)
    monkeypatch.setattr(play.game_state_service, "clear", clear)
    prior = play._RpsPvpPlayView(MagicMock(id=101), MagicMock(id=202), 111, 0, MagicMock(id=999))
    prior.pending = PendingMatch(111, 999, 101, 202)
    assert prior.pending.acquire()
    prior.pending.release()
    rematch = PendingMatch(111, 999, 101, 303)
    assert rematch.acquire()
    try:
        await prior._save_choices()
        await prior._clear_pending()
        save.assert_not_awaited()
        clear.assert_not_awaited()
    finally:
        rematch.release()


async def test_accept_allocates_a_fresh_pending_id(monkeypatch):
    from views.rps import pvp_challenge as challenge

    save = AsyncMock()
    monkeypatch.setattr(challenge.game_state_service, "save", save)
    view = challenge._RpsPvpChallengeView(MagicMock(id=101), MagicMock(id=202), 111, 0)
    await view._checkpoint(MagicMock(channel_id=999))
    save.assert_awaited_once()
    assert save.await_args.kwargs["fresh_id"] is True


@pytest.mark.asyncio
async def test_free_private_picker_race_with_two_screens_and_opponent():
    """All three buttons acknowledge before any callback can record its move."""
    from views.rps import pvp_play as play
    from views.rps.move_picker import _RpsMovePickerView

    channel = MagicMock(id=999, send=AsyncMock())
    match = play._RpsPvpPlayView(MagicMock(id=100), MagicMock(id=200), 111, 0, channel)
    match.message = MagicMock(edit=AsyncMock())
    ready = asyncio.Event()
    entered = 0

    async def acknowledge(**kwargs):
        nonlocal entered
        assert kwargs["view"] is None
        entered += 1
        if entered == 3:
            ready.set()
        await ready.wait()

    clicks = []
    calls = []
    for user, move in ((100, "rock"), (100, "scissors"), (200, "paper")):
        picker = _RpsMovePickerView(user, match)
        button = next(item for item in picker.children if item.move == move)
        interaction = MagicMock(edit_original_response=AsyncMock())
        interaction.response.edit_message = AsyncMock(side_effect=acknowledge)
        clicks.append(interaction)
        calls.append(button.callback(interaction))

    with (
        patch.object(play.game_state_service, "save", AsyncMock()) as save,
        patch.object(play.game_state_service, "clear", AsyncMock()) as clear,
        patch.object(play.usage, "committed") as committed,
    ):
        await asyncio.wait_for(asyncio.gather(*calls), 3)

    accepted = match.choices[100]
    assert accepted in {"rock", "scissors"}
    assert match.choices[200] == "paper"
    winner, duplicate = (0, 1) if accepted == "rock" else (1, 0)
    clicks[winner].edit_original_response.assert_not_awaited()
    clicks[duplicate].edit_original_response.assert_awaited_once_with(content="You already picked!")
    clicks[2].edit_original_response.assert_not_awaited()
    assert save.await_count == 2
    assert save.await_args.kwargs["state"]["choices"] == {"100": accepted, "200": "paper"}
    clear.assert_awaited_once()
    channel.send.assert_awaited_once()
    committed.assert_called_once_with(111, "game.rps.pvp")
