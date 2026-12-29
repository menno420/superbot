"""The character card and the choice, by pressing the real buttons."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

from services import character_service
from utils import characters as c
from views.mining import character_choice, character_hub, character_panel, gear_panel

GEAR = {"weapon": "diamond sword", "helmet": "gold helmet", "boots": "gold boots"}


@pytest.fixture
def member(monkeypatch):
    """A member with a character that the choice changes."""
    has = {"character": None, "changes": 0, "gear": dict(GEAR), "points": 4}

    async def get_character(*_, **__):
        return has["character"], has["changes"]

    async def choose(_guild, _user, key, *, seen):
        assert seen == has["changes"]
        has.update(character=key, changes=has["changes"] + 1)
        return character_service.Choice(True, "Done.")

    db = character_service.db
    for name, value in {
        "get_stat_points": {c.STRENGTH: 60_000, c.WITS: 10_000},
        "get_skills": {},
        "get_gear_wear": {"gold boots": 1},
        "get_mining_inventory": {},
        "get_structures": {},
        "get_depth": 0,
        "get_max_depth": 3,
        "get_coins": 3202,
        "get_total_xp": 0,
        "get_taken_moves": (),
    }.items():
        monkeypatch.setattr(db, name, AsyncMock(return_value=value))
    monkeypatch.setattr(db, "get_character", get_character)
    monkeypatch.setattr(db, "get_equipment", AsyncMock(side_effect=lambda *_: has["gear"]))
    monkeypatch.setattr(character_choice.character_service, "choose", choose)
    monkeypatch.setattr(
        character_panel.game_xp_service, "level_info", AsyncMock(return_value=(4, 1, 2))
    )
    monkeypatch.setattr(
        character_panel.skill_service,
        "available_points",
        AsyncMock(side_effect=lambda *_: has["points"]),
    )
    monkeypatch.setattr(
        character_panel.title_service, "equipped_title", AsyncMock(return_value=None)
    )
    record = character_panel.hero_record_service
    monkeypatch.setattr(record.db, "adventures", AsyncMock(return_value=[]))
    monkeypatch.setattr(record.db, "counts", AsyncMock(return_value={}))
    return has


@pytest.fixture
def shown(monkeypatch):
    """What the last edit put on the screen."""
    last = {}

    async def edit(_interaction, **what):
        last.clear()
        last.update(what)
        return True

    for module in (character_choice, character_hub, gear_panel):
        monkeypatch.setattr(module, "safe_edit", edit)
        monkeypatch.setattr(module, "safe_defer", AsyncMock(return_value=True))
    return last


def _button(view, words):
    return next(
        b for b in view.children if isinstance(b, discord.ui.Button) and words in b.label
    )


AUTHOR = SimpleNamespace(id=5, display_name="Ann")
PRESS = SimpleNamespace(user=AUTHOR, guild_id=9)


async def test_from_the_card_to_another_character_and_back(member, shown):
    embed, card = await character_panel.build_character_card(5, 9, name="Ann")
    assert card is not None
    assert "4 skill points" in embed.description
    assert "first one is free" in embed.description

    hub = character_hub.MiningCharacterHubView(AUTHOR, 9)
    await _button(hub, "Choose character").callback(PRESS)
    assert shown["attachments"]
    await _button(shown["view"], "Mage").callback(PRESS)
    look = shown["view"]
    assert "Fireball" in shown["embed"].description
    assert member["character"] is None, "looking is not choosing"

    become = _button(look, "Become the Mage (free)")
    await become.callback(PRESS)
    assert member["character"] == "mage"
    assert _button(shown["view"], "You are the Mage").disabled
    await become.callback(PRESS)  # a second press on the old screen
    assert member["changes"] == 1

    await _button(shown["view"], "Scout").callback(PRESS)
    assert _button(shown["view"], f"{character_service.CHANGE_COST} 🪙")
    await _button(shown["view"], "My character").callback(PRESS)
    assert "Mage" in shown["embed"].description
    assert "free" not in shown["embed"].description


async def test_gear_is_short_and_says_what_is_almost_broken(member):
    text = (await gear_panel.build_gear_embed(5, 9)).description
    assert "Diamond Sword" in text and "Almost broken: Gold Boots" in text
    assert len(text.splitlines()) <= 6
    # Strength 4 (600 XP) and no gear bonus is forgotten: health from the helmet.
    assert "Damage +" in text


async def test_without_gear_there_is_a_way_to_get_some(member, shown):
    member["gear"] = {}
    embed = await gear_panel.build_gear_embed(5, 9)
    assert "Workshop" in embed.description
    view = await gear_panel.MiningGearView.create(AUTHOR, 9)
    assert _button(view, "Workshop")
    assert _button(view, "Character")


async def test_the_words_stand_alone_without_a_picture(member, monkeypatch):
    monkeypatch.setattr(character_panel, "render_card", lambda *_: None)
    embed, card = await character_panel.build_character_card(5, 9)
    assert card is None
    stats = next(f.value for f in embed.fields if f.name == "Stats")
    assert "Strength" in stats
