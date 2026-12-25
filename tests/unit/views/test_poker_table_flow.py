"""A poker table with real presses: seats, clocks, second presses, closing."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from tests.support.acks import one_answer

from utils.poker.engine import Action
from views.casino import poker_table as module
from views.casino.poker_table import (
    PokerEndView,
    PokerHandView,
    PokerLobbyView,
    launch_table,
)

ANN = SimpleNamespace(id=1, display_name="Ann", name="Ann")
BOB = SimpleNamespace(id=2, display_name="Bob", name="Bob")


def _press(user, *, private: bool = False) -> MagicMock:
    press = MagicMock(spec=discord.Interaction, user=user)
    press.message = MagicMock()
    press.message.flags.ephemeral = private
    press.response = MagicMock(edit_message=AsyncMock())
    seat = MagicMock(edit=AsyncMock())
    press.seat = seat
    press.response.send_message = AsyncMock(return_value=seat)
    press.original_response = AsyncMock(return_value=seat)
    done = press.response.send_message
    press = one_answer(press)

    async def send(**kwargs):
        await done(**kwargs)
        return seat

    press.followup.send = AsyncMock(side_effect=send)
    return press


@pytest.fixture
async def table():
    module._tables.clear()
    channel = MagicMock(send=AsyncMock(return_value=MagicMock(edit=AsyncMock())))
    made = await launch_table(MagicMock(), channel, 10, ANN)
    assert made is not None
    yield made
    made.ended = True
    made._cancel_turn()
    module._tables.clear()


def _shown(table) -> discord.ui.View | None:
    return table.public_message.edit.await_args.kwargs["view"]


async def _started(table):
    await table.add_player(_press(BOB))
    start = _press(ANN)
    await table.start(start)
    return start


async def test_the_lobby_keeps_its_buttons_after_a_join(table):
    await table.add_player(_press(BOB))
    assert isinstance(_shown(table), PokerLobbyView)
    assert not _shown(table).is_finished()


async def test_the_host_gets_cards_at_the_start(table):
    start = await _started(table)
    sent = start.response.send_message.await_args.kwargs
    assert sent["ephemeral"] is True
    assert any(f.name == "Your cards" for f in sent["embed"].fields)
    assert isinstance(_shown(table), PokerHandView)


async def test_an_idle_turn_goes_on_and_is_shown(table, monkeypatch):
    monkeypatch.setattr(module, "TURN_SECONDS", 0.02)
    await _started(table)
    await asyncio.sleep(0.3)  # both only wait: the hand comes to its end
    assert table.game.is_hand_over
    assert isinstance(_shown(table), PokerEndView)


async def test_a_second_press_does_not_play_the_next_turn(table):
    await _started(table)
    current = table.game.current_player
    user = ANN if current.user_id == ANN.id else BOB
    before = len(table.game.log)
    first, second = _press(user, private=True), _press(user, private=True)
    await asyncio.gather(
        table.handle_action(first, Action.CALL),
        table.handle_action(second, Action.CALL),
    )
    assert len(table.game.log) == before + 1
    assert "not your turn" in str(second.response.send_message.await_args)


async def test_start_twice_plays_one_hand(table):
    await table.add_player(_press(BOB))
    await asyncio.gather(table.start(_press(ANN)), table.start(_press(ANN)))
    assert table.game.hand_number == 1


async def test_a_lobby_nobody_uses_frees_the_channel(table):
    await table._view.on_timeout()
    assert module.get_table(10) is None
    assert _shown(table) is None


async def test_an_old_view_does_not_close_the_table(table):
    old = table._view
    await _started(table)
    await old.on_timeout()
    assert not table.ended


async def test_leaving_on_the_shared_message_answers_privately(table):
    await table.add_player(_press(BOB))
    leave = _press(BOB)
    await table.remove_player(leave)
    leave.response.edit_message.assert_not_awaited()
    assert leave.response.send_message.await_args.kwargs["ephemeral"] is True


async def test_the_host_leaves_and_the_last_one_closes(table):
    await table.add_player(_press(BOB))
    await table.remove_player(_press(ANN))
    assert table.host is BOB
    await table.remove_player(_press(BOB))
    assert table.ended and module.get_table(10) is None


async def test_my_cards_only_for_players(table):
    await _started(table)
    stranger = _press(SimpleNamespace(id=9, display_name="Cy", name="Cy"))
    await table.show_cards(stranger)
    assert "not playing" in stranger.response.send_message.await_args.args[0]
    again = _press(BOB)
    await table.show_cards(again)
    assert again.response.send_message.await_args.kwargs["embed"].title


async def test_a_table_that_cannot_be_posted_is_not_kept():
    module._tables.clear()
    error = discord.Forbidden(MagicMock(status=403, reason="no"), "no")
    channel = MagicMock(send=AsyncMock(side_effect=error))
    with pytest.raises(discord.Forbidden):
        await launch_table(MagicMock(), channel, 11, ANN)
    assert module.get_table(11) is None
