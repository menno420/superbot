"""Easy, Normal and Hard: one choice that decides everything else.

A level sets which questions come, how long they stay, how much help there is,
what a right answer is worth, and how many lives an endless run has. Members only have to remember the help: Easy
always, Normal a few times, Hard never.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from services.quiz import questions as q


@dataclass(frozen=True)
class Level:
    """One row of the table above. ``helps`` is per quiz; ``None`` = always."""

    key: int
    label: str
    emoji: str
    difficulties: frozenset[int]
    time: float  # times the server's seconds per question
    helps: int | None
    points: int
    lives: int  # in an endless run; the run ends when they are gone
    pause: int | None = None  # seconds to read the answer; None = until Next

    def seconds(self, normal: int) -> int:
        return round(normal * self.time)


EASY = Level(1, "Easy", "🟢", frozenset({q.EASY, q.MEDIUM}), 1.5, None, 1, 3)
NORMAL = Level(2, "Normal", "🟡", frozenset(q.DIFFICULTIES), 1.0, 3, 2, 2)
HARD = Level(3, "Hard", "🔴", frozenset({q.MEDIUM, q.HARD}), 0.6, 0, 3, 2, 5)
LEVELS: dict[int, Level] = {level.key: level for level in (EASY, NORMAL, HARD)}


def level_of(key: int | None) -> Level:
    """The level behind a stored number; Normal when there is none."""
    return LEVELS.get(key or 0, NORMAL)


def next_level(level: Level) -> Level | None:
    return LEVELS.get(level.key + 1)


NAMES = "names"
REMOVE = "remove"


@dataclass
class Helps:
    """The help every player of one match has left and used."""

    limit: int | None
    used: dict[int, int] = field(default_factory=dict)
    # Per player: the round, the kinds of help used in it, the option removed.
    _now: dict[int, tuple[int, set[str]]] = field(default_factory=dict)
    _removed: dict[int, tuple[int, int]] = field(default_factory=dict)

    def left(self, user_id: int) -> int | None:
        """How often they can still ask; ``None`` means on every question."""
        if self.limit is None:
            return None
        return self.limit - self.used.get(user_id, 0)

    def refill(self) -> None:
        """Everybody has all their help again."""
        self.used.clear()

    def has(self, user_id: int, round_number: int, kind: str) -> bool:
        """Whether they already have this help for this question."""
        number, kinds = self._now.get(user_id, (0, set()))
        return number == round_number and kind in kinds

    def take(self, user_id: int, round_number: int, kind: str) -> bool:
        """Use one; ``False`` when there is none left. The same one is free."""
        if self.has(user_id, round_number, kind):
            return True
        if self.left(user_id) == 0:
            return False
        number, kinds = self._now.get(user_id, (0, set()))
        if number != round_number:
            kinds = set()
        self._now[user_id] = (round_number, kinds | {kind})
        self.used[user_id] = self.used.get(user_id, 0) + 1
        return True

    def remove(
        self, user_id: int, round_number: int, question: q.RoundQuestion
    ) -> bool:
        """Cross out one wrong option for this player."""
        if self.has(user_id, round_number, REMOVE):
            return True
        if not self.take(user_id, round_number, REMOVE):
            return False
        wrong = [n for n in range(len(question.options)) if n != question.correct]
        self._removed[user_id] = (round_number, random.choice(wrong))  # noqa: S311
        return True

    def removed(self, user_id: int, round_number: int) -> int | None:
        """The option this player had crossed out in this round."""
        number, option = self._removed.get(user_id, (0, 0))
        return option if number == round_number else None


__all__ = [
    "EASY",
    "HARD",
    "LEVELS",
    "NAMES",
    "NORMAL",
    "REMOVE",
    "Helps",
    "Level",
    "level_of",
    "next_level",
]
