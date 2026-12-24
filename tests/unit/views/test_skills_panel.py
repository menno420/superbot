"""The skill screens, by pressing the real buttons on a pretend service."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

from services.skill_service import Known, SkillResult
from utils.characters import STATS
from utils.skill_trees import SKILLS, TREES, Points
from views.mining import skills_panel as panel

# ruff: noqa: S101

AUTHOR = SimpleNamespace(id=5, display_name="Ann")
PRESS = SimpleNamespace(user=AUTHOR, guild_id=9)


@pytest.fixture
def world(monkeypatch):
    has = SimpleNamespace(ranks={}, moves=(), shown={}, paid=[], levels={"strength": 1})

    async def known(_guild, _user):
        return Known(Points(has.levels, 1, dict(has.ranks)), has.moves, "mage")

    async def learn(_guild, _user, key):
        has.ranks[key] = has.ranks.get(key, 0) + 1
        if SKILLS[key].is_move:
            has.moves += (key,)
        return SkillResult(True, "Learned.")

    async def take(_guild, _user, moves):
        has.moves = tuple(moves)
        return SkillResult(True, "Taken.")

    async def respec(_guild, _user, tree=None, *, seen):
        has.paid.append((tree, seen))
        has.ranks, has.moves = {}, ()
        return SkillResult(True, "Back.")

    async def edit(_interaction, *, embed, view):
        has.shown = {"embed": embed, "view": view}

    for name, fake in {
        "known": known, "learn": learn, "take_along": take, "respec": respec
    }.items():
        monkeypatch.setattr(panel.skill_service, name, fake)
    monkeypatch.setattr(panel, "safe_edit", edit)
    monkeypatch.setattr(panel, "safe_defer", AsyncMock(return_value=True))
    return has


def _button(view, words) -> discord.ui.Button:
    return next(
        c for c in view.children if isinstance(c, discord.ui.Button) and words in c.label
    )


async def test_learn_a_move_take_it_along_and_give_it_back(world):
    embed, view = await panel.build_skills(AUTHOR, 9)
    assert "**2** points" in embed.description
    assert _button(view, "Start again").disabled
    await _button(view, "Strength").callback(PRESS)
    tree = world.shown["view"]
    assert _button(tree, "Breaker").disabled and "🔒" in world.shown["embed"].description

    blow = _button(tree, "Heavy blow")
    await blow.callback(PRESS)
    await blow.callback(PRESS)  # a double click learns one thing
    assert world.ranks == {"heavy_blow": 1}
    assert _button(world.shown["view"], "Heavy blow").disabled

    await _button(world.shown["view"], "All trees").callback(PRESS)
    assert "Heavy blow" in world.shown["embed"].description
    await _button(world.shown["view"], "My moves").callback(PRESS)
    moves = world.shown["view"]
    select = next(c for c in moves.children if isinstance(c, discord.ui.Select))
    assert [o.default for o in select.options] == [True]
    select._values = []
    await select.callback(PRESS)
    assert world.moves == () and "▫️" in world.shown["embed"].description

    await _button(world.shown["view"], "All trees").callback(PRESS)
    await _button(world.shown["view"], "Start again").callback(PRESS)
    assert world.paid == []
    everything = _button(world.shown["view"], "Everything")
    await everything.callback(PRESS)
    await everything.callback(PRESS)
    assert world.paid == [(None, 250)] and world.ranks == {}


async def test_the_page_without_a_move_has_no_empty_list(world):
    _, view = await panel.build_skills(AUTHOR, 9)
    await _button(view, "My moves").callback(PRESS)
    assert "not learned a move" in world.shown["embed"].description
    assert all(isinstance(c, discord.ui.Button) for c in world.shown["view"].children)


async def test_the_fullest_screens_fit_in_discord():
    ranks = {key: skill.most for key, skill in SKILLS.items()}
    moves = tuple(k for k, s in SKILLS.items() if s.is_move)[:3]
    now = Known(Points(dict.fromkeys(STATS, 40), 90, ranks), moves, "wanderer")
    pages = [panel.overview_embed(now), panel.moves_embed(now), panel.respec_embed(now)]
    pages += [panel.tree_embed(now, tree) for tree in TREES.values()]
    assert all(len(page.description) < 4096 for page in pages)
    views = [panel.MiningSkillsView, panel.MovesView, panel.RespecView]
    for view in [*(v(AUTHOR, 9, now) for v in views),
                 *(panel.SkillTreeView(AUTHOR, 9, now, t) for t in TREES.values())]:
        view.to_components()  # Discord's limits per row
        assert len(view.children) <= 25
