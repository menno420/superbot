"""My SuperBot: only yours, only what you may open, and it opens when a part fails."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services import my_superbot
from services.member_menu import Choices
from services.my_superbot import Collection, Group, Home
from utils.db import economy
from utils.member_card import MemberFacts
from views.profile import home

ALL = {
    "hub:games": "Games",
    "hub:economy": "Economy",
    "game:adventure": "Adventures",
    "game:fishing": "Fishing",
    "game:creature": "Creatures",
}
ME = MemberFacts("Ada", level=12, xp=620, xp_needed=1000)


@pytest.fixture
def world():
    state = SimpleNamespace(
        saved=Choices(),
        log={"minnow": 3},
        claims=AsyncMock(return_value=(0, 0)),
        mine=AsyncMock(return_value=[]),
        facts=AsyncMock(return_value=(ME, False)),
        creatures=AsyncMock(return_value={}),
    )

    async def choices(*_ids):
        if isinstance(state.saved, Exception):
            raise state.saved
        return state.saved

    with (
        patch.object(my_superbot.member_menu, "choices", choices),
        patch.object(my_superbot, "last_claims", state.claims),
        patch.object(my_superbot.adventure_service, "mine", state.mine),
        patch.object(my_superbot.member_card_service, "facts", state.facts),
        patch.object(
            my_superbot.db,
            "get_fishing_log",
            AsyncMock(side_effect=lambda *_: state.log),
        ),
        patch.object(
            my_superbot.db,
            "get_fishing_records",
            AsyncMock(return_value={"minnow": 0.18, "gone fish": 99.0}),
        ),
        patch.object(my_superbot.db, "get_game_xp", AsyncMock(return_value={})),
        patch.object(my_superbot.db, "get_creature_collection", state.creatures),
    ):
        yield state


def _member():
    return MagicMock(
        spec=discord.Member, id=5, display_name="Ada", guild=MagicMock(id=1)
    )


def _labels(view):
    return {getattr(item, "label", None) for item in view.children}


async def test_it_opens_with_your_own_things(world):
    world.saved = Choices(pins=("game:fishing", "hub:gone"))
    about = await my_superbot.gather(_member(), ALL)
    world.facts.assert_awaited_once()
    assert world.facts.await_args.kwargs == {"private": True}
    assert about.ready == ["🎁 Your daily reward", "💼 Work"]
    assert about.favourites == {"game:fishing": "Fishing"}
    embed = home.home_embed(_member(), about)
    assert "Level 12" in embed.description
    assert "620 of 1,000 XP" in embed.description
    text = {field.name: field.value for field in embed.fields}
    assert "1 of 32" in text["Your collections"]
    assert "Creatures" not in text["Your collections"]  # not started: not a chore
    assert "Nothing started yet" not in text


async def test_what_is_off_or_hidden_is_not_read_nor_named(world):
    about = await my_superbot.gather(_member(), {"hub:economy": "Economy"})
    assert about.collections == [] and about.adventures == []
    world.mine.assert_not_awaited()

    world.saved = Choices(hidden=("game:fishing", "hub:economy"))
    about = await my_superbot.gather(_member(), ALL)
    assert about.ready == []
    assert [one.game for one in about.collections] == ["game:creature"]
    page = await my_superbot.collections(5, 1, ALL)
    assert [one.game for one in page] == ["game:creature"]

    world.saved = Choices(hidden=("hub:games",))
    about = await my_superbot.gather(_member(), ALL)
    assert about.collections == [] and about.adventures == []


async def test_unknown_choices_name_nothing(world):
    world.saved = RuntimeError()
    about = await my_superbot.gather(_member(), ALL)
    assert about.about == ME
    assert not (about.collections or about.ready or about.adventures)


async def test_a_part_that_fails_is_left_out(world):
    world.facts.side_effect = RuntimeError
    world.mine.side_effect = RuntimeError
    world.creatures.side_effect = RuntimeError
    about = await my_superbot.gather(_member(), ALL)
    assert about.about is None
    assert [one.game for one in about.collections] == ["game:fishing"]
    assert home.home_embed(_member(), about).title


async def test_fish_count_only_what_exists_and_say_what_can_be_caught(world):
    world.log = {"minnow": 3, "gone fish": 1}
    found = await my_superbot.fish(5, 1)
    assert (found.have, found.total) == (1, 32)
    assert sum(group.total for group in found.groups) == 32
    assert found.best == "Minnow, 0.18 kg"
    assert found.within_reach and "Minnow" not in found.within_reach
    # Those need the boat, so it says so.
    assert found.within_reach[-1].endswith(" (deep water)")
    assert not found.within_reach[0].endswith(" (deep water)")


async def test_looking_never_makes_a_wallet():
    with patch.object(economy, "pool") as pool:
        pool.fetchone = AsyncMock(return_value=None)
        assert await economy.last_claims(5, 1) == (0, 0)
        assert not pool.execute.called


async def test_a_new_member_gets_a_first_step():
    embed = home.home_embed(_member(), Home())
    assert embed.fields[0].name == "Nothing started yet"
    view = home.MyHomeView(_member(), Home())
    assert {"My menu", "Guide", "Customize", "Privacy & Data"} <= _labels(view)
    assert not {"My adventures", "My collections", "Collect coins"} & _labels(view)


async def test_answer_level_shortcut_only_for_active_servers(monkeypatch):
    monkeypatch.setenv("AI_INTELLIGENCE_ACTIVE_GUILDS", "1")
    monkeypatch.delenv("AI_INTELLIGENCE_SHADOW_GUILDS", raising=False)
    assert "AI answer level" in _labels(home.MyHomeView(_member(), Home()))
    monkeypatch.setenv("AI_INTELLIGENCE_SHADOW_GUILDS", "1")
    assert "AI answer level" not in _labels(home.MyHomeView(_member(), Home()))


async def test_buttons_follow_what_there_is():
    fish = Collection("game:fishing", "🎣", "Fish", 1, 32)
    about = Home(ME, [MagicMock()], ["Work"], [fish], {"hub:games": "Games"})
    view = home.MyHomeView(_member(), about)
    assert {"My adventures", "My collections", "Collect coins"} <= _labels(view)
    assert any(isinstance(item, discord.ui.Select) for item in view.children)


def test_the_collection_page_shows_parts_and_the_next_catch():
    fish = Collection(
        "game:fishing",
        "🎣",
        "Fish",
        9,
        32,
        (Group("🏖️ Shore", 9, 16),),
        ("Carp", "Eel", "Perch", "Pike", "Trout", "Roach"),
        "Pike, 4.2 kg",
    )
    text = home.collections_embed([fish]).fields[0].value
    assert "9 of 32" in text and "9 of 16" in text
    assert "Carp, Eel, Perch, Pike and 2 more" in text
    assert "Pike, 4.2 kg" in text
    assert "nothing to collect" in home.collections_embed([]).description


async def test_the_picture_is_left_out_quietly():
    press = MagicMock(user=_member())
    with (
        patch.object(home, "catalog", AsyncMock(return_value=ALL)),
        patch.object(my_superbot, "gather", AsyncMock(return_value=Home(ME))),
        patch.object(home, "may_attach", return_value=True),
        patch.object(
            home.member_card_service,
            "picture",
            AsyncMock(side_effect=[RuntimeError, b"x"]),
        ),
    ):
        embed, view = await home.build_home(press)
        assert view.help_nav_card is None and not embed.image.url
        embed, view = await home.build_home(press)
    assert view.help_nav_card is not None
    assert embed.image.url == "attachment://me.jpg"
