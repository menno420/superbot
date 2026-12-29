"""A duel between two members, with Discord mocked.

What must stay true: it settles once, in its own server, an equal duel counts for
the leaderboard and one with own gear does not, and no screen is a dead end.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest
from tests.support.acks import one_answer

from cogs import deathmatch_cog as dm
from services.fights.duel import Duel, Duelist
from views.games.deathmatch_panel import _PvpDuelResultView

# ruff: noqa: S101

ANN = SimpleNamespace(id=1, display_name="Ann", mention="<@1>", bot=False)
BO = SimpleNamespace(id=2, display_name="Bo", mention="<@2>", bot=False)


@pytest.fixture
def world(monkeypatch):
    seen = SimpleNamespace(
        xp=AsyncMock(return_value=[]),
        wear=AsyncMock(return_value=["Ann: worn"]),
        board=AsyncMock(),
        cog=dm.Deathmatch(MagicMock()),
    )
    monkeypatch.setattr(dm, "_award_duel_xp", seen.xp)
    monkeypatch.setattr(dm, "_tick_duel_gear_wear", seen.wear)
    seen.cog.update_leaderboard = seen.board
    return seen


def _view(world, *, own: bool = False) -> dm._DuelView:
    duel = Duel(Duelist(1, "Ann", "mage"), Duelist(2, "Bo", "warrior"))
    world.cog.active_duels[(1, 2)] = duel
    view = dm._DuelView(world.cog, duel, (ANN, BO), (1, 2), guild_id=42, own=own)
    view.message = AsyncMock()
    return view


def _interaction(view, user, move: str) -> tuple[MagicMock, discord.ui.Button]:
    button = next(c for c in view.children if c.move == move)
    interaction = MagicMock(spec=discord.Interaction)
    interaction.user, interaction.guild_id = user, 42
    interaction.data = {"custom_id": button.custom_id}
    interaction.message = AsyncMock()
    interaction.response = MagicMock(
        edit_message=AsyncMock(), send_message=AsyncMock()
    )
    return one_answer(interaction), button


async def _press(view, user, move: str) -> MagicMock:
    interaction, button = _interaction(view, user, move)
    if await view.interaction_check(interaction):
        await button.callback(interaction)
    return interaction


def _shown(interaction) -> dict:
    return interaction.response.edit_message.await_args.kwargs


async def test_both_choose_in_secret_and_then_it_happens(world):
    view = _view(world)
    first = await _press(view, ANN, "attack")
    text = _shown(first)["embed"].description
    assert "**Ann** ✅" in text and "Waiting for <@2>" in text
    assert "ttack" not in text  # nobody sees what Ann chose
    second = await _press(view, BO, "defend")
    text = _shown(second)["embed"].description
    assert "raised guard" in text and view.duel.round == 2
    assert "<@1> and <@2>" in text


async def test_who_may_not_press_hears_why_and_the_clock_goes_on(world):
    view = _view(world)
    stranger = SimpleNamespace(id=9)
    assert "not your duel" in (
        await _press(view, stranger, "attack")
    ).response.send_message.await_args.args[0]
    await _press(view, ANN, "special")
    again = await _press(view, ANN, "defend")
    assert "already chose" in again.response.send_message.await_args.args[0]
    await _press(view, BO, "defend")
    rests = await _press(view, ANN, "special")
    assert "in 3 rounds" in rests.response.send_message.await_args.args[0]
    assert view.duel.choices == {}


@pytest.mark.parametrize("own", [False, True])
async def test_the_end_settles_once_and_leads_on(world, own):
    view = _view(world, own=own)
    view.duel.fighters[1].health = 1
    await _press(view, ANN, "attack")
    last = await _press(view, BO, "trick")
    shown = _shown(last)
    assert "<@1> **wins!**" in shown["embed"].description
    assert isinstance(shown["view"], _PvpDuelResultView)
    world.xp.assert_awaited_once_with(42, ANN, BO, winner=ANN)
    if own:
        world.board.assert_not_awaited()
        world.wear.assert_awaited_once_with(42, ANN, BO)
        assert "Ann: worn" in shown["embed"].description
    else:
        world.board.assert_awaited_once_with(winner_id=1, loser_id=2, guild_id=42)
        world.wear.assert_not_awaited()
    assert world.cog.active_duels == {}
    await view.on_timeout()
    late = await _press(view, BO, "attack")
    assert "over" in late.response.send_message.await_args.args[0]
    assert world.xp.await_count == 1


async def test_two_last_presses_at_once_play_one_round(world):
    view = _view(world)
    view.duel.fighters[0].health = view.duel.fighters[1].health = 1
    pressed = [_interaction(view, who, "attack") for who in (ANN, BO)]
    await asyncio.gather(*(button.callback(press) for press, button in pressed))
    assert view.duel.round == 2
    assert world.xp.await_count == 1
    # The last picture is the result, not an older round.
    assert "over" in _shown(pressed[1][0])["embed"].title


async def test_a_draw_counts_for_nobody(world):
    view = _view(world)
    view.duel.fighters[0].health = view.duel.fighters[1].health = 1
    await _press(view, ANN, "attack")
    last = await _press(view, BO, "attack")
    assert "draw" in _shown(last)["embed"].description
    world.board.assert_not_awaited()
    world.xp.assert_awaited_once_with(42, ANN, BO, winner=None)


async def test_who_does_not_choose_in_time_loses(world):
    view = _view(world)
    await _press(view, ANN, "attack")
    await view.on_timeout()
    world.board.assert_awaited_once_with(winner_id=1, loser_id=2, guild_id=42)
    shown = view.message.edit.await_args.kwargs
    assert "<@2> took too long" in shown["embed"].description
    assert isinstance(shown["view"], _PvpDuelResultView)


async def test_when_nobody_chooses_nobody_wins(world):
    view = _view(world, own=True)
    await view.on_timeout()
    world.board.assert_not_awaited()
    world.wear.assert_not_awaited()
    assert world.cog.active_duels == {}


async def test_the_result_is_stored_for_its_own_server():
    cog = dm.Deathmatch(MagicMock())
    with (
        patch.object(dm.db, "update_deathmatch", AsyncMock()) as wrote,
        patch.object(dm.score_service, "add", AsyncMock()),
    ):
        await cog.update_leaderboard(winner_id=1, loser_id=2, guild_id=99)
    wrote.assert_awaited_once_with(1, 2, 99)


async def test_own_gear_brings_stats_and_equal_brings_none(monkeypatch):
    from services import character_service as service
    from utils.equipment import EffectiveStats

    monkeypatch.setattr(service.db, "get_character", AsyncMock(return_value=("mage", 1)))
    monkeypatch.setattr(service.db, "get_stat_points", AsyncMock(return_value={}))
    stats = EffectiveStats(damage=5)
    monkeypatch.setattr(service, "stats_of", AsyncMock(return_value=stats))
    monkeypatch.setattr(service.db, "get_skills", AsyncMock(return_value={"titan": 1}))
    monkeypatch.setattr(
        service.db, "get_taken_moves", AsyncMock(return_value=("drain", "gone"))
    )
    own = await service.duelist(1, 2, "Ann", own=True)
    equal = await service.duelist(1, 2, "Ann", own=False)
    assert (own.character, own.stats, own.spell) == ("mage", stats, 1)
    assert own.perks["hit"] == 4 and own.learned == ("drain",)
    assert (equal.character, equal.stats, equal.spell) == ("mage", EffectiveStats(), 0)
    assert (equal.perks, equal.learned) == ({}, ())


# ------------------------------------------------------- challenge and rematch


def _member(id_: int) -> MagicMock:
    who = MagicMock(spec=discord.Member)
    who.id, who.display_name, who.mention, who.bot = id_, f"P{id_}", f"<@{id_}>", False
    return who


def _plain(user) -> MagicMock:
    interaction = MagicMock(spec=discord.Interaction)
    interaction.user, interaction.guild_id = user, 0
    interaction.message = AsyncMock()
    interaction.response = MagicMock(
        edit_message=AsyncMock(), send_message=AsyncMock()
    )
    return one_answer(interaction)


async def test_a_refused_or_forgotten_challenge_leads_on(world):
    view = dm._ChallengeView(world.cog, ANN, BO, (1, 2))
    press = _plain(BO)
    await next(c for c in view.children if "Decline" in c.label).callback(press)
    assert isinstance(_shown(press)["view"], _PvpDuelResultView)
    assert view.is_finished()
    view = dm._ChallengeView(world.cog, ANN, BO, (1, 2))
    view.message = AsyncMock()
    await view.on_timeout()
    assert isinstance(
        view.message.edit.await_args.kwargs["view"], _PvpDuelResultView
    )


async def test_a_rematch_is_a_new_challenge_for_the_duelists_only(world, monkeypatch):
    monkeypatch.setattr("services.member_menu.storage.get_preference", AsyncMock(return_value=None))
    one, two = _member(1), _member(2)
    view = _PvpDuelResultView(world.cog, one, two)
    assert await view.interaction_check(_plain(two))
    assert not await view.interaction_check(_plain(_member(9)))
    press = _plain(two)
    press.guild_id = 42
    await next(c for c in view.children if "Rematch" in (c.label or "")).callback(press)
    asked = _shown(press)["view"]
    assert isinstance(asked, dm._ChallengeView)
    assert (asked.challenger, asked.opponent) == (two, one)


# ------------------------------------------------------------- learned moves


def _with_moves(world) -> dm._DuelView:
    duel = Duel(Duelist(1, "Ann", "mage", learned=("drain",)), Duelist(2, "Bo", "warrior"))
    world.cog.active_duels[(1, 2)] = duel
    view = dm._DuelView(world.cog, duel, (ANN, BO), (1, 2), guild_id=42, own=True)
    view.message = AsyncMock()
    return view


async def _open(view, user):
    interaction, _ = _interaction(view, user, "special")
    allowed = await view.interaction_check(interaction)
    sent = interaction.followup.send.await_args
    return allowed, sent and sent.kwargs


async def test_who_learned_moves_chooses_in_private_and_it_costs_no_time(world):
    view = _with_moves(world)
    allowed, sent = await _open(view, ANN)
    # Refused as a press on the duel, so the clock was not started again.
    assert not allowed and sent["ephemeral"] and view.duel.choices == {}
    picker = sent["view"]
    assert [b.label for b in picker.children] == ["Fireball", "Drain"]
    assert (await _open(view, BO))[0]  # the other one just makes the move

    press = MagicMock(spec=discord.Interaction)
    press.user, press.response = ANN, MagicMock(edit_message=AsyncMock())
    await picker.children[1].callback(press)
    assert view.duel.choices == {1: "drain"}
    assert "Drain" in press.response.edit_message.await_args.kwargs["content"]
    await _press(view, BO, "attack")
    assert "Drain" in view.duel.lines[0] and view.duel.round == 2


async def test_an_old_choice_of_moves_does_nothing_in_a_later_round(world):
    view = _with_moves(world)
    _, sent = await _open(view, ANN)
    await _press(view, ANN, "attack")
    await _press(view, BO, "attack")
    press = MagicMock(spec=discord.Interaction)
    press.user, press.response = ANN, MagicMock(edit_message=AsyncMock())
    await sent["view"].children[0].callback(press)
    assert view.duel.choices == {}
    assert "over" in press.response.edit_message.await_args.kwargs["content"]


async def test_cancelled_final_award_releases_duel(world):
    view = _view(world)
    view.duel.fighters[1].health = 1
    await _press(view, ANN, "attack")
    world.xp.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await _press(view, BO, "trick")
    assert not world.cog.active_duels
    await view.on_timeout()
    world.board.assert_not_awaited()


async def test_challenge_timeout_closes_before_late_accept(world, monkeypatch):
    invite = dm._ChallengeView(world.cog, ANN, BO, (1, 2))
    invite.message = AsyncMock()
    monkeypatch.setattr(dm, "safe_defer", AsyncMock())
    monkeypatch.setattr(dm.character_service, "duelist", AsyncMock(side_effect=AssertionError))
    await invite.on_timeout()
    await invite._accept(MagicMock(), own=False)
    assert not world.cog.active_duels


@pytest.mark.parametrize("shown", [True, False])
async def test_concurrent_invitations_and_failed_open(world, monkeypatch, shown):
    monkeypatch.setattr(dm, "safe_defer", AsyncMock())
    monkeypatch.setattr(dm, "safe_followup", AsyncMock())
    monkeypatch.setattr(dm, "safe_edit", AsyncMock(return_value=shown))
    monkeypatch.setattr(dm.character_service, "duelist", AsyncMock(side_effect=lambda gid, uid, name, **_: Duelist(uid, name)))
    monkeypatch.setattr("services.settings_resolution.resolve_value", AsyncMock(return_value=60))

    async def accept():
        invite = dm._ChallengeView(world.cog, ANN, BO, (1, 2))
        press = MagicMock(guild_id=42, original_response=AsyncMock())
        await invite._accept(press, own=False)

    await asyncio.gather(accept(), accept())
    assert len(world.cog.active_duels) == int(shown)
    if shown:
        assert sum(isinstance(c.kwargs["view"], dm._DuelView) for c in dm.safe_edit.await_args_list) == 1


@pytest.mark.asyncio
async def test_award_order_avoids_deadlocks_but_notes_keep_challenge_order(monkeypatch):
    from contextlib import nullcontext

    monkeypatch.setattr(dm.db, "transaction", lambda: nullcontext(object()))
    awards = [
        SimpleNamespace(leveled_up=True, note="first"),
        SimpleNamespace(leveled_up=True, note="second"),
    ]
    grant = AsyncMock(side_effect=awards)
    emit = AsyncMock()
    monkeypatch.setattr(dm.game_xp_service, "award", grant)
    monkeypatch.setattr(dm.game_xp_service, "emit_award_events", emit)
    notes = await dm._award_duel_xp(42, BO, ANN, winner=BO)
    assert [(c.args[1], c.kwargs["action"]) for c in grant.await_args_list] == [
        (ANN.id, "duel"), (BO.id, "duel_win")
    ]
    assert [c.args[0] for c in emit.await_args_list] == awards[::-1]
    assert notes == ["Bo: second", "Ann: first"]
