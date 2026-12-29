"""One duel: two fighters, both choose, then the round is played.

Kept in memory; the screens in ``views.games`` show it and the deathmatch cog
settles it.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from services.adventure.heroes import HEROES
from services.fights import engine, words
from services.fights.moves import (
    BOW,
    DEFEND,
    LABELS,
    MOVES,
    ROBE_FOCUS,
    SPECIAL,
    SPECIALS,
    STAFF,
    SWORD,
    Weapon,
)
from utils.characters import WANDERER, character_of
from utils.equipment import EffectiveStats
from utils.skill_trees import HEALTH as MORE_HEALTH

HEALTH = 100
HIT = 16
CRITICAL = 0.1
LONGEST = 25  # rounds; then the one with the most health left wins

# Every point of gear helps a little less than the one before it. A full diamond
# set wins 93% of the duels against no gear at all (it used to win every one), and
# one set better wins 56 to 59%.
_HALF_DAMAGE = 150
_HALF_ARMOUR = 150
_HALF_HEALTH = 100
_BEST_CRITICAL = 0.25


class DuelError(ValueError):
    """A choice that is not possible; the message is for the player."""


@dataclass
class Duelist:
    """Who fights, and as which character."""

    key: int
    name: str
    character: str = WANDERER
    stats: EffectiveStats = field(default_factory=EffectiveStats)
    spell: int = 0  # what trained Magic adds to a special move
    perks: dict[str, int] = field(default_factory=dict)  # what they learned
    learned: tuple[str, ...] = ()  # the special moves they took along

    @property
    def special(self) -> str:
        return HEROES[character_of(self.character).key].special

    @property
    def weapon(self) -> Weapon:
        if self.stats.staff:
            return STAFF
        return BOW if self.stats.bow else SWORD

    @property
    def wears_robe(self) -> bool:
        return bool(self.stats.robe)

    def fighter(self, side: int) -> engine.Fighter:
        stats = self.stats
        health = HEALTH + round(_less(stats.max_health, _HALF_HEALTH) * _HALF_HEALTH)
        health = round(health * (1 + self.perks.get(MORE_HEALTH, 0) / 100))
        fighter = engine.Fighter(
            self.key,
            side,
            health,
            health,
            HIT * (1 + _less(stats.damage, _HALF_DAMAGE)),
            self.special,
            2 * self.spell,
            armour=_less(stats.defense, _HALF_ARMOUR),
            critical=min(_BEST_CRITICAL, CRITICAL + stats.luck / 100),
            learned=self.learned,
            kind=self.weapon.kind,
            weapon=self.weapon,
            focus=ROBE_FOCUS if self.wears_robe else 0,
        )
        return engine.with_perks(fighter, self.perks)


def _less(points: int, half: int) -> float:
    """0 for nothing, a half at *half* points, never quite 1."""
    return max(0, points) / (max(0, points) + half)


@dataclass
class Opponent(Duelist):
    """One that the bot plays with its own health and hits, and no special move."""

    health: int = HEALTH
    hit: int = HIT

    def fighter(self, side: int) -> engine.Fighter:
        return engine.Fighter(self.key, side, self.health, self.health, self.hit)


def _keep_the_pace(
    one: Duelist,
    two: Duelist,
    fighters: tuple[engine.Fighter, engine.Fighter],
) -> None:
    """Gear decides who has the edge, not how long a duel takes.

    Health and armour make both of them last longer and damage ends it sooner, so
    both hits are scaled back to the length of a duel without gear. Without this a
    duel between two geared members ran into the last round, and Mend, that heals
    a share of the health, grew with every tier: the Warrior won 7% against an
    equally geared Healer (38% without gear). Who has the edge does not change,
    because both get the same factor. Without gear it is 1.
    """
    pace = 1.0
    for who, fighter in zip((one, two), fighters, strict=True):
        if not isinstance(who, Opponent):  # the bot's health is the level's choice
            toughness = fighter.most / HEALTH / (1 - fighter.armour)
            pace *= toughness * HIT / fighter.hit
    for fighter in fighters:
        fighter.hit *= pace**0.5


class Duel:
    """The state of a duel. ``first`` lets the first duelist act first."""

    def __init__(
        self,
        one: Duelist,
        two: Duelist,
        *,
        first: bool = False,
        dice: random.Random | None = None,
    ) -> None:
        self.duelists = (one, two)
        self.fighters = (one.fighter(0), two.fighter(1))
        _keep_the_pace(one, two, self.fighters)
        self.choices: dict[int, str] = {}
        self.round = 1
        self.lines: list[str] = []  # what happened in the last round
        self.dids: list[engine.Did] = []
        self._seen = ""
        self._before = (1.0, 1.0)  # health shares when the last round began
        self._first = 0 if first else None
        self.dice = dice or random.SystemRandom()

    def fighter(self, key: int) -> engine.Fighter:
        return next(f for f in self.fighters if f.key == key)

    def other(self, key: int) -> engine.Fighter:
        return next(f for f in self.fighters if f.key != key)

    def name(self, key: int) -> str:
        return next(d.name for d in self.duelists if d.key == key)

    def choose(self, key: int, move: str) -> None:
        """Note a move; it may change until the other one chose too."""
        me = self.fighter(key)
        rest = me.rest
        if self.is_over or (move not in MOVES and move not in me.learned):
            raise DuelError("That is not possible now.")
        if rest and (move == SPECIAL or move in me.learned):
            raise DuelError(
                f"Your special move is ready again in {rest} "
                f"{'round' if rest == 1 else 'rounds'}.",
            )
        self.choices[key] = move

    @property
    def is_ready(self) -> bool:
        return len(self.choices) == len(self.fighters)

    @property
    def waiting_for(self) -> list[int]:
        return [f.key for f in self.fighters if f.key not in self.choices]

    def play(self) -> None:
        """Both chose: play the round."""
        self._before = self._shares()
        dids = self.dids = engine.play_round(
            self.fighters,
            {key: engine.act_of(move) for key, move in self.choices.items()},
            self.dice,
            seen=self._seen,
            first=self._first,
        )
        self.lines = [self._tell(did) for did in dids if self._is_worth_telling(did)]
        self._seen = next(
            (d.special for d in reversed(dids) if d.special and not d.improvised),
            self._seen,
        )
        self.choices = {}
        self.round += 1

    def _is_worth_telling(self, did: engine.Did) -> bool:
        """Who fell before their turn did nothing, against the bot."""
        fell = self._first is not None and not self.fighter(did.key).is_standing
        return bool(did.blows) or not (fell and did.key == self.fighters[1].key)

    def _tell(self, did: engine.Did) -> str:
        fighter, event = self.fighter(did.key), words.event_of(did)
        if fighter.weapon is not SWORD:
            event["weapon"] = fighter.weapon.key
        if did.move == DEFEND and fighter.focus and fighter.special:
            event["charged"] = True
        return words.tell(
            event,
            f"**{self.name(did.key)}**",
            f"**{self.name(self.other(did.key).key)}**",
        )

    @property
    def is_over(self) -> bool:
        return self.round > LONGEST or not all(f.is_standing for f in self.fighters)

    @property
    def winner(self) -> int | None:
        """The winner's key, or ``None`` for a draw. Only when it is over.

        When both fall in the same round, who was ahead before it wins.
        """
        left = self._shares()
        if left[0] == left[1]:
            left = self._before
        if left[0] == left[1]:
            return None
        return self.fighters[0 if left[0] > left[1] else 1].key

    @property
    def both_fell(self) -> bool:
        return not any(f.is_standing for f in self.fighters)

    def _shares(self) -> tuple[float, float]:
        one, two = self.fighters
        return one.health / one.most, two.health / two.most


def move_label(duel: Duel, key: int, move: str) -> tuple[str, str]:
    """Emoji and name of a move; a special move has the name of its own."""
    if move not in LABELS or move == SPECIAL:
        special = SPECIALS[duel.fighter(key).special if move == SPECIAL else move]
        return special.emoji, special.label
    return LABELS[move].emoji, LABELS[move].label


__all__ = [
    "Duel",
    "DuelError",
    "Duelist",
    "Opponent",
    "move_label",
]
