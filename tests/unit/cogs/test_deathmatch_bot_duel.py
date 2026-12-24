"""Duels with the bot: they end once, and never count for anything.

* No leaderboard, XP or gear wear, so nobody can farm the bot.
* ``!deathmatch @bot`` stays refused; the panel's Fight Bot is the way in.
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


def _player(id_: int = 100, name: str = "Player") -> SimpleNamespace:
    return SimpleNamespace(
        id=id_,
        display_name=name,
        mention=f"<@{id_}>",
        bot=False,
    )


def _bot_user(id_: int = 999, name: str = "Bot") -> SimpleNamespace:
    return SimpleNamespace(
        id=id_,
        display_name=name,
        mention=f"<@{id_}>",
        bot=True,
    )


def _stub_interaction(player: SimpleNamespace) -> MagicMock:
    interaction = MagicMock(spec=discord.Interaction)
    interaction.user = player
    interaction.response = MagicMock()
    interaction.response.edit_message = AsyncMock()
    interaction.response.send_message = AsyncMock()
    interaction.message = MagicMock(id=444)
    return interaction


def _view(hp: int = 100):
    from services.fights.duel import Duel, Duelist
    from views.games.deathmatch_panel import _BotDuelView

    duel = Duel(Duelist(100, "Player", "warrior"), Duelist(999, "Bot"))
    duel.fighters[1].health = hp
    view = _BotDuelView(_player(100), duel)
    view.message = MagicMock(edit=AsyncMock())
    return view


async def _press(view, label: str) -> MagicMock:
    button = next(c for c in view.children if (c.label or "").startswith(label))
    interaction = _stub_interaction(_player(100))
    await button.callback(interaction)
    return interaction


async def test_a_bot_duel_is_played_to_the_end_and_writes_nothing():
    view = _view()
    with (
        patch("utils.db.update_deathmatch", new_callable=AsyncMock) as wrote,
        patch("services.game_xp_service.award", new_callable=AsyncMock) as xp,
    ):
        for _ in range(30):
            press = await _press(view, "Attack")
            if view.duel.is_over:
                break
        shown = press.response.edit_message.await_args.kwargs
    assert view.duel.is_over and view.is_settled and view.is_finished()
    assert "over" in shown["embed"].title and shown["view"] is not view
    wrote.assert_not_called()
    xp.assert_not_called()


async def test_a_special_move_shows_its_name_and_that_it_rests():
    view = _view()
    await _press(view, "Shield wall")
    resting = next(c for c in view.children if "Shield wall" in c.label)
    assert resting.disabled and "in 3" in resting.label


async def test_a_finished_bot_duel_is_settled_once():
    view = _view(hp=1)
    view.duel.fighters[1].rest = 3
    with patch("services.fights.minds.duelist", return_value="attack"):
        await _press(view, "Attack")
        late = await _press_quietly(view)
    late.response.edit_message.assert_not_called()
    await view.on_timeout()
    view.message.edit.assert_not_called()


async def _press_quietly(view) -> MagicMock:
    """A second click on the last picture is told that it is too late."""
    return await _press(view, "Attack")


async def test_a_timeout_shows_the_way_on():
    view = _view()
    await view.on_timeout()
    shown = view.message.edit.await_args.kwargs
    assert "did not choose" in shown["embed"].description
    assert any("again" in (c.label or "") for c in shown["view"].children)


async def test_the_bot_fights_with_your_gear():
    from services.fights.duel import Duelist
    from utils.equipment import EffectiveStats
    from views.games import deathmatch_panel as panel

    me = Duelist(100, "Player", "mage", EffectiveStats(damage=9), 2)
    press = one_answer(_stub_interaction(_player(100)))
    press.guild_id, press.client = 1, MagicMock(user=_bot_user())
    with patch.object(
        panel.character_service, "duelist", AsyncMock(return_value=me)
    ) as mine:
        await panel.start_bot_duel(press)
    assert mine.await_args.kwargs == {"own": True}
    view = press.response.edit_message.await_args.kwargs["view"]
    one, two = view.duel.duelists
    assert (two.stats, two.spell) == (one.stats, one.spell)


# ---------------------------------------------------------------------------
# Existing !deathmatch @bot rejection unchanged
# ---------------------------------------------------------------------------


def test_can_challenge_human_rejects_bot_opponent():
    """The extracted ``can_challenge_human`` check rejects bot
    opponents — same behaviour as the command body's pre-PR-6 inline
    check at ``cogs/deathmatch_cog.py:274``.
    """
    from cogs.deathmatch.actions import can_challenge_human

    author = _player(100)
    bot = _bot_user(999)
    error = can_challenge_human(author, bot)  # type: ignore[arg-type]
    assert error is not None
    assert "bot" in error.lower()


def test_can_challenge_human_rejects_self_target():
    from cogs.deathmatch.actions import can_challenge_human

    author = _player(100)
    error = can_challenge_human(author, author)  # type: ignore[arg-type]
    assert error is not None
    assert "yourself" in error.lower()


def test_can_challenge_human_accepts_valid_pair():
    from cogs.deathmatch.actions import can_challenge_human

    author = _player(100)
    opponent = _player(200, "Other")
    assert can_challenge_human(author, opponent) is None  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Panel returns a non-empty view
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_deathmatch_cog_build_help_menu_view_returns_panel():
    """The cog hook now returns the new panel (no longer an empty
    discord.ui.View()).
    """
    from cogs.deathmatch_cog import Deathmatch
    from views.games.deathmatch_panel import DeathmatchPanelView

    cog = Deathmatch(MagicMock())
    embed, view = await cog.build_help_menu_view(_stub_interaction(_player()))
    assert isinstance(view, DeathmatchPanelView)
    assert "Deathmatch" in (embed.title or "")
    buttons = [c for c in view.children if isinstance(c, discord.ui.Button)]
    assert len(buttons) >= 3, (
        f"Expected at least Fight Bot / Challenge Player / Rules "
        f"buttons; got {len(buttons)}: {[b.label for b in buttons]}"
    )
