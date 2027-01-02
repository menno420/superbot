"""Offline encounter templates. Adventure owns each individual's mutable Foe.

Species and variant are free descriptions. Only registered senses, moves and
resistances are mechanical references. Never attach observations to a template.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from services.adventure.heroes import HEROES
from services.adventure.story import Enemy, stories
from services.fights import moves

SENSES = frozenset({"hearing", "sight", "scent", "vibration"})
_MONSTER = (moves.ATTACK, moves.DEFEND, moves.TRICK, moves.WIND_UP, moves.BIG_HIT)


def modifier(points: int) -> int:
    """Experimental d20 bonus. Keep all original points for later tuning."""
    if type(points) is not int or points < 0:
        raise ValueError("Skill points must be whole and nonnegative.")
    return min(4, points // 25)


def _check_enemy(enemy: Enemy) -> None:
    if not isinstance(enemy.key, str) or not re.fullmatch(
        "[a-z][a-z0-9_]{0,39}", enemy.key
    ):
        raise ValueError("Invalid creature key.")
    for value in (enemy.health, enemy.damage):
        if type(value) is not int or not 1 <= value <= 100:
            raise ValueError("Preview health and damage must be 1–100.")
    for share in (enemy.heals, enemy.scales):
        if type(share) not in (int, float) or not 0 <= share < 1:
            raise ValueError("Invalid healing or armour share.")
    for phase in (enemy, enemy.half):
        if phase is None:
            continue
        if any(
            not isinstance(side, str) or (side and side not in moves.KINDS)
            for side in (phase.weak, phase.strong)
        ):
            raise ValueError("Unknown damage type.")
        if phase.weak and phase.weak == phase.strong:
            raise ValueError("Conflicting resistance.")
        if (enemy.heals or enemy.scales) and not phase.weak:
            raise ValueError("Healing and armour need a counter.")


@dataclass(frozen=True)
class Creature:
    """A named individual in a scene, independent of allegiance."""

    enemy: Enemy
    species: str
    variant: str
    archetype: str
    temperament: str
    motive: str
    history: str
    limitation: str
    senses: tuple[str, ...]
    steam: int = 0
    immune: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _check_enemy(self.enemy)
        for text in (
            self.enemy.name,
            self.enemy.emoji,
            self.enemy.wind_up,
            self.species,
            self.variant,
            self.temperament,
            self.motive,
            self.history,
            self.limitation,
        ):
            if not isinstance(text, str) or not text.strip() or len(text) > 200:
                raise ValueError("Missing or overlong creature description.")
        if not isinstance(self.archetype, str) or self.archetype not in HEROES:
            raise ValueError("Unknown skill profile.")
        if type(self.steam) is not int or not 0 <= self.steam <= 10:
            raise ValueError("Invalid steam reserve.")
        if not self.senses:
            raise ValueError("Specify a way to perceive events.")
        for items, known in (
            (self.senses, SENSES),
            (self.immune, {"immobilize", "distract"}),
        ):
            if (
                not isinstance(items, tuple)
                or not all(isinstance(item, str) for item in items)
                or len(set(items)) != len(items)
                or set(items) - known
            ):
                raise ValueError("Unknown or repeated trait.")

    @property
    def skills(self) -> Mapping[str, int]:
        """Profile for checks, without gaining the hero's special move."""
        return MappingProxyType(HEROES[self.archetype].skills)

    @property
    def actions(self) -> tuple[str, ...]:
        """The standard fight repertoire implemented by fights.minds.monster."""
        return _MONSTER

    def can_observe(self, channel: str) -> bool:
        """Necessary, never sufficient. The encounter must expose the event."""
        return channel in self.senses


def catalogue(*rows: Creature) -> Mapping[str, Creature]:
    """Validate identities before building the read-only index."""
    index = {row.enemy.key: row for row in rows}
    if len(index) != len(rows):
        raise ValueError("Duplicate creature key.")
    return MappingProxyType(index)


CREATURES = catalogue(
    Creature(
        stories()["nightexpress"].enemies["engine"],
        "automaton",
        "steam inspector",
        "warrior",
        "literal",
        "Inspect every fare before the train stops.",
        "Its last unpaid fare cost the driver a week's wages.",
        "A chained wheel stops pursuit. The boiler cannot refill here.",
        ("hearing", "sight"),
        steam=2,
    ),
    Creature(
        Enemy(
            "wolf", "Briar", "🐺", 18, 4, "Briar crouches on three paws.", moves.CUNNING
        ),
        "wolf",
        "injured sentry",
        "scout",
        "protective",
        "Keep strangers out of the den.",
        "A snare cut her paw while she dragged a cub clear.",
        "She cannot give chase far. Leave the cub a path to safety.",
        ("scent", "hearing", "sight"),
    ),
    Creature(
        Enemy(
            "guard",
            "Mara",
            "🛡️",
            30,
            5,
            "Mara braces her lance.",
            moves.MAGIC,
            moves.FORCE,
        ),
        "human",
        "bridge watch",
        "warrior",
        "wary",
        "Bring the last refugees across.",
        "The old bridge collapsed during her first watch.",
        "She must stay by the winch. Help with the crossing.",
        ("hearing", "sight"),
    ),
    Creature(
        Enemy(
            "vampire",
            "Vell",
            "🦇",
            36,
            6,
            "The ink around Vell boils.",
            moves.FORCE,
            moves.MAGIC,
            heals=0.08,
        ),
        "vampire",
        "ink drinker",
        "mage",
        "curious",
        "Recover the stolen record of his name.",
        "The library erased him from its rolls.",
        "A hard blow spills his ink and stops regeneration.",
        ("hearing", "vibration"),
    ),
    Creature(
        Enemy(
            "elemental",
            "Kiln",
            "🌋",
            38,
            6,
            "Four currents knot together.",
            moves.CUNNING,
            scales=0.25,
        ),
        "fire and tide",
        "confluence elemental",
        "wanderer",
        "restless",
        "Keep the glassworks warm through winter.",
        "The furnace cracked and let the sea in.",
        "Sustained overload consumes its core. Break the rhythm.",
        ("vibration", "sight"),
    ),
    Creature(
        Enemy(
            "ghost",
            "Linn",
            "👻",
            23,
            4,
            "The station lights flicker.",
            moves.MAGIC,
            moves.FORCE,
        ),
        "ghost",
        "platform echo",
        "healer",
        "patient",
        "Lead the lost to the last train.",
        "She used to ring the bell at midnight.",
        "No grip without telekinesis. Follow the sound of the bell.",
        ("hearing", "sight"),
        immune=("immobilize",),
    ),
)
