"""One round of a fight: everybody chose, now it all happens.

Pure: fighters and choices go in, health changes, and one :class:`Did` per
fighter comes out. A game turns those into its own words. Nothing here knows a
game, Discord or the database.

Everybody chooses before anything happens, so nobody has the advantage of
starting. The numbers were chosen by calculating perfect play between two equal
duelists (2026-12-24): resting special moves aside, the best mix is about 47%
Attack, 28% Defend and 25% Trick, so none of them is useless or always right.
Two different characters win between 44% and 56% against each other, except the
Healer against the Warrior (61%).
"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from services.fights.moves import (
    ATTACK,
    BIG_HIT,
    CUNNING,
    DEFEND,
    FIREBALL,
    FORCE,
    GUARD,
    IMPROVISE,
    MEND,
    SPECIAL,
    SPECIALS,
    TRICK,
    TRIP,
)

SPECIAL_REST = 3  # rounds
BIG_TIMES = 2.2

_GUARDED = 0.25  # of a normal hit on somebody who defends
_BACK = 0.9  # what they hit back with
_THROUGH = 1.25  # a trick on somebody who defends
_HALF_TRICK = 0.5  # a trick on somebody who does something else
_MEND = 0.3  # of the health of who mends
_WEAK = 1.3
_STRONG = 0.85
_CRITICAL = 1.5
_SPREAD = (75, 125)  # percent

# How a hit ended.
HIT = "hit"
GUARDED = "guarded"  # Defend held it, and hit back
BLOCKED = "blocked"  # a big hit on somebody who defends, or on a shield wall
THROUGH = "through"  # a trick got past Defend
TOO_LATE = "too_late"  # a trick against somebody who hit first


@dataclass
class Fighter:
    key: int
    side: int
    health: int
    most: int
    hit: float  # a normal hit, on average
    special: str = ""
    spell: int = 0  # added to a special move
    rest: int = 0  # rounds until the special move is ready again
    armour: float = 0.0  # the share of every hit that it stops
    critical: float = 0.0  # the chance of a harder hit
    kind: str = FORCE  # what a normal hit is made of
    weak: str = ""
    strong: str = ""

    @property
    def is_standing(self) -> bool:
        return self.health > 0


@dataclass(frozen=True)
class Act:
    move: str
    targets: tuple[int, ...] = ()  # nobody in particular: the first opponent


@dataclass
class Blow:
    target: int
    amount: int
    how: str = HIT
    critical: bool = False
    back: int = 0  # what the target hit back
    felt: str = ""  # "weak" or "strong", when the target is


@dataclass
class Did:
    """What one fighter did in a round."""

    key: int
    move: str
    special: str = ""
    improvised: bool = False
    lost: bool = False  # tripped before anything came of it
    healed: int = 0
    blows: list[Blow] = field(default_factory=list)

    @property
    def damage(self) -> int:
        return sum(blow.amount for blow in self.blows)


def play_round(
    fighters: Sequence[Fighter],
    acts: Mapping[int, Act],
    dice: random.Random,
    *,
    seen: str = "",
    first: int | None = None,
) -> list[Did]:
    """Play one round and change the fighters' health and rest.

    Who has no act defends. *seen* is the last special move of this fight, for who
    improvises. With *first* that side acts before the other, and who falls does
    not hit any more: for players against the bot, where a draw is no fun.
    """
    return _Round(fighters, acts, dice, seen, first).play()


class _Round:
    def __init__(
        self,
        fighters: Sequence[Fighter],
        acts: Mapping[int, Act],
        dice: random.Random,
        seen: str,
        first: int | None,
    ) -> None:
        self.all = {f.key: f for f in fighters if f.is_standing}
        self.acts = {key: acts.get(key, Act(DEFEND)) for key in self.all}
        self.dice = dice
        self.first = first
        self.did = {key: Did(key, act.move) for key, act in self.acts.items()}
        self._choose_specials(seen)
        self.walls = {
            self.all[k].side for k, d in self.did.items() if d.special == GUARD
        }
        self._trip()

    def _choose_specials(self, seen: str) -> None:
        using = [k for k, act in self.acts.items() if act.move == SPECIAL]
        for key in using:
            self.did[key].special = self.all[key].special
        examples = [
            d.special for d in self.did.values() if d.special not in ("", IMPROVISE)
        ]
        example = examples[-1] if examples else seen
        for key in using:
            if self.did[key].special == IMPROVISE:
                self.did[key].improvised = True
                self.did[key].special = example or self.dice.choice(
                    [k for k in SPECIALS if k != IMPROVISE],
                )

    def _trip(self) -> None:
        """Who is tripped does nothing, unless they are tripping somebody too."""
        for key, did in self.did.items():
            if did.special != TRIP:
                continue
            for target in self._targets(key):
                if self.all[target].side in self.walls:
                    continue
                if self.did[target].special != TRIP:
                    self.did[target].lost = True

    def _targets(self, key: int) -> list[int]:
        me = self.all[key]
        others = [k for k, f in self.all.items() if f.side != me.side]
        wanted = [k for k in self.acts[key].targets if k in others]
        return wanted or others[:1]

    def play(self) -> list[Did]:
        if self.first is None:
            groups = [list(self.all)]
        else:
            groups = [
                [k for k, f in self.all.items() if (f.side == self.first) is mine]
                for mine in (True, False)
            ]
        for group in groups:
            # Healing comes first, then every hit of this group lands together.
            acting = [k for k in group if self.all[k].is_standing]
            for key in acting:
                self._rest(key)
                self._heal(key)
            pain: dict[int, int] = {}
            for key in acting:
                for blow in self._hits(key):
                    self.did[key].blows.append(blow)
                    pain[blow.target] = pain.get(blow.target, 0) + blow.amount
                    pain[key] = pain.get(key, 0) + blow.back
            for key, amount in pain.items():
                hurt = self.all[key]
                hurt.health = max(0, hurt.health - amount)
        return list(self.did.values())

    def _rest(self, key: int) -> None:
        me = self.all[key]
        if self.did[key].move == SPECIAL:
            me.rest = SPECIAL_REST
        elif me.rest:
            me.rest -= 1

    def _heal(self, key: int) -> None:
        me, did = self.all[key], self.did[key]
        if did.special != MEND or did.lost:
            return
        did.healed = round(me.most * _MEND) + me.spell
        for friend in self.all.values():
            if friend.side == me.side and friend.is_standing:
                friend.health = min(friend.most, friend.health + did.healed)

    def _hits(self, key: int) -> list[Blow]:
        did = self.did[key]
        if did.lost or did.move == DEFEND:
            return []
        me = self.all[key]
        times, kind, extra = 1.0, me.kind, 0
        if did.move == BIG_HIT:
            times = BIG_TIMES
        elif did.move == TRICK:
            kind = CUNNING
        elif did.move == SPECIAL:
            special = SPECIALS[did.special]
            times, kind, extra = special.hit, special.kind, me.spell
        elif did.move != ATTACK:
            return []
        if not times:
            return []
        return [
            self._hit(key, target, times, kind, extra) for target in self._targets(key)
        ]

    def _hit(self, key: int, target: int, times: float, kind: str, extra: int) -> Blow:
        me, other = self.all[key], self.all[target]
        move, special = self.did[key].move, self.did[key].special
        if other.side in self.walls:
            return Blow(target, 0, BLOCKED)
        theirs = self.did[target]
        defends = theirs.move == DEFEND and not theirs.lost
        how, back = HIT, 0
        if move == TRICK:
            hits_me = (
                theirs.move == ATTACK
                and not theirs.lost
                and key in self._targets(target)
            )
            if hits_me:
                return Blow(target, 0, TOO_LATE)
            how, times = (THROUGH, _THROUGH) if defends else (HIT, _HALF_TRICK)
        elif defends and move == ATTACK:
            how, times = GUARDED, _GUARDED
            if me.side not in self.walls:
                back = self._amount(other, me, _BACK, other.kind)[0]
        elif defends and (move == BIG_HIT or special == FIREBALL):
            return Blow(target, 0, BLOCKED)
        amount, critical = self._amount(me, other, times, kind, extra)
        felt = (
            "weak" if other.weak == kind else "strong" if other.strong == kind else ""
        )
        return Blow(target, amount, how, critical, back, felt)

    def _amount(
        self,
        me: Fighter,
        other: Fighter,
        times: float,
        kind: str,
        extra: int = 0,
    ) -> tuple[int, bool]:
        critical = self.dice.random() < me.critical
        amount = me.hit * times * self.dice.randint(*_SPREAD) / 100 + extra
        if critical:
            amount *= _CRITICAL
        if kind == other.weak:
            amount *= _WEAK
        elif kind == other.strong:
            amount *= _STRONG
        return max(1, round(amount * (1 - other.armour))), critical


__all__ = [
    "BIG_TIMES",
    "BLOCKED",
    "GUARDED",
    "HIT",
    "SPECIAL_REST",
    "THROUGH",
    "TOO_LATE",
    "Act",
    "Blow",
    "Did",
    "Fighter",
    "play_round",
]
