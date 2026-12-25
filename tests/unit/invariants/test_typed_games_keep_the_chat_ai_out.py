"""A game that reads what members type tells the chat AI that the channel is taken.

In an RPS match the AI answered every "rock" with a move of its own, and even said that
paper beats scissors (live, 2026-12-25). Counting and Word Chain already did it right.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from utils.subsystem_registry import SUBSYSTEMS

COGS = Path(__file__).resolve().parents[3] / "disbot" / "cogs"


def _sources(game: str) -> str:
    """Everything a game's cog says, its package included."""
    files = [COGS / f"{game}_cog.py", *(COGS / game).glob("*.py")]
    return "\n".join(f.read_text(encoding="utf-8") for f in files if f.exists())


_TYPED = {
    game
    for game, about in SUBSYSTEMS.items()
    if about.get("parent_hub") == "games"
    and "message_pipeline.register(" in _sources(game)
}


def test_the_typed_games_are_found():
    assert {"counting", "chain", "rps_tournament"} <= _TYPED


@pytest.mark.parametrize("game", sorted(_TYPED))
def test_it_marks_its_channel(game):
    assert 'metadata["game_channel"]' in _sources(game), (
        f"{game} reads messages and does not mark them as a move in a game"
    )
