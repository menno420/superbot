"""The first quest's rules: which steps are offered, and which are done.

Requirement 1 (five steps, read from records, nothing written) and requirement 4
(a switched-off or forbidden game is never offered).
"""

from __future__ import annotations

import inspect
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from services import first_quest
from utils.characters import CHARACTERS
from utils.db import first_quest as first_quest_db

_ALL = frozenset({"mining", "fishing", "creature", "adventure", "deathmatch"})
_PLACES = frozenset({"mining", "fishing", "creature", "adventure"})


def _keys(quest):
    return [step.key for step in quest.steps]


def test_five_steps_in_order_with_one_button_each():
    quest = first_quest.build_quest((), _ALL, places=_PLACES, fight="adventure")
    assert _keys(quest) == ["hero", "mine", "fish", "catch", "fight"]
    assert [step.button for step in quest.steps] == [
        "Hero",
        "Mine",
        "Fish",
        "Catch",
        "Adventure",
    ]
    assert quest.done == 0
    assert quest.next.key == "hero"


def test_done_steps_come_from_the_records_and_next_is_the_first_left():
    quest = first_quest.build_quest(
        {"hero", "fish"},
        _ALL,
        places=_PLACES,
        fight="deathmatch",
    )
    assert quest.done == 2
    assert quest.next.key == "mine"
    assert quest.step("fight").button == "Fight"


def test_everything_done_leaves_nothing_next():
    quest = first_quest.build_quest(
        {"hero", "mine", "fish", "catch", "fight"},
        _ALL,
        places=_PLACES,
        fight="adventure",
    )
    assert quest.next is None


@pytest.mark.parametrize(
    "off, gone",
    [
        ("mining", {"hero", "mine"}),
        ("fishing", {"fish"}),
        ("creature", {"catch"}),
    ],
)
def test_a_game_that_is_off_has_no_step(off, gone):
    quest = first_quest.build_quest(
        (),
        _ALL - {off},
        places=_PLACES,
        fight="adventure",
    )
    assert set(_keys(quest)) == {"hero", "mine", "fish", "catch", "fight"} - gone


def test_a_game_whose_cog_is_not_loaded_has_no_step():
    quest = first_quest.build_quest(
        (),
        _ALL,
        places=_PLACES - {"creature", "adventure"},
        fight="adventure",
    )
    assert _keys(quest) == ["hero", "mine", "fish"]


def test_the_progress_query_only_reads():
    """Nothing new is stored and nothing is paid: one SELECT, no write."""
    source = inspect.getsource(first_quest_db)
    sql = first_quest_db._SQL
    assert sql.lstrip().upper().startswith("SELECT")
    assert not re.search(r"\b(INSERT|UPDATE|DELETE|ALTER|CREATE)\b", sql)
    assert "pool.execute" not in source
    service = inspect.getsource(first_quest)
    for writer in ("economy_service", "award", "grant", "add_game_xp", ".execute("):
        assert writer not in service


async def test_the_query_passes_the_mining_tables_a_text_id(monkeypatch):
    fetch = AsyncMock(return_value={"hero": True, "mine": False, "fish": True})
    monkeypatch.setattr(first_quest_db.pool, "fetchone", fetch)
    assert await first_quest_db.steps_done(7, 99) == {"hero", "fish"}
    assert fetch.await_args.args[1] == (7, 99, "7")


# ---------------------------------------------------------------------------
# What may be used here
# ---------------------------------------------------------------------------


def _interaction(*, guild_id=99, channel_id=5):
    interaction = MagicMock()
    interaction.guild_id = guild_id
    interaction.guild.id = guild_id
    interaction.user.id = 7
    interaction.channel.id = channel_id
    return interaction


def _gates(
    monkeypatch,
    *,
    allowed=True,
    visible=_ALL,
    channel_id: int | None = 5,
):
    preview = AsyncMock(return_value=SimpleNamespace(allowed=allowed))
    resolve = AsyncMock(return_value=SimpleNamespace(visible_subsystems=set(visible)))
    context = SimpleNamespace(channel_id=channel_id)
    monkeypatch.setattr(
        first_quest.command_access,
        "preview_command_access",
        preview,
    )
    monkeypatch.setattr(
        first_quest.governance_service,
        "resolve_visibility",
        resolve,
    )
    monkeypatch.setattr(
        first_quest.GovernanceContext,
        "from_interaction",
        classmethod(lambda cls, _: context),
    )
    return preview, resolve


async def test_open_games_are_what_governance_shows_this_member_here(monkeypatch):
    preview, _ = _gates(monkeypatch, visible={"mining", "fishing"})
    assert await first_quest.open_features(_interaction()) == {"mining", "fishing"}
    asked = preview.await_args.args[0]
    assert (asked.channel_id, asked.reach, asked.is_guild_operator) == (5, None, False)


async def test_a_channel_the_bot_may_not_be_used_in_offers_nothing(monkeypatch):
    _, resolve = _gates(monkeypatch, allowed=False)
    assert await first_quest.open_features(_interaction()) == frozenset()
    resolve.assert_not_awaited()


async def test_a_private_screen_is_asked_about_as_private(monkeypatch):
    preview, _ = _gates(monkeypatch, channel_id=None)
    await first_quest.open_features(_interaction())
    assert preview.await_args.args[0].reach == "private"


async def test_a_check_that_fails_offers_nothing(monkeypatch):
    _gates(monkeypatch)
    monkeypatch.setattr(
        first_quest.governance_service,
        "resolve_visibility",
        AsyncMock(side_effect=RuntimeError("no database")),
    )
    assert await first_quest.open_features(_interaction()) is None


# ---------------------------------------------------------------------------
# The whole look
# ---------------------------------------------------------------------------


def _world(monkeypatch, *, features=_ALL, done=frozenset(), adventure=True):
    monkeypatch.setattr(
        first_quest,
        "open_features",
        AsyncMock(return_value=features),
    )
    monkeypatch.setattr(
        first_quest.db,
        "steps_done",
        AsyncMock(return_value=done)
        if done is not None
        else AsyncMock(side_effect=RuntimeError("down")),
    )
    monkeypatch.setattr(
        first_quest,
        "get_world_entries",
        lambda: [SimpleNamespace(key=key) for key in _PLACES],
    )
    can = AsyncMock(return_value=adventure)
    monkeypatch.setattr(first_quest, "_can_start_adventure", can)
    monkeypatch.setattr(
        first_quest.character_service,
        "sheet",
        AsyncMock(return_value=SimpleNamespace(character=CHARACTERS["warrior"])),
    )
    monkeypatch.setattr(
        first_quest.game_xp_service,
        "world_identity",
        AsyncMock(return_value=SimpleNamespace(global_level=3)),
    )
    return can


async def test_look_says_who_you_are_and_where_you_stand(monkeypatch):
    _world(monkeypatch, done=frozenset({"hero", "mine"}))
    scene = await first_quest.look(_interaction())
    assert scene.chosen
    assert scene.hero is CHARACTERS["warrior"]
    assert scene.level == 3
    assert (scene.quest.done, scene.quest.next.key) == (2, "fish")
    assert scene.quest.step("fight").feature == "adventure"


@pytest.mark.parametrize(
    "features, can_start",
    [(_ALL, False), (_ALL - {"adventure"}, True)],
)
async def test_without_an_adventure_the_fight_is_the_endless_duel(
    monkeypatch,
    features,
    can_start,
):
    _world(monkeypatch, features=features, adventure=can_start)
    scene = await first_quest.look(_interaction())
    assert scene.quest.step("fight").feature == "deathmatch"


async def test_with_neither_there_is_no_fight_step(monkeypatch):
    _world(monkeypatch, features=_ALL - {"deathmatch"}, adventure=False)
    scene = await first_quest.look(_interaction())
    assert scene.quest.step("fight") is None


@pytest.mark.parametrize("features, done", [(None, frozenset()), (_ALL, None)])
async def test_what_cannot_be_read_is_not_guessed(monkeypatch, features, done):
    _world(monkeypatch, features=features, done=done)
    scene = await first_quest.look(_interaction())
    assert scene.quest is None


# ---------------------------------------------------------------------------
# Would "New adventure" work here?
# ---------------------------------------------------------------------------


def _adventure_room(monkeypatch, *, members=True, refusal=None, send=True):
    monkeypatch.setattr(
        first_quest,
        "member_has_perms_or_owner",
        lambda *a, **k: False,
    )
    monkeypatch.setattr(
        first_quest.adventure_config,
        "members_can_start",
        AsyncMock(return_value=members),
    )
    monkeypatch.setattr(
        first_quest.command_reach,
        "public_refusal",
        AsyncMock(return_value=refusal),
    )
    interaction = _interaction()
    interaction.channel.permissions_for.return_value = SimpleNamespace(
        view_channel=True,
        send_messages=send,
        send_messages_in_threads=send,
        embed_links=True,
    )
    return interaction


@pytest.mark.parametrize(
    "kwargs, expected",
    [
        ({}, True),
        ({"members": False}, False),
        ({"refusal": "Not in this channel."}, False),
        ({"send": False}, False),
    ],
)
async def test_the_adventure_step_is_only_offered_where_it_would_start(
    monkeypatch,
    kwargs,
    expected,
):
    interaction = _adventure_room(monkeypatch, **kwargs)
    assert await first_quest._can_start_adventure(interaction) is expected
