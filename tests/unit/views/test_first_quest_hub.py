"""The Explore front door: the quest on screen, its buttons and where they lead.

Requirement 2 (one press to each step), 3 (hero, next step, one world),
4 (nothing offered or opened where it is off) and 5 (old screens and other
members).
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import first_quest, quiz_service
from services.world_registry import (
    WorldEntry,
    clear_world_entries,
    register_world_entry,
)
from utils.characters import CHARACTERS
from views.explore import quest as quest_screens
from views.explore import world_hub
from views.games import hub as games_hub

_ALL = frozenset({"mining", "fishing", "creature", "farm", "adventure", "deathmatch"})
_AUTHOR = SimpleNamespace(id=7, name="Ada", display_name="Ada")


@pytest.fixture(autouse=True)
def _world(monkeypatch):
    clear_world_entries()
    for key, emoji, order in (
        ("creature", "🐾", 25),
        ("farm", "🐔", 30),
        ("adventure", "🗺️", 50),
    ):
        register_world_entry(
            WorldEntry(
                key=key,
                label=key.title(),
                emoji=emoji,
                description="x",
                order=order,
            ),
        )
    monkeypatch.setattr(world_hub, "put_above", AsyncMock())
    monkeypatch.setattr(quest_screens, "put_above", AsyncMock())
    yield
    clear_world_entries()


def _scene(*done, features=_ALL, fight="adventure", quest=True, chosen=False):
    places = frozenset({"mining", "fishing", "creature", "adventure"})
    return first_quest.Scene(
        features=features,
        quest=first_quest.build_quest(done, features, places=places, fight=fight)
        if quest
        else None,
        hero=CHARACTERS["warrior" if chosen else "wanderer"],
        chosen=chosen,
        level=2,
    )


def _looks(monkeypatch, *scenes):
    look = AsyncMock(side_effect=list(scenes) if len(scenes) > 1 else None)
    if len(scenes) == 1:
        look.return_value = scenes[0]
    monkeypatch.setattr(first_quest, "look", look)
    return look


def _interaction(user=_AUTHOR, guild_id=99):
    interaction = MagicMock()
    interaction.user = user
    interaction.guild_id = guild_id
    interaction.guild.id = guild_id
    interaction.response.send_message = AsyncMock()
    return interaction


def _labels(view):
    """The screen's own buttons, without the standard Help button."""
    return [
        c.label
        for c in view.children
        if isinstance(c, discord.ui.Button) and c.custom_id != "nav:help"
    ]


def _button(view, custom_id):
    return next(c for c in view.children if getattr(c, "custom_id", "") == custom_id)


@pytest.fixture
def sent(monkeypatch):
    """What a press did: the screen it showed and any private line."""
    edit, followup = AsyncMock(return_value=True), AsyncMock()
    monkeypatch.setattr(world_hub, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(world_hub, "safe_edit", edit)
    monkeypatch.setattr(world_hub, "safe_followup", followup)
    return SimpleNamespace(edit=edit, followup=followup)


# ---------------------------------------------------------------------------
# What the screen says (requirement 3)
# ---------------------------------------------------------------------------


async def test_a_new_hero_sees_who_they_are_and_what_to_do_next(monkeypatch):
    _looks(monkeypatch, _scene())
    embed, view = await world_hub.build_explore_panel(_interaction(), _AUTHOR, 99)
    text = embed.description
    assert "**Ada** · world level 2" in text
    assert "not chosen a hero yet" in text
    assert "**Next:** 🧭 **Hero**" in text
    assert "First quest** · 0 of 5" in text
    assert "▶️ **Choose your hero**" in text
    assert "⬜ Finish a fight or an adventure" in text
    assert _labels(view) == [
        "🧭 Hero",
        "⛏️ Mine",
        "🎣 Fish",
        "🐾 Catch",
        "🗺️ Adventure",
        "🐔 Farm",
        "🪪 World Card",
    ]
    assert _button(view, "explore:quest:hero").style is discord.ButtonStyle.success


async def test_progress_moves_the_next_step_along(monkeypatch):
    _looks(monkeypatch, _scene("hero", "mine", chosen=True))
    embed, view = await world_hub.build_explore_panel(_interaction(), _AUTHOR, 99)
    assert "**Ada** the ⚔️ **Warrior**" in embed.description
    assert "**Next:** 🎣 **Fish**" in embed.description
    assert "2 of 5" in embed.description
    assert "✅ Mine" in _labels(view)


async def test_a_finished_quest_says_so_and_keeps_every_way_in(monkeypatch):
    _looks(
        monkeypatch,
        _scene("hero", "mine", "fish", "catch", "fight", chosen=True),
    )
    embed, view = await world_hub.build_explore_panel(_interaction(), _AUTHOR, 99)
    assert "First quest**: done" in embed.description
    assert [label for label in _labels(view) if label.startswith("✅")] == [
        "✅ Hero",
        "✅ Mine",
        "✅ Fish",
        "✅ Catch",
        "✅ Adventure",
    ]


async def test_direct_messages_get_the_places_and_no_quest(monkeypatch):
    look = _looks(monkeypatch, _scene())
    embed, view = await world_hub.build_explore_panel(
        _interaction(guild_id=None),
        _AUTHOR,
        None,
    )
    look.assert_not_awaited()
    assert "First quest" not in embed.description
    assert "🧭 My quest" not in _labels(view)


# ---------------------------------------------------------------------------
# Off here means not offered (requirement 4)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "off, label",
    [("fishing", "Fish"), ("creature", "Catch"), ("mining", "Mine"), ("farm", "Farm")],
)
async def test_a_game_that_is_off_has_no_button(monkeypatch, off, label):
    _looks(monkeypatch, _scene(features=_ALL - {off}))
    embed, view = await world_hub.build_explore_panel(_interaction(), _AUTHOR, 99)
    assert not any(label in text for text in _labels(view))


async def test_without_mining_nobody_is_asked_to_choose_a_hero(monkeypatch):
    _looks(monkeypatch, _scene(features=_ALL - {"mining"}))
    embed, _ = await world_hub.build_explore_panel(_interaction(), _AUTHOR, 99)
    assert "chosen a hero" not in embed.description
    assert "Choose your hero" not in embed.description


async def test_nothing_is_offered_when_the_games_cannot_be_checked(monkeypatch):
    _looks(monkeypatch, _scene(features=None, quest=False))
    embed, view = await world_hub.build_explore_panel(_interaction(), _AUTHOR, 99)
    assert "could not check" in embed.description
    assert _labels(view) == ["🪪 World Card"]


# ---------------------------------------------------------------------------
# One press to each step (requirement 2)
# ---------------------------------------------------------------------------


@pytest.fixture
def _reads(monkeypatch):
    """Stand in for the games' reads; the screens themselves are the real ones."""
    embed = discord.Embed(title="x")
    monkeypatch.setattr(
        "services.character_service.sheet",
        AsyncMock(
            return_value=SimpleNamespace(
                character=CHARACTERS["wanderer"],
                changes=0,
                cost=0,
            ),
        ),
    )
    monkeypatch.setattr(
        "views.mining.character_panel.build_character_card",
        AsyncMock(return_value=(embed, None)),
    )
    monkeypatch.setattr(
        "views.mining.grid_mine_view.build_grid_embed",
        AsyncMock(return_value=embed),
    )
    monkeypatch.setattr(
        "views.mining.main_panel.build_overview_embed",
        AsyncMock(return_value=embed),
    )
    monkeypatch.setattr(
        "services.fishing_workflow.get_energy",
        AsyncMock(return_value=10),
    )
    monkeypatch.setattr(
        "services.fishing_workflow.get_venue",
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(
        "views.creature.menu.load_progress",
        AsyncMock(return_value=(0, 0, {})),
    )
    monkeypatch.setattr(
        "services.quiz_service.saved_level",
        AsyncMock(return_value=quiz_service.NORMAL),
    )
    monkeypatch.setattr("services.game_run_service.best", AsyncMock(return_value={}))


@pytest.mark.parametrize(
    "key, done, fight, screen",
    [
        ("hero", (), "adventure", "CharacterChoiceView"),
        ("hero", ("hero",), "adventure", "MiningCharacterHubView"),
        ("mine", (), "adventure", "MineGridView"),
        ("mine", ("mine",), "adventure", "MiningHubView"),
        ("fish", (), "adventure", "FishingMenuView"),
        ("catch", (), "adventure", "CreatureMenuView"),
        ("fight", (), "adventure", "AdventureHomeView"),
        ("fight", (), "deathmatch", "DuelRunSetupView"),
    ],
)
async def test_each_step_button_opens_where_it_is_done(
    monkeypatch,
    sent,
    _reads,
    key,
    done,
    fight,
    screen,
):
    scene = _scene(*done, fight=fight, chosen="hero" in done)
    _looks(monkeypatch, scene)
    hub = world_hub.ExploreWorldHubView(_AUTHOR, 99, scene=scene)
    interaction = _interaction()

    await _button(hub, f"explore:quest:{key}").callback(interaction)

    sent.followup.assert_not_awaited()
    opened = sent.edit.await_args.kwargs["view"]
    assert type(opened).__name__ == screen
    assert opened.message is interaction.message  # same message, no second one
    assert "explore:back" in [c.custom_id for c in opened.children]
    assert hub.is_finished()
    # Another member pressing that screen is refused.
    stranger = _interaction(user=SimpleNamespace(id=8, display_name="Eve"))
    assert await opened.interaction_check(stranger) is False


async def test_the_way_back_returns_to_explore_with_fresh_progress(
    monkeypatch,
    sent,
    _reads,
):
    before, after = _scene(), _scene("fish")
    _looks(monkeypatch, before, after)
    monkeypatch.setattr(
        "core.runtime.interaction_helpers.safe_defer",
        AsyncMock(return_value=True),
    )
    hub = world_hub.ExploreWorldHubView(_AUTHOR, 99, scene=before)
    await _button(hub, "explore:quest:fish").callback(_interaction())
    fishing = sent.edit.await_args.kwargs["view"]

    interaction = _interaction()
    interaction.response.is_done.return_value = True
    edit = AsyncMock()
    monkeypatch.setattr("core.runtime.interaction_helpers.safe_edit", edit)
    await _button(fishing, "explore:back").callback(interaction)

    back = edit.await_args.kwargs
    assert back["view"].guild_id == 99
    assert "✅ Fish" in _labels(back["view"])


# ---------------------------------------------------------------------------
# Old screens and other people (requirement 5)
# ---------------------------------------------------------------------------


async def test_an_old_button_for_a_game_now_off_opens_nothing(monkeypatch, sent):
    now = _scene(features=_ALL - {"fishing"})
    _looks(monkeypatch, now)
    hub = world_hub.ExploreWorldHubView(_AUTHOR, 99, scene=_scene())

    await _button(hub, "explore:quest:fish").callback(_interaction())

    shown = sent.edit.await_args.kwargs["view"]
    assert isinstance(shown, world_hub.ExploreWorldHubView)
    assert "🎣 Fish" not in _labels(shown)
    assert "turned off here" in sent.followup.await_args.args[1]
    assert sent.followup.await_args.kwargs["ephemeral"] is True


async def test_an_old_fight_button_does_not_open_a_screen_it_no_longer_means(
    monkeypatch,
    sent,
):
    """The adventure can no longer be started here: show the duel instead."""
    _looks(monkeypatch, _scene(fight="deathmatch"))
    hub = world_hub.ExploreWorldHubView(_AUTHOR, 99, scene=_scene())
    await _button(hub, "explore:quest:fight").callback(_interaction())
    assert "⚔️ Fight" in _labels(sent.edit.await_args.kwargs["view"])


async def test_an_old_place_button_for_a_game_now_off_opens_nothing(
    monkeypatch,
    sent,
):
    monkeypatch.setattr(
        first_quest,
        "open_features",
        AsyncMock(return_value=_ALL - {"farm"}),
    )
    hub = world_hub.ExploreWorldHubView(_AUTHOR, 99, scene=_scene())
    await _button(hub, "explore:open:farm").callback(_interaction())
    sent.edit.assert_not_awaited()
    assert "turned off here" in sent.followup.await_args.args[1]


async def test_a_screen_that_fails_to_open_says_so_and_keeps_the_hub(
    monkeypatch,
    sent,
):
    _looks(monkeypatch, _scene())
    monkeypatch.setattr(
        quest_screens,
        "step_panel",
        AsyncMock(side_effect=RuntimeError("boom")),
    )
    hub = world_hub.ExploreWorldHubView(_AUTHOR, 99, scene=_scene())
    await _button(hub, "explore:quest:mine").callback(_interaction())
    sent.edit.assert_not_awaited()
    assert "try again" in sent.followup.await_args.args[1]
    assert not hub.is_finished()


async def test_another_member_cannot_press_your_explore_screen():
    hub = world_hub.ExploreWorldHubView(_AUTHOR, 99, scene=_scene())
    stranger = _interaction(user=SimpleNamespace(id=8, display_name="Eve"))
    assert await hub.interaction_check(stranger) is False
    stranger.response.send_message.assert_awaited_once_with(
        "This panel isn't yours.",
        ephemeral=True,
    )


async def test_the_plain_screen_loads_the_quest_on_request(monkeypatch, sent):
    """The mining menu builds Explore without waiting; My quest fills it in."""
    _looks(monkeypatch, _scene())
    hub = world_hub.ExploreWorldHubView(_AUTHOR, 99)
    await _button(hub, "explore:my_quest").callback(_interaction())
    shown = sent.edit.await_args.kwargs
    assert "First quest" in shown["embed"].description
    assert "🧭 Hero" in _labels(shown["view"])


async def test_the_world_card_has_a_way_back(monkeypatch, sent):
    _looks(monkeypatch, _scene())
    monkeypatch.setattr(
        "views.explore.world_card.build_world_card_embed",
        AsyncMock(return_value=discord.Embed(title="card")),
    )
    hub = world_hub.ExploreWorldHubView(_AUTHOR, 99, scene=_scene())
    card = _button(hub, "explore:world_card")
    await card.callback(_interaction())
    assert card.label == "↩ Town square"
    await card.callback(_interaction())
    assert "First quest" in sent.edit.await_args.kwargs["embed"].description


# ---------------------------------------------------------------------------
# The front door from !games
# ---------------------------------------------------------------------------


def test_the_games_menu_leads_with_explore():
    view = games_hub.GamesHubView(_AUTHOR)
    top = [c.custom_id for c in view.children if c.row == 0]
    assert top == ["games:explore"]


def test_no_explore_when_no_place_of_it_is_open_to_this_member():
    only = [
        child
        for child in games_hub.discover_game_children()
        if child[0] == "counting"
    ]
    view = games_hub.GamesHubView(_AUTHOR, children=only)
    assert "games:explore" not in [c.custom_id for c in view.children]
    embed = games_hub.build_games_hub_embed(only)
    assert "New here?" not in embed.description


async def test_the_explore_button_opens_the_front_door_with_a_way_back(monkeypatch):
    _looks(monkeypatch, _scene())
    monkeypatch.setattr(games_hub, "safe_defer", AsyncMock(return_value=True))
    edit = AsyncMock(return_value=True)
    monkeypatch.setattr(games_hub, "safe_edit", edit)
    monkeypatch.setattr(
        "services.governance_service.resolve_visibility",
        AsyncMock(return_value=SimpleNamespace(visible_subsystems={"games"})),
    )
    monkeypatch.setattr(
        "services.governance_service.GovernanceContext.from_interaction",
        classmethod(lambda cls, _: SimpleNamespace()),
    )
    menu = games_hub.GamesHubView(_AUTHOR)
    interaction = _interaction()

    await _button(menu, "games:explore").callback(interaction)

    opened = edit.await_args.kwargs["view"]
    assert isinstance(opened, world_hub.ExploreWorldHubView)
    assert "↩ Back to Games" in _labels(opened)
    assert "First quest" in edit.await_args.kwargs["embed"].description


async def test_the_explore_button_respects_a_games_menu_now_off(monkeypatch):
    monkeypatch.setattr(games_hub, "safe_defer", AsyncMock(return_value=True))
    edit, followup = AsyncMock(), AsyncMock()
    monkeypatch.setattr(games_hub, "safe_edit", edit)
    monkeypatch.setattr(games_hub, "safe_followup", followup)
    monkeypatch.setattr(
        "services.governance_service.resolve_visibility",
        AsyncMock(return_value=SimpleNamespace(visible_subsystems=set())),
    )
    monkeypatch.setattr(
        "services.governance_service.GovernanceContext.from_interaction",
        classmethod(lambda cls, _: SimpleNamespace()),
    )
    menu = games_hub.GamesHubView(_AUTHOR)
    await _button(menu, "games:explore").callback(_interaction())
    edit.assert_not_awaited()
    followup.assert_awaited_once()
