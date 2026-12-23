"""The rules of an endless run of duels against the bot.

Pure: a turn goes in, the lines to show come out. Every opponent is a bit
stronger than the last, and the lives come from the level.

A plain duel has no real choice (attacking is always best). Here the opponent
sometimes winds up for a big hit, and **Defend** blocks that one completely.
Simulated without gear, half of the runs that react to it beat 13 (Easy), 10
(Normal) or 7 (Hard) opponents; only attacking gives 8, 5 and 3. Gear does not
count: a full diamond set would triple a record.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

from services.quiz.levels import EASY, HARD, NORMAL, Level
from utils.equipment import EffectiveStats

ATTACK = "attack"
DEFEND = "defend"

TURN_SECONDS = 20  # on Normal; the level stretches or shortens it

_WIND_UP_CHANCE = 0.3
_MOST_CALM_TURNS = 3  # then it winds up for sure: no fight without a choice
_DEFEND_CHANCE = 0.1
_BIG_HIT = 2  # times a normal hit
_MORE_HP = 6  # per opponent that was beaten
_MORE_DAMAGE = 1

# The first opponent, compared with a normal duelist (100 HP, 15 damage).
_FIRST = {EASY.key: (-40, -5), NORMAL.key: (-25, -2), HARD.key: (-10, 1)}


@dataclass
class DuelRun:
    """One run: the lives that are left and who was beaten."""

    level: Level
    lives: int = 0
    beaten: int = 0
    winding_up: bool = False  # the big hit comes in the opponent's next turn
    calm_turns: int = 0  # answers since the last time it wound up

    def __post_init__(self) -> None:
        self.lives = self.level.lives

    @property
    def seconds(self) -> int:
        return self.level.seconds(TURN_SECONDS)

    @property
    def is_over(self) -> bool:
        return self.lives <= 0

    def opponent(self) -> EffectiveStats:
        """The next opponent, as the stats a duel reads."""
        health, damage = _FIRST[self.level.key]
        return EffectiveStats(
            max_health=health + _MORE_HP * self.beaten,
            damage=damage + _MORE_DAMAGE * self.beaten,
        )

    def turn(self, duel: Any, move: str) -> list[str]:
        """The player's move and the opponent's answer, on a ``_Duel``.

        ``duel.player1`` is the player.
        """
        me, other = duel.player1.id, duel.player2.id
        if move == DEFEND:
            duel.defend(me)
            lines = ["🛡️ You defend."]
        else:
            lines = [f"⚔️ You hit for **{_words(*duel.attack(me, other))}**."]
        if duel.player2_hp > 0:
            lines.append(self._answer(duel, me, other))
        return lines

    def _answer(self, duel: Any, me: int, other: int) -> str:
        if self.winding_up:
            self.winding_up = False
            if duel.defense[me]:
                duel.defense[me] = False
                return "✨ You **block** the big hit completely!"
            hit = _words(*duel.attack(other, me, times=_BIG_HIT))
            return f"💥 The big hit lands: **{hit}**!"
        chance = random.random()  # noqa: S311 — a game, not a secret
        if chance < _WIND_UP_CHANCE or self.calm_turns >= _MOST_CALM_TURNS:
            self.winding_up = True
            self.calm_turns = 0
            return "⚠️ **The bot winds up for a big hit!** Defend to block it."
        self.calm_turns += 1
        if chance < _WIND_UP_CHANCE + _DEFEND_CHANCE:
            duel.defend(other)
            return "🛡️ The bot defends: your next hit does half."
        return f"🤖 The bot hits for **{_words(*duel.attack(other, me))}**."

    def settle(self, won: bool) -> None:
        """One duel is over."""
        self.winding_up = False
        if won:
            self.beaten += 1
        else:
            self.lives -= 1


def _words(damage: int, critical: bool) -> str:
    return f"{damage} (critical)" if critical else str(damage)


__all__ = ["ATTACK", "DEFEND", "TURN_SECONDS", "DuelRun"]
