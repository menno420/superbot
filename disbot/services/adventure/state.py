"""One adventure as a value: everything needed to go on after a restart.

It is stored as JSON after every turn. Add a field with a default and old
adventures keep working; :data:`VERSION` is for a change that a default cannot
cover.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from services.adventure.heroes import HEROES, HeroClass
from services.adventure.levels import Level, level_of
from utils.skill_trees import HEALTH

VERSION = 1


@dataclass(frozen=True)
class Trained:
    """What a member learned outside the story and brings along."""

    lowest: dict[str, int] = field(default_factory=dict)  # their die, by skill
    spell: int = 0  # added to a special move
    perks: dict[str, int] = field(default_factory=dict)  # skill_trees.perks
    moves: tuple[str, ...] = ()  # learned special moves


@dataclass
class Hero:
    user_id: int
    kind: str
    health: int
    rest: int = 0  # rounds until the special move is ready again
    is_gone: bool = False  # left the adventure
    lowest: dict[str, int] = field(default_factory=dict)  # die, by skill
    spell: int = 0  # what trained Magic adds to a special move
    perks: dict[str, int] = field(default_factory=dict)  # what their skills do
    moves: list[str] = field(default_factory=list)  # learned special moves
    status: dict[str, int] = field(default_factory=dict)  # rounds left

    @property
    def most(self) -> int:
        """Their health when nothing hurts."""
        return round(self.hero_class.health * (1 + self.perks.get(HEALTH, 0) / 100))

    @property
    def hero_class(self) -> HeroClass:
        return HEROES[self.kind]

    @property
    def is_standing(self) -> bool:
        return self.health > 0 and not self.is_gone


@dataclass
class Foe:
    """The enemy of the fight that is going on."""

    key: str
    health: int
    most: int
    round: int = 1
    winding_up: bool = False
    calm: int = 0  # rounds since the last big hit
    seen: str = ""  # the last special move of the party, for who improvises
    guarding: bool = False  # it defends in the next round
    status: dict[str, int] = field(default_factory=dict)  # rounds left
    open: int = 0  # rounds that it can't heal and its scales don't help
    changed: bool = False  # below half of its health it can have another weak side


@dataclass
class Adventure:
    story: str
    level_key: int
    scene: str
    turn: int = 1
    heroes: list[Hero] = field(default_factory=list)
    items: list[str] = field(default_factory=list)
    choices: dict[int, str] = field(default_factory=dict)  # this turn, by member
    foe: Foe | None = None
    events: list[dict[str, Any]] = field(default_factory=list)  # of the last turn
    ending: str | None = None
    planned: str = ""  # what the Dungeon Master chose from this scene's menu
    onward: str = ""  # in a detour: where the party was going
    version: int = VERSION

    @property
    def level(self) -> Level:
        return level_of(self.level_key)

    def hero(self, user_id: int) -> Hero | None:
        return next((h for h in self.heroes if h.user_id == user_id), None)

    @property
    def party(self) -> list[Hero]:
        """Everybody who still plays, also who is knocked out."""
        return [h for h in self.heroes if not h.is_gone]

    @property
    def to_move(self) -> list[Hero]:
        """Who can choose this turn: in a fight only who is standing."""
        return [h for h in self.party if h.is_standing] if self.foe else self.party

    @property
    def waiting_for(self) -> list[Hero]:
        return [h for h in self.to_move if h.user_id not in self.choices]

    def to_json(self) -> dict[str, Any]:
        raw = asdict(self)
        # Left out when empty, so that an older bot can still read the adventure.
        for added in ("planned", "onward"):
            if not raw[added]:
                del raw[added]
        raw["choices"] = {str(k): v for k, v in self.choices.items()}
        return raw

    @classmethod
    def from_json(cls, raw: dict[str, Any]) -> Adventure:
        data = dict(raw)
        data["heroes"] = [Hero(**h) for h in raw["heroes"]]
        data["foe"] = Foe(**raw["foe"]) if raw.get("foe") else None
        data["choices"] = {int(k): v for k, v in raw.get("choices", {}).items()}
        return cls(**data)


__all__ = ["VERSION", "Adventure", "Foe", "Hero", "Trained"]
