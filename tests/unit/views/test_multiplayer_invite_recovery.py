"""Two-player invitations under races, lost messages and departed players.

The real handlers run against fake Discord objects.  The coin cases also run
against real Postgres: a rollback or a refund only means something there.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio

_DISBOT = Path(__file__).parents[3] / "disbot"
if str(_DISBOT) not in sys.path:
    sys.path.insert(0, str(_DISBOT))

from services.blackjack_state import _active, _Game, _pvp  # noqa: E402
from utils import db  # noqa: E402
from utils.db import pool  # noqa: E402
from views.blackjack import pvp_view  # noqa: E402
from views.rps import pvp_challenge  # noqa: E402
from views.rps._helpers import PendingMatch  # noqa: E402

# Below 990e15: the wager workflow suite sweeps everything from there up.
_GUILD = 987_000_000_000_777_001
_P1, _P2, _CHANNEL = 501, 502, 601

needs_postgres = pytest.mark.skipif(
    not os.environ.get("REQUIRE_POSTGRES"),
    reason="REQUIRE_POSTGRES unset — real-Postgres test",
)


@pytest.fixture(autouse=True)
def _clean_runtime():
    _active.clear()
    _pvp.clear()
    yield
    _active.clear()
    _pvp.clear()


@pytest_asyncio.fixture
async def coins():
    async def sweep():
        for table in ("game_state", "xp", "economy_audit_log"):
            await pool.execute(f"DELETE FROM {table} WHERE guild_id = $1", (_GUILD,))

    await pool.init()
    await sweep()
    for user_id in (_P1, _P2):
        await db.add_coins(user_id, _GUILD, 100)
    try:
        yield
    finally:
        await sweep()
        await pool.close()


async def _balances() -> list[int]:
    return [await db.get_coins(uid, _GUILD) for uid in (_P1, _P2)]


async def _held() -> int:
    rows = await pool.fetchall(
        "SELECT 1 FROM game_state WHERE guild_id = $1 AND subsystem LIKE '%_escrow'",
        (_GUILD,),
    )
    return len(rows)


def _member(user_id: int):
    return SimpleNamespace(
        id=user_id, mention=f"<@{user_id}>", display_name=f"p{user_id}", bot=False
    )


def _channel(send):
    return SimpleNamespace(id=_CHANNEL, send=send)


def _press(channel, *, members=(_P1, _P2)):
    guild = SimpleNamespace(
        id=_GUILD, get_member=lambda uid: _member(uid) if uid in members else None
    )
    response = SimpleNamespace(
        defer=AsyncMock(),
        send_message=AsyncMock(),
        edit_message=AsyncMock(),
        is_done=lambda: False,
    )
    return SimpleNamespace(
        user=_member(_P2),
        channel=channel,
        channel_id=channel.id,
        guild=guild,
        guild_id=_GUILD,
        response=response,
        followup=SimpleNamespace(send=AsyncMock(), edit_message=AsyncMock()),
        message=SimpleNamespace(id=7, edit=AsyncMock(), flags=None),
        edit_original_response=AsyncMock(),
    )


@needs_postgres
@pytest.mark.asyncio
async def test_rps_bet_is_returned_when_the_match_message_fails(coins, monkeypatch):
    monkeypatch.setattr(pvp_challenge, "safe_edit", AsyncMock(return_value=True))
    channel = _channel(AsyncMock(side_effect=OSError("connection lost")))
    view = pvp_challenge._RpsPvpChallengeView(_member(_P1), _member(_P2), _GUILD, 40)
    with pytest.raises(OSError):
        await view.accept.callback(_press(channel))
    assert channel.send.await_args.kwargs["view"].is_finished()
    assert await _balances() == [100, 100]
    assert await _held() == 0
    rematch = PendingMatch(_GUILD, _CHANNEL, _P1, _P2)
    assert rematch.acquire()
    rematch.release()


@needs_postgres
@pytest.mark.asyncio
@pytest.mark.parametrize("failing_send", [1, 2])
async def test_blackjack_bet_is_returned_when_a_hand_cannot_be_dealt(
    coins, monkeypatch, failing_send
):
    monkeypatch.setattr(pvp_view, "_is_blackjack", lambda _hand: False)
    sent = []

    async def send(*_args, **kwargs):
        sent.append(kwargs.get("view"))
        if len(sent) == failing_send:
            raise OSError("connection lost")
        return SimpleNamespace(edit=AsyncMock())

    with pytest.raises(OSError):
        await pvp_view._start_pvp(
            _press(_channel(send)), _member(_P1), _member(_P2), _GUILD, 40
        )
    assert await _balances() == [100, 100]
    assert await _held() == 0
    assert not _active and not _pvp
    assert all(view.is_finished() for view in sent[: failing_send - 1])


@needs_postgres
@pytest.mark.asyncio
@pytest.mark.parametrize("game", ["rps", "blackjack"])
async def test_bet_against_a_departed_challenger_takes_no_coins(
    coins, monkeypatch, game
):
    channel = _channel(AsyncMock())
    press = _press(channel, members=(_P2,))
    if game == "rps":
        edits = AsyncMock(return_value=True)
        monkeypatch.setattr(pvp_challenge, "safe_edit", edits)
        view = pvp_challenge._RpsPvpChallengeView(
            _member(_P1), _member(_P2), _GUILD, 40
        )
        await view.accept.callback(press)
        assert "left the server" in edits.await_args.kwargs["content"]
        channel.send.assert_not_awaited()
    else:
        await pvp_view._start_pvp(press, _member(_P1), _member(_P2), _GUILD, 40)
        assert "left the server" in channel.send.await_args.args[0]
    assert await _balances() == [100, 100]
    assert await _held() == 0


@pytest.mark.asyncio
async def test_two_accepted_blackjack_challenges_make_one_match(monkeypatch):
    """Two challenge messages for the same pair, both accepted at once."""
    monkeypatch.setattr(pvp_view, "_is_blackjack", lambda _hand: False)
    monkeypatch.setattr(pvp_view, "_save_pvp_match", AsyncMock())
    gate = asyncio.Event()
    views = []

    async def send(*_args, **kwargs):
        await gate.wait()
        if "view" in kwargs:
            views.append(kwargs["view"])
        return SimpleNamespace(edit=AsyncMock())

    channel = _channel(send)
    both = [
        asyncio.create_task(
            pvp_view._start_pvp(
                _press(channel), _member(_P1), _member(_P2), _GUILD, 0
            )
        )
        for _ in range(2)
    ]
    await asyncio.sleep(0)
    gate.set()
    await asyncio.gather(*both)
    assert len(views) == 2  # one hand each, not two
    assert all(_active[(v.game.user_id, _GUILD)] is v.game for v in views)


@pytest.mark.asyncio
async def test_accepting_blackjack_cannot_replace_a_running_hand(monkeypatch):
    monkeypatch.setattr(pvp_view, "_save_pvp_match", AsyncMock())
    solo = _Game(_P2, _GUILD, 25, channel_id=999)
    _active[(_P2, _GUILD)] = solo
    channel = _channel(AsyncMock())
    await pvp_view._start_pvp(
        _press(channel), _member(_P1), _member(_P2), _GUILD, 0
    )
    assert _active == {(_P2, _GUILD): solo}
    assert not _pvp
    assert "already has a blackjack game" in channel.send.await_args.args[0]


@pytest.mark.asyncio
async def test_finishing_an_old_hand_keeps_the_newer_seat():
    from views.blackjack.solo_view import BlackjackView

    old = _Game(_P1, _GUILD, 0, channel_id=1)
    newer = _Game(_P1, _GUILD, 0, channel_id=2)
    view = BlackjackView(old, on_finish=AsyncMock())
    view.message = SimpleNamespace(edit=AsyncMock())
    _active[(_P1, _GUILD)] = newer
    await view.on_timeout()
    assert _active[(_P1, _GUILD)] is newer


@pytest.mark.asyncio
@pytest.mark.parametrize("game", ["rps", "blackjack"])
async def test_failed_settlement_still_tells_both_players(monkeypatch, game):
    failing = AsyncMock(side_effect=OSError("database gone"))
    send = AsyncMock()
    if game == "rps":
        from views.rps import pvp_play

        monkeypatch.setattr(pvp_play.game_wager_workflow, "settle_pvp", failing)
        monkeypatch.setattr(pvp_play.game_state_service, "clear", AsyncMock())
        view = pvp_play._RpsPvpPlayView(
            _member(_P1), _member(_P2), _GUILD, 40, _channel(send)
        )
        view.message = SimpleNamespace(edit=AsyncMock())
        view.choices = {_P1: "rock", _P2: "scissors"}
        await view._resolve()
    else:
        from services.blackjack_state import _PvPState

        monkeypatch.setattr(pvp_view.game_wager_workflow, "settle_pvp", failing)
        monkeypatch.setattr(pvp_view, "_clear_pvp_match", AsyncMock())
        state = _PvPState(_P1, _P2, _GUILD, 40, _CHANNEL)
        state.results = {_P1: 20, _P2: 18}
        await pvp_view._resolve_pvp(state, _channel(send))
    embed = send.await_args.kwargs["embed"]
    assert "couldn't confirm the coins" in embed.description


@pytest.mark.asyncio
async def test_duel_quiz_decline_after_accept_changes_nothing(monkeypatch):
    from views.quiz import group

    followup = AsyncMock()
    monkeypatch.setattr(group, "safe_followup", followup)
    monkeypatch.setattr(group, "safe_defer", AsyncMock())
    quiz = group.GroupQuiz(
        MagicMock(),
        _channel(AsyncMock()),
        SimpleNamespace(id=_GUILD),
        _member(_P1),
        topic="general",
        mode=group.Mode("classic", "Classic", "x", "x"),
        length=5,
        opponent=_member(_P2),
    )
    view = group.ChallengeView(quiz, quiz.opponent)
    await view.accept.callback(SimpleNamespace(user=quiz.opponent))
    # A second press, queued before the message changed.
    await view.decline.callback(SimpleNamespace(user=quiz.opponent))
    assert quiz.stopped_by is None
    assert not quiz._called_off.is_set()
    assert followup.await_args.args[1] == "This challenge was already answered."


@pytest.mark.asyncio
async def test_both_fighters_pressing_rematch_post_one_challenge(monkeypatch):
    from views.creature_battle import rematch

    gate = asyncio.Event()

    async def allows(*_args, **_kwargs):
        await gate.wait()
        return True

    monkeypatch.setattr(rematch.member_menu, "allows_challenges", allows)
    view = rematch.CreatureRematchView(_member(_P1), _member(_P2), _GUILD)
    presses = []
    for user_id in (_P1, _P2):
        press = _press(_channel(AsyncMock()))
        press.user = _member(user_id)
        presses.append(press)
    tasks = [asyncio.create_task(view.children[0].callback(p)) for p in presses]
    await asyncio.sleep(0)
    gate.set()
    await asyncio.gather(*tasks)
    assert sum(p.followup.send.await_count for p in presses) == 1


@pytest.mark.asyncio
async def test_two_rpsbot_commands_open_one_match_channel(monkeypatch):
    from cogs.rps_tournament import _bot_matches

    gate = asyncio.Event()
    made = []

    async def make(_guild, _player):
        await gate.wait()
        made.append(1)
        return SimpleNamespace(id=700 + len(made), send=AsyncMock(), mention="#m")

    monkeypatch.setattr(_bot_matches, "create_bot_match_channel", make)
    monkeypatch.setattr(_bot_matches, "_wind", lambda _channel: None)
    _bot_matches.reset_state()
    ctx = SimpleNamespace(
        guild=SimpleNamespace(id=_GUILD), author=_member(_P1), send=AsyncMock()
    )
    both = [
        asyncio.create_task(
            _bot_matches.run_rps_bot_command(ctx, "classic", 3, None, None, ())
        )
        for _ in range(2)
    ]
    await asyncio.sleep(0)
    gate.set()
    await asyncio.gather(*both)
    assert len(made) == 1
    assert len(_bot_matches._bot_matches) == 1
    _bot_matches.reset_state()


@pytest.mark.asyncio
async def test_tournament_match_counts_as_the_players_rps_match(monkeypatch):
    from cogs.rps_tournament import _tournament

    channel = SimpleNamespace(id=_CHANNEL, send=AsyncMock())
    monkeypatch.setattr(
        _tournament, "create_match_channel", AsyncMock(return_value=channel)
    )
    tournament = _tournament.RpsTournament(
        SimpleNamespace(id=_GUILD),
        channel,
        mode="classic",
        best_of=1,
        on_over=lambda _t: None,
    )
    tournament.stage = _tournament.PLAYING
    monkeypatch.setattr(tournament, "_wind", lambda _match: None)
    monkeypatch.setattr(tournament, "_go_on", AsyncMock())
    monkeypatch.setattr(_tournament, "delete_later", AsyncMock())
    assert await tournament.pair(_member(_P1), _member(_P2))
    assert not PendingMatch(_GUILD, _CHANNEL, _P1, 999).acquire()
    elsewhere = PendingMatch(_GUILD, _CHANNEL + 1, _P1, _P2)
    assert elsewhere.acquire()
    elsewhere.release()
    match = tournament.matches[_CHANNEL]
    await tournament._end_match(match, match.players[0], "done")
    free = PendingMatch(_GUILD, _CHANNEL, _P1, _P2)
    assert free.acquire()
    free.release()


@needs_postgres
@pytest.mark.asyncio
async def test_solo_rps_panels_cannot_bet_the_same_coins_twice(coins, monkeypatch):
    """Two panels, 100 coins, both bet 100 at once: a loss, then a win."""
    from views.rps import solo_play

    refused = AsyncMock()
    monkeypatch.setattr(solo_play, "safe_followup", refused)
    monkeypatch.setattr(solo_play, "safe_edit", AsyncMock(return_value=True))
    monkeypatch.setattr(solo_play, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(solo_play, "_RpsSoloResultView", MagicMock())
    bot_moves = iter(["paper", "scissors"])  # "rock" loses, then wins
    monkeypatch.setattr(solo_play.random, "choice", lambda _moves: next(bot_moves))
    panels = [solo_play._RpsView(_member(_P1), _GUILD, 100) for _ in range(2)]
    await asyncio.gather(
        *(p._play(_press(_channel(AsyncMock())), "rock") for p in panels)
    )
    assert await db.get_coins(_P1, _GUILD) == 0
    assert "You need" in refused.await_args.args[1]
    assert not panels[1]._over  # the refused panel is still usable
    assert not any(item.disabled for item in panels[1].children)


@needs_postgres
@pytest.mark.asyncio
async def test_bet_and_settle_cannot_spend_coins_a_purchase_took(coins):
    """A purchase that commits mid-round must not turn the loss into a free one."""
    from services import economy_service

    async with db.transaction() as conn:
        await economy_service.debit_in_txn(conn, _GUILD, _P1, 80, reason="shop:buy")
        bet = asyncio.create_task(
            economy_service.bet_and_settle(
                _GUILD, _P1, 100, -100, reason="rps:solo_loss"
            )
        )
        await asyncio.sleep(0.2)  # waits on the wallet the purchase holds
    with pytest.raises(economy_service.InsufficientFundsError):
        await bet
    assert await db.get_coins(_P1, _GUILD) == 20


@needs_postgres
@pytest.mark.asyncio
async def test_duel_challenge_can_be_accepted_again_after_loading_fails(
    coins, monkeypatch
):
    from cogs import deathmatch_cog

    real = deathmatch_cog.character_service.duelist
    calls = []

    async def flaky(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise OSError("database gone")
        return await real(*args, **kwargs)

    monkeypatch.setattr(deathmatch_cog.character_service, "duelist", flaky)
    shown = AsyncMock(return_value=True)
    told = AsyncMock()
    monkeypatch.setattr(deathmatch_cog, "safe_edit", shown)
    monkeypatch.setattr(deathmatch_cog, "safe_followup", told)
    cog = deathmatch_cog.Deathmatch(MagicMock())
    view = deathmatch_cog._ChallengeView(
        cog, _member(_P1), _member(_P2), (_P1, _P2)
    )
    view.message = SimpleNamespace(edit=AsyncMock())
    await view._accept(_press(_channel(AsyncMock())), own=False)
    assert not cog.active_duels
    assert "press again" in told.await_args.args[1]
    await view._accept(_press(_channel(AsyncMock())), own=False)
    assert list(cog.active_duels) == [(_P1, _P2)]
    shown.assert_awaited_once()
