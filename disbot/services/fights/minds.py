"""How an opponent that the bot plays chooses its moves."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Protocol

from services.fights.moves import (
    ATTACK,
    BIG_HIT,
    DEFEND,
    FIREBALL,
    SPECIAL,
    TRICK,
    WIND_UP,
)

_LONGEST_CALM = 2  # rounds; then it winds up for sure: no fight without a choice
_WIND_UP_CHANCE = 0.35
_GUARD_CHANCE = 0.25
_TRICK_CHANCE = 0.4
# Attack, Defend and Trick of a very good duelist, by the weapon both hold.
_MIXES = {"sword": (47, 28, 25), "staff": (46, 41, 13), "bow": (50, 28, 22)}


class Mood(Protocol):
    """What everybody can see coming; the game stores it."""

    winding_up: bool
    guarding: bool
    calm: int  # rounds since the last big hit


@dataclass
class Plan:
    """A :class:`Mood` for a game that has nowhere else to keep one."""

    winding_up: bool = False
    guarding: bool = False
    calm: int = 0


def monster(mood: Mood, dice: random.Random) -> str:
    """The move of an enemy that shows what it is going to do."""
    if mood.winding_up:
        return BIG_HIT
    if mood.guarding:
        return DEFEND
    if mood.calm >= _LONGEST_CALM or dice.random() < _WIND_UP_CHANCE:
        return WIND_UP
    # Hidden, so only defending is no way to win.
    return TRICK if dice.random() < _TRICK_CHANCE else ATTACK


def after(mood: Mood, move: str, tripped: bool, dice: random.Random) -> None:
    """Its round is over: what does it show for the next one?"""
    if tripped:
        mood.winding_up = mood.guarding = False
        mood.calm = 0
        return
    mood.guarding = False
    mood.winding_up = move == WIND_UP
    if move == BIG_HIT:
        mood.calm = 0
    elif move in (ATTACK, TRICK):
        mood.calm += 1
        mood.guarding = mood.calm < _LONGEST_CALM and dice.random() < _GUARD_CHANCE


def duelist(
    special: str,
    rest: int,
    other_special: str,
    other_rest: int,
    dice: random.Random,
    learned: tuple[str, ...] = (),
    weapon: str = "sword",
) -> str:
    """The bot in a duel: about the mix of a very good player, never predictable."""
    if special and not rest and dice.random() < 0.4:
        return dice.choice([SPECIAL, *learned])
    weights = list(_MIXES[weapon])
    if other_special == FIREBALL and not other_rest:
        weights = [30, 48, 22]
    return dice.choices([ATTACK, DEFEND, TRICK], weights)[0]


__all__ = ["Mood", "Plan", "after", "duelist", "monster"]
