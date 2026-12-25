"""The Rock Paper Scissors menu: one list for the variation, and it counts everywhere."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from cogs.rps_tournament._quickplay import run_quickrps_command
from utils.rps_rules import VARIATIONS, variation
from views.games import rps_panel as module
from views.rps.pvp_challenge import _RpsPvpChallengeView
from views.rps.solo_play import _RpsView


def _member(number: int = 1) -> MagicMock:
    member = MagicMock(spec=discord.Member, id=number, bot=False)
    member.mention = f"<@{number}>"
    return member


def _press(user) -> MagicMock:
    press = MagicMock(user=user, guild_id=9)
    press.response.edit_message = AsyncMock()
    press.response.is_done = MagicMock(return_value=False)
    press.response.defer = AsyncMock()
    return press


def _shown(press) -> tuple[discord.Embed, discord.ui.View]:
    kwargs = press.response.edit_message.await_args.kwargs
    return kwargs["embed"], kwargs["view"]


def _button(view, text):
    return next(c for c in view.children if text in (getattr(c, "label", None) or ""))


async def _chosen(key: str):
    user = _member()
    panel = module.RPSPanelView(user)
    select = (
        panel.children[0] if isinstance(panel.children[0], discord.ui.Select) else None
    )
    select = select or next(
        c for c in panel.children if isinstance(c, discord.ui.Select)
    )
    select._values = [key]
    press = _press(user)
    await select.callback(press)
    return user, panel, press


async def test_every_variation_is_in_the_menu():
    panel = module.RPSPanelView(_member())
    select = next(c for c in panel.children if isinstance(c, discord.ui.Select))
    assert [o.value for o in select.options] == list(VARIATIONS)
    assert select.row == 0
    assert all(c.row > 0 for c in panel.children if c is not select)


@pytest.mark.parametrize("key", list(VARIATIONS))
async def test_the_choice_counts_for_every_button(key):
    user, panel, press = await _chosen(key)
    embed, view = _shown(press)
    assert view is panel and variation(key).title in embed.description

    for text in ("Quick Play", "Bet Match", "Challenge", "Rules"):
        press = _press(user)
        await _button(panel, text).callback(press)
        embed, view = _shown(press)
        if text == "Quick Play":
            assert isinstance(view, _RpsView)
            assert len(view.children) == len(variation(key).moves)
        elif text == "Rules":
            assert variation(key).title in embed.title
        else:
            press = _press(user)
            await _button(view, "Back to RPS").callback(press)
            assert _shown(press)[1].mode == key


async def test_a_bet_plays_the_chosen_variation():
    user, panel, _ = await _chosen("storm")
    press = _press(user)
    await _button(panel, "Bet Match").callback(press)
    bets = _shown(press)[1]
    press = _press(user)
    await _button(bets, "25").callback(press)
    game = _shown(press)[1]
    assert (game.mode, game.bet) == ("storm", 25)


async def test_typed(monkeypatch):
    allowed = AsyncMock(return_value=True)
    monkeypatch.setattr("services.member_menu.allows_challenges", allowed)
    monkeypatch.setattr(
        "cogs.rps_tournament._quickplay.global_db.get_coins", AsyncMock(return_value=99)
    )
    author, other = _member(1), _member(2)
    ctx = MagicMock(author=author, send=AsyncMock(), guild=SimpleNamespace(id=9))

    async def sent(*args):
        await run_quickrps_command(ctx, *args)
        return ctx.send.await_args

    assert (await sent(None, None)).kwargs["view"].mode == "classic"
    assert (await sent(None, None, "dragons")).kwargs["view"].mode == "dragons"
    game = (await sent(None, 25, "lizard")).kwargs["view"]
    assert isinstance(game, _RpsView) and (game.mode, game.bet) == ("lizard_spock", 25)
    duel = (await sent(other, None, "9")).kwargs["view"]
    assert isinstance(duel, _RpsPvpChallengeView) and duel.mode == "robots"
    allowed.assert_awaited_once_with(other.id, 9)
    allowed.return_value = False
    blocked = await sent(other, None, "9")
    assert "isn't available" in blocked.args[0] and "view" not in blocked.kwargs
    assert "no such" in (await sent(None, None, "banana")).args[0]
