"""What a fighter can do. Every game shows the same moves with the same names.

Attack, Defend and Trick beat each other in turn; a special move is the fourth
choice, belongs to a character, and has to rest after it was used. Members can learn
more special moves (utils.skill_trees). All of somebody's special moves rest
together, so knowing more of them gives more choice and not more hits.
"""

from __future__ import annotations

from dataclasses import dataclass, field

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
OWN = (GUARD, TRIP, FIREBALL, MEND, IMPROVISE)  # one per character

# What stays on a fighter for some rounds after a special move.
POISON = "poison"
WEAK = "weak"
STRONG = "strong"
TOUGH = "tough"
STATUS_ROUNDS = 3
STATUSES: dict[str, tuple[str, str]] = {
    POISON: ("☠️", "poisoned"),
    WEAK: ("😵", "confused"),
    STRONG: ("🎺", "brave"),
    TOUGH: ("🪨", "hard as stone"),
}

SPECIAL_REST = 3  # rounds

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
class Weapon:
    """What somebody fights with: it changes what Attack, Defend and Trick do.

    The defaults are a sword, or bare hands: what every fight did before there
    was anything else. ``tools/game_sim/fight_sim.py`` measures the balance.
    """

    key: str
    label: str
    emoji: str
    description: str
    kind: str = FORCE  # what a normal hit is made of
    through_guard: float = 0.25  # the share that somebody who defends still feels
    hit_back: float = 0.9  # what its own guard hits back with
    graze: float = 0.0  # the share of a trick that still reaches who attacks


SWORD = Weapon("sword", "Sword", "⚔️", "hits back from a guard")
STAFF = Weapon(
    "staff",
    "Staff",
    "🪄",
    "your Attack is a spell, so a guard stops less of it; your own guard hits back "
    "less hard",
    kind=MAGIC,
    through_guard=0.4,
    hit_back=0.7,
)
BOW = Weapon(
    "bow",
    "Bow",
    "🏹",
    "your Trick still grazes somebody who attacks you; your guard hits back less hard",
    kind=CUNNING,
    hit_back=0.7,
    graze=0.4,
)
WEAPONS: dict[str, Weapon] = {w.key: w for w in (SWORD, STAFF, BOW)}

ROBE_FOCUS = 1  # rounds that Defend takes off the rest, on top of the usual one
ROBE_DESCRIPTION = (
    "every Defend brings your special move a round closer; a robe protects less "
    "than a chestplate"
)


@dataclass(frozen=True)
class Special(Move):
    hit: float = 0.0  # times a normal hit
    kind: str = FORCE
    against_defend: float = 1.0  # the share that somebody who defends still feels
    pierces: bool = False  # armour does not help
    luck: tuple[float, ...] = ()  # one of these times the hit, by chance
    wall: bool = False  # nobody on this side is hurt
    dodges: bool = False  # who does it is not hurt
    trips: bool = False
    mends: float = 0.0  # health for everybody on this side, as a share
    heals: float = 0.0  # health for who does it
    drains: bool = False  # who does it gets the damage as health
    gives: str = ""  # a status for this side
    puts: str = ""  # a status for who is hit
    rest: int = field(default=SPECIAL_REST)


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
            wall=True,
        ),
        Special(
            TRIP,
            "Trip",
            "🪢",
            "a small hit, and the enemy loses its turn",
            hit=0.7,
            kind=CUNNING,
            trips=True,
        ),
        Special(
            FIREBALL,
            "Fireball",
            "🔥",
            "a very hard hit, but Defend stops it",
            hit=2.4,
            kind=MAGIC,
            against_defend=0.0,
        ),
        Special(
            MEND,
            "Mend",
            "✨",
            "everybody on your side gets health back",
            mends=0.3,
        ),
        Special(
            IMPROVISE,
            "Improvise",
            "🎭",
            "the last special move somebody made, or a random one",
        ),
        # Learned in the skill trees; the keys are those of the skills.
        Special(
            "heavy_blow",
            "Heavy blow",
            "🔨",
            "a hard hit; Defend stops half of it",
            hit=1.7,
            against_defend=0.5,
        ),
        Special(
            "stone_skin",
            "Stone skin",
            "🪨",
            f"a small hit, and your side is hurt 30% less for {STATUS_ROUNDS} rounds",
            hit=0.9,
            gives=TOUGH,
        ),
        Special(
            "sidestep",
            "Sidestep",
            "💨",
            "nothing hits you this round, and a small hit",
            hit=0.7,
            kind=CUNNING,
            dodges=True,
        ),
        Special(
            "poison_blade",
            "Poison blade",
            "☠️",
            f"a small hit, and poison for {STATUS_ROUNDS} rounds",
            hit=0.7,
            kind=CUNNING,
            puts=POISON,
        ),
        Special(
            "weak_spot",
            "Weak spot",
            "🎯",
            "a good hit that no guard or armour helps against",
            hit=1.4,
            pierces=True,
        ),
        Special(
            "confuse",
            "Confuse",
            "😵",
            f"a small hit, and the enemy hits 30% softer for {STATUS_ROUNDS} rounds",
            hit=1.0,
            kind=CUNNING,
            puts=WEAK,
        ),
        Special(
            "drain",
            "Drain",
            "🩸",
            "a normal hit, and you get that much health",
            hit=0.85,
            kind=MAGIC,
            drains=True,
        ),
        Special(
            "lightning",
            "Lightning",
            "⚡",
            "anything from a tap to a huge hit",
            hit=1.0,
            kind=MAGIC,
            luck=(0.5, 1.0, 2.0, 3.0),
        ),
        Special(
            "second_wind",
            "Second wind",
            "💗",
            "you get a lot of health back, and poison and confusion are gone",
            heals=0.35,
        ),
        Special(
            "courage",
            "Courage",
            "🎺",
            f"a small hit, and your side hits 30% harder for {STATUS_ROUNDS} rounds",
            hit=0.9,
            gives=STRONG,
        ),
        Special(
            "coin_toss",
            "Coin toss",
            "🪙",
            "heads: a huge hit; tails: nothing",
            hit=1.0,
            luck=(0.0, 3.2),
        ),
        Special(
            "lucky_charm",
            "Lucky charm",
            "🍀",
            "a normal hit, and your special moves rest only 1 round",
            hit=1.1,
            rest=1,
        ),
    )
}


def statuses(on: dict[str, int]) -> str:
    """What is on a fighter, for a screen: "☠️ poisoned 2"."""
    return " · ".join(
        f"{STATUSES[key][0]} {STATUSES[key][1]} {rounds}"
        for key, rounds in on.items()
        if key in STATUSES
    )


__all__ = [
    "Weapon",
    "WEAPONS",
    "SWORD",
    "STAFF",
    "ROBE_FOCUS",
    "ROBE_DESCRIPTION",
    "BOW",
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
    "OWN",
    "POISON",
    "SPECIAL",
    "SPECIALS",
    "SPECIAL_REST",
    "STATUSES",
    "STATUS_ROUNDS",
    "STRONG",
    "TOUGH",
    "TRICK",
    "TRIP",
    "WEAK",
    "WIND_UP",
    "Move",
    "Special",
    "statuses",
]
