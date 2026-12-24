"""The rules of an endless run of duels against the bot.

Every opponent is a bit stronger than the last, and the lives come from the
level. The fights are those of :mod:`services.fights`; the opponent shows its big
hits and its guard, like an enemy in an adventure. Simulated (2026-12-24), half of
the runs that react to what it shows beat about 13 (Easy), 10 (Normal) or 7 (Hard)
opponents, the same as before the shared fight rules. Gear and stats do not count:
only your character's own move comes along.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from services.fights import minds
from services.fights.duel import HEALTH, HIT, Duel, Duelist, Opponent
from services.quiz.levels import EASY, HARD, NORMAL, Level

TURN_SECONDS = 20  # on Normal; the level stretches or shortens it

_MORE_HP = 12  # per opponent that was beaten
_MORE_DAMAGE = 2

# The first opponent, compared with a normal duelist: health, damage.
_FIRST = {EASY.key: (-40, -5), NORMAL.key: (-20, -1), HARD.key: (10, 5)}


@dataclass
class DuelRun:
    """One run: the lives that are left and who was beaten."""

    level: Level
    lives: int = 0
    beaten: int = 0
    mood: minds.Plan = field(default_factory=minds.Plan)  # what the opponent shows

    def __post_init__(self) -> None:
        self.lives = self.level.lives

    @property
    def seconds(self) -> int:
        return self.level.seconds(TURN_SECONDS)

    @property
    def is_over(self) -> bool:
        return self.lives <= 0

    def duel(self, me: Duelist, bot_id: int) -> Duel:
        """The fight against the next opponent, or the same one again."""
        health, damage = _FIRST[self.level.key]
        self.mood = minds.Plan()
        other = Opponent(
            bot_id,
            "The bot",
            health=HEALTH + health + _MORE_HP * self.beaten,
            hit=HIT + damage + _MORE_DAMAGE * self.beaten,
        )
        return Duel(me, other, first=True)

    def turn(self, duel: Duel, move: str) -> None:
        """The player's move and the opponent's."""
        me, other = duel.fighters
        duel.choose(me.key, move)
        answer = minds.monster(self.mood, duel.dice)
        duel.choices[other.key] = answer
        duel.play()
        minds.after(self.mood, answer, duel.dids[1].lost, duel.dice)

    def settle(self, won: bool) -> None:
        """One duel is over."""
        if won:
            self.beaten += 1
        else:
            self.lives -= 1


__all__ = ["TURN_SECONDS", "DuelRun"]
