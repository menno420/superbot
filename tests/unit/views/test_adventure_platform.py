"""Adventure launcher → private station menu → shared board with bound callbacks."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord
import pytest
from tools.game_sim.workshop import FARMER, GHOST, GUILD, pin

from services.adventure.encounter import Encounter
from views.adventure import platform
from views.adventure.menu import AdventureHomeView
from views.adventure.station import StationView


@pytest.fixture
async def table(monkeypatch):
    game = Encounter(GUILD, (await pin(1, FARMER, ()), await pin(2, GHOST, ())))
    channel = Mock(spec=discord.abc.Messageable, id=99, send=AsyncMock())
    press = SimpleNamespace(
        user=SimpleNamespace(id=1),
        guild=SimpleNamespace(id=GUILD),
        guild_id=GUILD,
        channel_id=channel.id,
        channel=channel,
        permissions=SimpleNamespace(view_channel=True),
    )
    row = dict(
        guild_id=GUILD,
        channel_id=channel.id,
        id=4,
        generation=3,
        status="active",
        host=1,
        guest=2,
        receipt=game.save(),
    )
    session = SimpleNamespace(
        load=AsyncMock(return_value=game),
        commit=AsyncMock(return_value=True),
        reserve=AsyncMock(return_value=True),
    )
    world = SimpleNamespace(
        press=press,
        row=row,
        game=game,
        session=session,
        send=channel.send,
        find=AsyncMock(return_value=None),
        say=AsyncMock(),
        refusal=AsyncMock(return_value=None),
        allowed=AsyncMock(return_value=True),
        manage=AsyncMock(return_value=row),
        problem=Mock(return_value=None),
    )
    monkeypatch.setattr(platform.station, "find", world.find)
    monkeypatch.setattr(platform.station, "manage", world.manage)
    monkeypatch.setattr(platform.station, "Session", Mock(return_value=session))
    monkeypatch.setattr(platform, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(platform, "safe_followup", world.say)
    monkeypatch.setattr(platform.command_reach, "public_refusal", world.refusal)
    monkeypatch.setattr(platform, "is_staff", lambda _: False)
    monkeypatch.setattr(platform, "members_can_start", world.allowed)
    monkeypatch.setattr(platform, "embed_post_problem", world.problem)
    return world


async def options(table):
    home = AdventureHomeView(table.press.user)
    assert {"My characters", "Ticket Engine", "New adventure"} <= {
        b.label for b in home.children
    }
    await home.station.callback(table.press)
    result = table.say.await_args.kwargs
    assert result["ephemeral"]
    return result["view"]


async def test_member_invitation_rechecks_access_and_delivery(table):
    view = await options(table)
    (invite,) = view.children
    table.allowed.return_value = False
    await invite.callback(table.press)
    table.allowed.return_value = True
    table.problem.return_value = "Embeds disabled"
    await invite.callback(table.press)
    table.problem.return_value = None
    table.refusal.return_value = "Channel changed"
    await invite.callback(table.press)
    table.manage.assert_not_awaited()
    table.send.assert_not_awaited()
    table.refusal.return_value = None
    await invite.callback(table.press)
    table.manage.assert_awaited_once_with(
        GUILD, 99, 1, (0, 0), "invite", staff=False, previous=None
    )
    assert "My characters" in table.send.await_args.args[0]
    assert "turnips" not in table.send.await_args.args[0]


async def test_join_board_rechecks_each_access_and_binds_expected_receipt(table):
    table.find.return_value = dict(table.row, status="lobby", guest=None, receipt=None)
    table.press.user.id = 2
    view = await options(table)
    (join,) = view.children
    await join.callback(table.press)
    table.manage.assert_awaited_once_with(
        GUILD, 99, 2, (4, 3), "join", staff=False, previous=None
    )
    board = table.send.await_args.kwargs["view"]
    assert isinstance(board, StationView)
    table.press.user.id = 1
    old = table.game.save()
    assert await board.reserve(table.press, 6, old)
    table.session.reserve.assert_awaited_once_with(1, 6, old)
    table.press.permissions.view_channel = False
    with pytest.raises(ValueError):
        await board.commit(table.press, table.game, old)
    table.session.commit.assert_not_awaited()
    table.press.permissions.view_channel = True
    table.press.channel_id += 1
    with pytest.raises(ValueError):
        await board.load(table.press)


async def test_resume_delivery_failure_and_manual_close_recovery(table):
    table.find.return_value = dict(table.row, status="paused")
    paused = await options(table)
    assert {b.op for b in paused.children} == {"resume", "close"}
    table.send.side_effect = discord.Forbidden(
        SimpleNamespace(status=403, reason="gone"), "gone"
    )
    await paused.run(table.press, "resume")
    assert "/adventure" in table.say.await_args.args[1]
    table.find.return_value = dict(table.row, status="done")
    menu = await options(table)
    await menu.run(table.press, "history")
    reply = table.say.await_args.kwargs
    assert reply["ephemeral"] and "ended early" in reply["embed"].description
    assert "goes next" not in reply["embed"].description
    assert reply["view"].entries
    table.press.user.id = 3
    outside = await options(table)
    assert [b.op for b in outside.children] == ["invite"]
