"""Offline checks for action grounding and narration fallbacks."""

from unittest.mock import AsyncMock

import pytest

from services.adventure import listener, storyteller
from services.adventure.rules import RuleError
from tests.unit.services.test_adventure_listener import ANN, game
from views.adventure.saying import alternatives


def test_context_uses_only_visible_scene_and_carried_items():
    now = game()
    state, story = now.state, now.story
    state.items = ["key"]
    state.choices[ANN] = "private vote"
    options = listener.choices(story, state, state.heroes[0])
    data = listener.what_it_reads(story, state, options, "Inspect the wax")
    assert data["scene"] == story.scenes[state.scene].text[:400]
    assert data["carried"] == [story.items["key"].label]
    assert "private vote" not in str(data)
    assert str(ANN) not in str(data)
    assert "Study the seal" in alternatives(now, ANN)


async def test_no_model_call_for_incapacitated_or_departed_players(monkeypatch):
    ask = AsyncMock()
    monkeypatch.setattr(listener, "_ask", ask)
    now = game(fight=True)
    hero = now.state.heroes[0]
    hero.rest = 2
    options = alternatives(now, ANN)
    assert "Attack" in options
    assert "Shield wall" not in options
    hero.health = 0
    with pytest.raises(RuleError, match="knocked out"):
        await listener.understand(now, ANN, "I fight")
    hero.is_gone = True
    assert await listener.understand(now, ANN, "I fight") is None
    ask.assert_not_awaited()


@pytest.mark.parametrize(
    ("line", "echo"),
    [
        ("THE HATCH OPENS!", True),
        ("They step into a quiet courtyard.", True),
        ("The Scout catches the hatch.", False),
    ],
)
def test_repetition_and_copying_the_following_scene(line, echo):
    context = {
        "earlier": ["The hatch opens."],
        "next": "Outside. They step into a quiet courtyard.",
    }
    assert storyteller._echoes_context(line, context) is echo
