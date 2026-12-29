"""Read-only Character overview aggregates position, gear, coins, net worth."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from views.mining.character_panel import build_character_embed
from views.mining.main_panel import MiningHubView


@pytest.fixture(autouse=True)
def _known(monkeypatch):
    """A member who never chose and has nothing to spend."""
    from services import character_service, hero_record_service, skill_service

    monkeypatch.setattr(
        character_service.db, "get_character", AsyncMock(return_value=(None, 0))
    )
    monkeypatch.setattr(
        character_service.db, "get_stat_points", AsyncMock(return_value={})
    )
    for name, value in {
        "get_skills": {},
        "get_total_xp": 0,
        "get_taken_moves": (),
    }.items():
        monkeypatch.setattr(skill_service.db, name, AsyncMock(return_value=value))
    monkeypatch.setattr(hero_record_service.db, "adventures", AsyncMock(return_value=[]))
    monkeypatch.setattr(hero_record_service.db, "counts", AsyncMock(return_value={}))


def test_hub_has_character_button():
    ids = {getattr(c, "custom_id", None) for c in MiningHubView().children}
    assert "mining:character" in ids


@pytest.mark.asyncio
async def test_build_character_embed_aggregates_every_owner():
    with patch(
        "views.mining.character_panel.db.get_mining_inventory",
        new_callable=AsyncMock,
        return_value={"diamond": 2},
    ), patch(
        "views.mining.character_panel.db.get_depth",
        new_callable=AsyncMock,
        return_value=2,
    ), patch(
        "views.mining.character_panel.db.get_max_depth",
        new_callable=AsyncMock,
        return_value=2,
    ), patch(
        "views.mining.character_panel.db.get_coins",
        new_callable=AsyncMock,
        return_value=150,
    ), patch(
        "views.mining.character_panel.game_xp_service.level_info",
        new_callable=AsyncMock,
        return_value=(3, 40, 145),
    ), patch(
        "views.mining.character_panel.title_service.equipped_title",
        new_callable=AsyncMock,
        return_value=None,
    ):
        embed = await build_character_embed(123, 7, name="Digger")

    blob = f"{embed.title} {embed.description}"
    assert "Digger" in embed.title
    assert "Deep" in blob  # depth 2 → the Deep (world.describe_position)
    assert "150" in blob  # coins
    assert "24" in blob  # net worth = diamond value (12) × 2
    assert "Level **3**" in blob  # shared game level (game_xp_service)
    assert "deepest" not in blob  # already there, so the record adds nothing
    assert [f.name for f in embed.fields] == ["📜 Story so far", "🌱 Grow next"]


@pytest.mark.asyncio
async def test_character_embed_shows_equipped_title_when_set():
    from utils.mining import titles

    title = titles.get_title("the_deep")
    with patch(
        "views.mining.character_panel.db.get_mining_inventory",
        new_callable=AsyncMock,
        return_value={},
    ), patch(
        "views.mining.character_panel.db.get_depth",
        new_callable=AsyncMock,
        return_value=0,
    ), patch(
        "views.mining.character_panel.db.get_max_depth",
        new_callable=AsyncMock,
        return_value=0,
    ), patch(
        "views.mining.character_panel.db.get_coins",
        new_callable=AsyncMock,
        return_value=0,
    ), patch(
        "views.mining.character_panel.game_xp_service.level_info",
        new_callable=AsyncMock,
        return_value=(1, 0, 100),
    ), patch(
        "views.mining.character_panel.title_service.equipped_title",
        new_callable=AsyncMock,
        return_value=title,
    ):
        embed = await build_character_embed(123, 7, name="Digger")

    assert embed.description and "the Deep One" in embed.description
