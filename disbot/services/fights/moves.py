"""What a fighter can do. Every game shows the same moves with the same names.

Attack, Defend and Trick beat each other in turn; a special move is the fourth
choice, belongs to a character, and has to rest after it was used.
"""

from __future__ import annotations

from dataclasses import dataclass

ATTACK = "attack"
DEFEND = "defend"
TRICK = "trick"
SPECIAL = "special"
MOVES = (ATTACK, DEFEND, TRICK, SPECIAL)

# Only opponents that the bot plays make these two.
WIND_UP = "wind_up"
BIG_HIT = "big_hit"

GUARD = "guard"
TRIP = "trip"
FIREBALL = "fireball"
MEND = "mend"
IMPROVISE = "improvise"

# What a hit is made of; an opponent can be weak or strong against one of them.
FORCE = "force"
MAGIC = "magic"
CUNNING = "cunning"
KINDS: dict[str, tuple[str, str]] = {
    FORCE: ("💪", "force"),
    MAGIC: ("✨", "magic"),
    CUNNING: ("🌀", "tricks"),
}


@dataclass(frozen=True)
class Move:
    key: str
    label: str
    emoji: str
    description: str


@dataclass(frozen=True)
class Special(Move):
    hit: float = 0.0  # times a normal hit
    kind: str = FORCE


LABELS: dict[str, Move] = {
    m.key: m
    for m in (
        Move(ATTACK, "Attack", "⚔️", "a normal hit; it beats a Trick"),
        Move(
            DEFEND,
            "Defend",
            "🛡️",
            "a normal hit does little and you hit back, and a big hit does nothing",
        ),
        Move(
            TRICK, "Trick", "🌀", "gets past who defends; fails against who attacks you"
        ),
        Move(SPECIAL, "Special move", "🌟", "the move of your character"),
    )
}

SPECIALS: dict[str, Special] = {
    s.key: s
    for s in (
        Special(
            GUARD,
            "Shield wall",
            "🛡️",
            "nobody on your side is hurt this round, and a small hit",
            hit=0.6,
        ),
        Special(
            TRIP,
            "Trip",
            "🪢",
            "a small hit, and the enemy loses its turn",
            hit=0.7,
            kind=CUNNING,
        ),
        Special(
            FIREBALL,
            "Fireball",
            "🔥",
            "a very hard hit, but Defend stops it",
            hit=2.4,
            kind=MAGIC,
        ),
        Special(MEND, "Mend", "✨", "everybody on your side gets health back"),
        Special(
            IMPROVISE,
            "Improvise",
            "🎭",
            "the last special move somebody made, or a random one",
        ),
    )
}


__all__ = [
    "ATTACK",
    "BIG_HIT",
    "CUNNING",
    "DEFEND",
    "FIREBALL",
    "FORCE",
    "GUARD",
    "IMPROVISE",
    "KINDS",
    "LABELS",
    "MAGIC",
    "MEND",
    "MOVES",
    "SPECIAL",
    "SPECIALS",
    "TRICK",
    "TRIP",
    "WIND_UP",
    "Move",
    "Special",
]
