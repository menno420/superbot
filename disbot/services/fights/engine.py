"""One round of a fight: everybody chose, now it all happens.

Pure: fighters and choices go in, health changes, and one :class:`Did` per
fighter comes out. A game turns those into its own words. Nothing here knows a
game, Discord or the database.

Everybody chooses before anything happens, so nobody has the advantage of
starting. With perfect play between two equal duelists with swords, resting
special moves aside, the best mix is about 43% Attack, 35% Defend and 22% Trick,
so none of them is useless or always right. Two different characters win between
44% and 56% against each other, except the Healer against the Warrior (61%).
A staff and a bow change a few of these rules (``moves.Weapon``);
``tools/game_sim/fight_sim.py`` measures all of it.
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
    FORCE,
    IMPROVISE,
    OWN,
    POISON,
    SPECIAL,
    SPECIAL_REST,
    SPECIALS,
    STATUS_ROUNDS,
    STRONG,
    SWORD,
    TOUGH,
    TRICK,
    WEAK,
    Special,
    Weapon,
)
from utils import skill_trees as trees

BIG_TIMES = 2.2

_THROUGH = 1.25  # a trick on somebody who defends
_HALF_TRICK = 0.5  # a trick on somebody who does something else
_WEAK = 1.3
_STRONG = 0.85
_CRITICAL = 1.5
_POISON = 0.05  # of the most health of who has it, every round
_STATUS = 0.3  # harder, softer or less hurt
_MOST_ARMOUR = 0.6
_SPREAD = (75, 125)  # percent

# How a hit ended.
HIT = "hit"
GUARDED = "guarded"  # Defend held it, and hit back
BLOCKED = "blocked"  # a big hit on somebody who defends, or on a shield wall
THROUGH = "through"  # a trick got past Defend
TOO_LATE = "too_late"  # a trick against somebody who hit first
GRAZED = "grazed"  # a trick that still reached somebody who hit first
MISSED = "missed"  # bad luck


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
    learned: tuple[str, ...] = ()  # more special moves
    status: dict[str, int] = field(default_factory=dict)  # rounds left
    weapon: Weapon = SWORD
    focus: int = 0  # rounds that Defend takes off the rest of a special move
    # What skills add, as shares.
    tricks: float = 0.0
    counter: float = 0.0
    specials: float = 0.0
    healing: float = 0.0

    @property
    def is_standing(self) -> bool:
        return self.health > 0


def with_perks(fighter: Fighter, perks: Mapping[str, int]) -> Fighter:
    """Add what somebody learned (``skill_trees.perks``), all but the health."""

    def share(effect: str) -> float:
        return perks.get(effect, 0) / 100

    fighter.hit *= 1 + share(trees.HIT)
    fighter.armour = min(_MOST_ARMOUR, fighter.armour + share(trees.ARMOUR))
    fighter.critical += share(trees.CRITICAL)
    fighter.tricks = share(trees.TRICKS)
    fighter.counter = share(trees.COUNTER)
    fighter.specials = share(trees.SPECIALS)
    fighter.healing = share(trees.HEALING)
    return fighter


@dataclass(frozen=True)
class Act:
    move: str
    targets: tuple[int, ...] = ()  # nobody in particular: the first opponent
    special: str = ""  # a learned one; empty is the own one


def act_of(choice: str) -> Act:
    """What a player chose: a move, or the key of a learned special move."""
    return Act(SPECIAL, special=choice) if choice in SPECIALS else Act(choice)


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
    poison: int = 0  # what poison took from them after everything else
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
        self.walls = {self.all[k].side for k in self.did if self._special(k).wall}
        self._trip()

    def _special(self, key: int) -> Special:
        """The special move somebody makes; one that does nothing for the others."""
        return SPECIALS.get(self.did[key].special, _NOTHING)

    def _choose_specials(self, seen: str) -> None:
        using = [k for k, act in self.acts.items() if act.move == SPECIAL]
        for key in using:
            self.did[key].special = self.acts[key].special or self.all[key].special
        examples = [
            d.special for d in self.did.values() if d.special not in ("", IMPROVISE)
        ]
        example = examples[-1] if examples else seen
        for key in using:
            if self.did[key].special == IMPROVISE:
                self.did[key].improvised = True
                self.did[key].special = example or self.dice.choice(
                    [k for k in OWN if k != IMPROVISE],
                )

    def _trip(self) -> None:
        """Who is tripped does nothing, unless they are tripping somebody too."""
        for key in self.did:
            if not self._special(key).trips:
                continue
            for target in self._targets(key):
                if self.all[target].side in self.walls:
                    continue
                its = self._special(target)
                if not its.trips and not its.dodges:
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
            for key in acting:
                self._drain(key)
        self._statuses()
        return list(self.did.values())

    def _drain(self, key: int) -> None:
        me, did = self.all[key], self.did[key]
        if self._special(key).drains and me.is_standing:
            did.healed = min(me.most - me.health, round(did.damage * (1 + me.healing)))
            me.health += did.healed

    def _statuses(self) -> None:
        """Poison works, everything wears off a round, and the new ones begin."""
        for key, fighter in self.all.items():
            if fighter.status.get(POISON) and fighter.is_standing:
                took = min(fighter.health, max(1, round(fighter.most * _POISON)))
                fighter.health -= took
                self.did[key].poison = took
            fighter.status = {s: n - 1 for s, n in fighter.status.items() if n > 1}
        for key, did in self.did.items():
            special = self._special(key)
            if did.lost:
                continue
            for friend in self.all.values():
                if special.gives and friend.side == self.all[key].side:
                    friend.status[special.gives] = STATUS_ROUNDS
            if special.puts:
                for blow in did.blows:
                    if blow.amount:
                        self.all[blow.target].status[special.puts] = STATUS_ROUNDS

    def _rest(self, key: int) -> None:
        me = self.all[key]
        if self.did[key].move == SPECIAL:
            me.rest = self._special(key).rest
        elif me.rest:
            me.rest -= 1
            if self.did[key].move == DEFEND and not self.did[key].lost:
                me.rest = max(0, me.rest - me.focus)

    def _heal(self, key: int) -> None:
        me, did = self.all[key], self.did[key]
        special = self._special(key)
        share = special.mends or special.heals
        if not share or did.lost:
            return
        did.healed = round((me.most * share + me.spell) * (1 + me.healing))
        for friend in self.all.values():
            if friend is me or (special.mends and friend.side == me.side):
                if friend.is_standing:
                    friend.health = min(friend.most, friend.health + did.healed)
        if special.heals:
            me.status.pop(POISON, None)
            me.status.pop(WEAK, None)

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
            special = self._special(key)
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
        move, special = self.did[key].move, self._special(key)
        if other.side in self.walls or self._dodges(target):
            return Blow(target, 0, BLOCKED)
        if special.luck:
            times *= self.dice.choice(special.luck)
            if not times:
                return Blow(target, 0, MISSED)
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
                if not me.weapon.graze:
                    return Blow(target, 0, TOO_LATE)
                how, times = GRAZED, me.weapon.graze
            else:
                how, times = (THROUGH, _THROUGH) if defends else (HIT, _HALF_TRICK)
        elif defends and move == ATTACK:
            how, times = GUARDED, me.weapon.through_guard
            back_with = other.weapon.hit_back * (1 + other.counter)
            if me.side not in self.walls:
                back = self._amount(other, me, back_with, other.kind)[0]
        elif defends and move == BIG_HIT:
            return Blow(target, 0, BLOCKED)
        elif defends and move == SPECIAL:
            times *= special.against_defend
            if not times:
                return Blow(target, 0, BLOCKED)
        if move == TRICK:
            times *= 1 + me.tricks
        elif move == SPECIAL:
            times, extra = times * (1 + me.specials), round(extra * (1 + me.specials))
        amount, critical = self._amount(
            me, other, times, kind, extra, pierces=special.pierces
        )
        felt = (
            "weak" if other.weak == kind else "strong" if other.strong == kind else ""
        )
        return Blow(target, amount, how, critical, back, felt)

    def _dodges(self, key: int) -> bool:
        return self._special(key).dodges and not self.did[key].lost

    def _amount(
        self,
        me: Fighter,
        other: Fighter,
        times: float,
        kind: str,
        extra: int = 0,
        *,
        pierces: bool = False,
    ) -> tuple[int, bool]:
        critical = self.dice.random() < me.critical
        amount = me.hit * times * self.dice.randint(*_SPREAD) / 100 + extra
        if critical:
            amount *= _CRITICAL
        if kind == other.weak:
            amount *= _WEAK
        elif kind == other.strong:
            amount *= _STRONG
        if me.status.get(STRONG):
            amount *= 1 + _STATUS
        if me.status.get(WEAK):
            amount *= 1 - _STATUS
        if not pierces:
            amount *= 1 - other.armour
            if other.status.get(TOUGH):
                amount *= 1 - _STATUS
        return max(1, round(amount)), critical


_NOTHING = Special("", "", "", "")


__all__ = [
    "BIG_TIMES",
    "BLOCKED",
    "GRAZED",
    "GUARDED",
    "HIT",
    "MISSED",
    "SPECIAL_REST",
    "THROUGH",
    "TOO_LATE",
    "Act",
    "Blow",
    "Did",
    "Fighter",
    "act_of",
    "play_round",
    "with_perks",
]
