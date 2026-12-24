"""The screens of an endless run of duels, with Discord mocked."""

from __future__ import annotations

import asyncio
import random
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services import game_run_service, quiz_service
from services.fights.duel import Duelist
from services.quiz.levels import HARD, NORMAL
from views.games import deathmatch_run as screens
from views.games.deathmatch_panel import DeathmatchPanelView

# ruff: noqa: S101


class _Screen:
    """What is on the message now."""

    def __init__(self) -> None:
        self.edits: list[dict] = []

    def press(self, uid: int = 1) -> MagicMock:
        interaction = MagicMock(spec=discord.Interaction)
        interaction.user = MagicMock(id=uid, display_name="Ann")
        interaction.guild_id = 42
        interaction.client = MagicMock(user=MagicMock(id=999, display_name="Bot"))
        done = {"value": False}

        async def _respond(*_a, **_k):
            done["value"] = True

        async def _edit(**fields):
            self.edits.append(fields)
            await asyncio.sleep(0)  # another click can come in here

        interaction.response = MagicMock(defer=AsyncMock(side_effect=_respond))
        interaction.response.is_done = lambda: done["value"]
        interaction.edit_original_response = AsyncMock(side_effect=_edit)
        return interaction

    @property
    def view(self) -> discord.ui.View:
        return self.edits[-1]["view"]

    @property
    def text(self) -> str:
        return self.edits[-1]["embed"].description

    @property
    def labels(self) -> list[str]:
        return [c.label for c in self.view.children]

    async def click(self, label: str) -> None:
        button = next(c for c in self.view.children if c.label == label)
        await button.callback(self.press())


@pytest.fixture
def kept():
    with (
        patch.object(game_run_service, "best", AsyncMock(return_value={2: 1})),
        patch.object(
            game_run_service, "keep_best", AsyncMock(return_value=True)
        ) as keep,
        patch.object(quiz_service, "saved_level", AsyncMock(return_value=NORMAL)),
        patch.object(quiz_service, "save_level", AsyncMock()) as level,
        patch.object(screens.pictures, "may_attach", lambda *_a: False),
        patch.object(
            screens.character_service,
            "duelist",
            AsyncMock(return_value=Duelist(1, "Ann", "warrior")),
        ),
    ):
        keep.level = level
        with patch.object(screens, "_LOOK_SECONDS", 0):
            yield keep


async def _started(level: str | None = None) -> _Screen:
    screen = _Screen()
    await DeathmatchPanelView(MagicMock(id=1)).btn_endless.callback(screen.press())
    if level:
        await screen.click(level)
    await screen.click("Start")
    return screen


def _duel(screen) -> object:
    return screen.view.run.duel


@pytest.mark.asyncio
async def test_from_the_panel_to_a_new_record(kept):
    screen = _Screen()
    await DeathmatchPanelView(MagicMock(id=1)).btn_endless.callback(screen.press())
    assert "20 seconds per turn · 2 lives" in screen.text
    assert "Your record: 1 beaten" in screen.text
    await screen.click("Hard")
    assert "12 seconds per turn" in screen.text
    await screen.click("Normal")
    await screen.click("Start")
    kept.level.assert_awaited_once_with(42, 1, NORMAL)
    assert "Opponent 1" in screen.text and "❤️❤️" in screen.text

    for number in (1, 2):
        _duel(screen).fighters[1].health = 1
        await screen.click("Attack")
        assert f"You beat opponent {number}!" in screen.text
        assert kept.await_args.args == (42, 1, "deathmatch", NORMAL, number)
        await screen.click("Next opponent")
    assert "Opponent 3" in screen.text

    for left in ("❤️🖤", None):
        _duel(screen).fighters[0].health = 1
        screen.view.run.rules.mood.winding_up = True
        await screen.click("Attack")
        if left:
            assert left in screen.text
            await screen.click("Try again")
            assert "Opponent 3" in screen.text
    assert "2 beaten" in screen.text
    assert "New record on Normal!** It was 1." in screen.text
    assert {"Play again", "Other level", "↩ Games"} <= set(screen.labels)

    await screen.click("Play again")
    assert "Opponent 1" in screen.text and "0 beaten" in screen.text


@pytest.mark.asyncio
async def test_a_double_click_plays_one_turn(kept):
    screen = await _started()
    view = screen.view
    turns = []
    random.seed(1)
    with patch.object(
        view.run.rules, "turn", side_effect=lambda *_a: turns.append(1)
    ):
        attack = next(c for c in view.children if c.label == "Attack")
        await asyncio.gather(
            attack.callback(screen.press()), attack.callback(screen.press())
        )
    assert len(turns) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("second", ["Play again", "Other level"])
async def test_two_presses_at_once_start_one_run(kept, second):
    """The turn clock of a lost run would paint "Too slow" over the other."""

    def _slow(screen) -> MagicMock:
        press = screen.press()
        answer = press.response.defer.side_effect

        async def _defer(*args, **kwargs):
            await asyncio.sleep(0)
            await answer(*args, **kwargs)

        press.response.defer.side_effect = _defer
        return press

    async def _together(screen, *labels) -> int:
        buttons = {c.label: c for c in screen.view.children}
        before = len(screen.edits)
        await asyncio.gather(*(buttons[x].callback(_slow(screen)) for x in labels))
        return len(screen.edits) - before

    screen = _Screen()
    await DeathmatchPanelView(MagicMock(id=1)).btn_endless.callback(screen.press())
    assert await _together(screen, "Start", "Start") == 1
    await screen.click("Stop")
    assert await _together(screen, "Play again", second) == 1


@pytest.mark.asyncio
async def test_a_press_that_discord_refused_can_be_tried_again(kept):
    async def _refused(label: str) -> None:
        press = screen.press()
        press.response.defer.side_effect = discord.NotFound(
            MagicMock(status=404, reason="x"), "expired"
        )
        button = next(c for c in screen.view.children if c.label == label)
        await button.callback(press)

    screen = _Screen()
    await DeathmatchPanelView(MagicMock(id=1)).btn_endless.callback(screen.press())
    await _refused("Start")
    await screen.click("Start")
    assert "Opponent 1" in screen.text
    await screen.click("Stop")
    await _refused("Play again")
    await screen.click("Play again")
    assert "Opponent 1" in screen.text


@pytest.mark.asyncio
async def test_a_double_click_on_next_does_not_stop_the_run(kept):
    # Chat is lined up at the bottom: Next must not be where Stop comes.
    screen = await _started()
    last = max(c.row or 0 for c in screen.view.children)
    assert [c.label for c in screen.view.children if (c.row or 0) == last] == ["Stop"]
    _duel(screen).fighters[1].health = 1
    await screen.click("Attack")
    assert screen.labels == ["Stop", "Next opponent"]


@pytest.mark.asyncio
async def test_mashing_attack_does_not_skip_the_result(kept):
    screen = await _started()
    await screen.click("Stop")
    with patch.object(screens, "_LOOK_SECONDS", 60):
        await screen.click("Play again")
        assert "0 beaten" in screen.text and "Play again" in screen.labels
    await screen.click("Play again")
    assert "Opponent 1" in screen.text


@pytest.mark.asyncio
async def test_too_slow_costs_a_life_and_an_old_button_does_nothing(kept):
    screen = await _started("Hard")
    fight = screen.view
    assert fight.timeout == HARD.seconds(20)
    await fight.on_timeout()
    assert "Too slow" in screen.text and "❤️🖤" in screen.text
    shown = len(screen.edits)
    await next(c for c in fight.children if c.label == "Attack").callback(
        screen.press()
    )
    assert len(screen.edits) == shown
    await screen.click("Try again")
    await screen.view.on_timeout()
    assert "0 beaten" in screen.text and "record" not in screen.text
    kept.assert_not_awaited()


@pytest.mark.asyncio
async def test_stopping_and_walking_away_show_the_score(kept):
    screen = await _started()
    _duel(screen).fighters[1].health = 1
    await screen.click("Attack")
    await screen.view.on_timeout()
    assert "nothing happened" in screen.text and "1 beaten" in screen.text
    screen = await _started()
    await screen.click("Stop")
    assert "You stopped" in screen.text


@pytest.mark.asyncio
async def test_the_result_has_a_picture_where_that_is_allowed(kept):
    with (
        patch.object(screens.pictures, "may_attach", lambda *_a: True),
        patch.object(screens.pictures, "load_style", AsyncMock(return_value="auto")),
        patch.object(screens.pictures, "avatar", AsyncMock(return_value=None)),
    ):
        screen = await _started()
        _duel(screen).fighters[1].health = 1
        await screen.click("Attack")
        await screen.click("Stop")
        assert screen.edits[-1]["attachments"]
        await screen.click("Play again")
        assert screen.edits[-1]["attachments"] == []
