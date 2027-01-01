"""Adventure endings credit only what the stored turn proves."""

from unittest.mock import AsyncMock

from services import adventure_service as service
from services.adventure.story import stories
from views.adventure.render import _ending_lines


async def test_credit_each_check_only_to_its_own_team(monkeypatch):
    events = [
        {"kind": "chosen", "users": [1, 2], "other_votes": [{"users": [3]}]},
        {"kind": "roll", "user": 1, "won": False, "team_bonus": 2},
        {"kind": "task", "users": [1, 3]},
        {"kind": "roll", "user": 3, "won": True, "team_bonus": 2},
        {"kind": "task", "users": [2]},
        {"kind": "roll", "user": 2, "won": True, "team_bonus": 0},
        {"kind": "chosen", "users": []},
        {"kind": "roll", "user": 1, "won": True, "team_bonus": 4},
    ]
    legacy = [{"kind": "roll", "user": 3, "won": True}]
    turns = AsyncMock(return_value=[{"events": events}, {"events": legacy}])
    monkeypatch.setattr(service.db, "turns", turns)
    assert await service.deeds(8) == {
        1: service.Deeds(rolls_tried=2, rolls_won=1, assists=1),
        2: service.Deeds(rolls_tried=1, rolls_won=1, assists=1),
        3: service.Deeds(rolls_tried=2, rolls_won=2),
    }
    turns.assert_awaited_once_with(8)


async def test_ending_credits_casts_without_guessing_hp_or_revealing_leavers(
    monkeypatch,
):
    events = [
        {"kind": "move", "user": 1, "special": "mend", "healed": 12},
        {"kind": "move", "user": 1, "special": "mend", "lost": True},
        {"kind": "move", "user": 1, "special": "guard", "improvised": True},
        {"kind": "move", "user": 2, "special": "trip", "felt": "weak", "damage": 5},
        {"kind": "hit", "user": 2, "back": 2},
        {"kind": "move", "user": 3, "damage": 55},
        {"kind": "task", "users": [1, 2]},
        {"kind": "roll", "user": 2, "won": False, "team_bonus": 2},
    ]
    monkeypatch.setattr(
        service.db, "turns", AsyncMock(return_value=[{"events": events}])
    )
    story = next(iter(stories().values()))
    game = service.Game(
        8,
        1,
        2,
        1,
        story.key,
        1,
        "quick",
        service.FINISHED,
        1,
        1,
        ending=next(iter(story.endings)),
        players=[
            service.Player(1, "healer"),
            service.Player(2, "warrior"),
            service.Player(3, "warrior", is_gone=True),
        ],
    )
    lines = _ending_lines(game, story, await service.deeds(8))
    assert "Mend ×1 · Shield wall ×1 · helped on 1 roll" in lines[2]
    assert "12" not in lines[2]
    assert "0 damage" not in lines[2]
    assert "Trip ×1 · took on 1 check · hit a weakness ×1 · 7 damage dealt" in lines[3]
    assert "55 damage" not in "\n".join(lines)


def test_learned_support_counts_without_guessing_an_effect():
    deeds = service.Deeds()
    for key in ("stone_skin", "courage", "unknown"):
        deeds.record_move({"special": key})
    assert deeds.support == {"stone_skin": 1, "courage": 1}
