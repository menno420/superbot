"""The six skill trees: what you can learn, what it costs, and what it gives.

Pure: no Discord, no database. There is a tree for every stat, in three rings that
open at level 1, 10 and 20 of that stat. Every skill helps in a small game **and**
in a fight or an adventure; two skills per tree are moves
(:mod:`services.fights.moves` has what they do).

A level of a stat gives a point for its own tree, a game level gives a point for
any tree. So everything can be learned, and what you do most comes first.
"""

from __future__ import annotations

import random
from collections.abc import Mapping
from dataclasses import dataclass, field

from utils.characters import AGILITY, HEART, LUCK, MAGIC, STATS, STRENGTH, WITS, Stat
from utils.equipment import EffectiveStats

RINGS = (1, 10, 20)  # the level of the stat that opens a ring
TAKE_ALONG = 3  # learned moves in a fight, next to the move of your character

# What a skill can give, and how a screen says it. The first group is for the small
# games, the second for fights and adventures. ``luck`` is in both.
MINING_POWER = "mining_power"
LOOT_BONUS = "loot_bonus"
FISHING_POWER = "fishing_power"
BITE_LUCK = "bite_luck"
FREE_DIG = "free_dig"
WOOD = "wood"
EXPLORE = "explore"
WEAR = "wear"
DOUBLE_FISH = "double_fish"
CATCH = "catch"
EGGS = "eggs"
LEARN_QUIZ = "learn_quiz"
LEARN_CRAFT = "learn_craft"
LEARN_CREATURES = "learn_creatures"
LEARN_FARM = "learn_farm"

SHARED_LUCK = "luck"

HIT = "hit"
ARMOUR = "armour"
HEALTH = "health"
CRITICAL = "critical"
TRICKS = "tricks"
COUNTER = "counter"
SPECIALS = "specials"
HEALING = "healing"
SECOND_CHANCE = "second_chance"
ROLL_MIGHT = "roll_might"
ROLL_AGILITY = "roll_agility"
ROLL_WITS = "roll_wits"
ROLL_HEART = "roll_heart"

GAME_EFFECTS: dict[str, str] = {
    MINING_POWER: "+{} mining power",
    LOOT_BONUS: "+{} loot bonus",
    FISHING_POWER: "+{} fishing power",
    BITE_LUCK: "+{} bite luck",
    FREE_DIG: "{}% of your digs cost no energy",
    WOOD: "{}% more wood",
    EXPLORE: "+{} loot bonus when you explore",
    WEAR: "{}% of the time your gear does not wear",
    DOUBLE_FISH: "+{}% chance of two fish",
    CATCH: "+{}% chance to catch a creature",
    EGGS: "{}% more coins for eggs",
    LEARN_QUIZ: "learn {}% faster from quizzes",
    LEARN_CRAFT: "learn {}% faster from crafting",
    LEARN_CREATURES: "learn {}% faster from creatures",
    LEARN_FARM: "learn {}% faster on the farm",
}
FIGHT_EFFECTS: dict[str, str] = {
    HIT: "hits {}% harder",
    ARMOUR: "{}% less damage",
    HEALTH: "{}% more health",
    CRITICAL: "+{}% critical hits",
    TRICKS: "tricks {}% harder",
    COUNTER: "hitting back {}% harder",
    SPECIALS: "special moves {}% harder",
    HEALING: "healing {}% stronger",
    SECOND_CHANCE: "{}% of your failed rolls get a second try",
    ROLL_MIGHT: "+{} on Might rolls",
    ROLL_AGILITY: "+{} on Agility rolls",
    ROLL_WITS: "+{} on Wits rolls",
    ROLL_HEART: "+{} on Heart rolls",
}
EFFECTS: dict[str, str] = {
    **GAME_EFFECTS,
    SHARED_LUCK: "+{} luck (better finds, +{}% critical hits)",
    **FIGHT_EFFECTS,
}

# Which actions learn faster (utils.characters.TRAINS has their stats).
LEARNS: dict[str, str] = {
    "quiz": LEARN_QUIZ,
    "craft": LEARN_CRAFT,
    "quick_craft": LEARN_CRAFT,
    "repair": LEARN_CRAFT,
    "battle_win": LEARN_CREATURES,
    "catch": LEARN_CREATURES,
    "collect_eggs": LEARN_FARM,
}


@dataclass(frozen=True)
class Skill:
    key: str
    label: str
    ring: int  # 0, 1 or 2
    most: int = 3  # how often it can be learned
    gives: Mapping[str, int] = field(default_factory=dict)  # per rank
    is_move: bool = False  # its key is a special move, too

    def at(self, rank: int) -> dict[str, int]:
        return {effect: amount * rank for effect, amount in self.gives.items()}


@dataclass(frozen=True)
class Tree:
    stat: Stat
    skills: tuple[Skill, ...]

    @property
    def key(self) -> str:
        return self.stat.key

    @property
    def size(self) -> int:
        """The points it takes to learn all of it."""
        return sum(skill.most for skill in self.skills)


def _move(key: str, label: str, ring: int) -> Skill:
    return Skill(key, label, ring, most=1, is_move=True)


TREES: dict[str, Tree] = {
    stat: Tree(STATS[stat], skills)
    for stat, skills in {
        STRENGTH: (
            Skill("strong_arms", "Strong arms", 0, 3, {MINING_POWER: 1, HIT: 1}),
            Skill("thick_skin", "Thick skin", 0, 3, {FREE_DIG: 4, ARMOUR: 1}),
            _move("heavy_blow", "Heavy blow", 0),
            Skill("breaker", "Breaker", 1, 3, {WOOD: 15, ROLL_MIGHT: 1}),
            _move("stone_skin", "Stone skin", 1),
            Skill("titan", "Titan", 2, 1, {MINING_POWER: 3, HIT: 4}),
        ),
        AGILITY: (
            Skill("quick_hands", "Quick hands", 0, 3, {BITE_LUCK: 1, TRICKS: 4}),
            Skill("light_feet", "Light feet", 0, 3, {DOUBLE_FISH: 2, ROLL_AGILITY: 1}),
            _move("sidestep", "Sidestep", 0),
            Skill("angler", "Patient angler", 1, 3, {FISHING_POWER: 1, CRITICAL: 1}),
            _move("poison_blade", "Poison blade", 1),
            Skill("shadow", "Shadow", 2, 1, {DOUBLE_FISH: 6, TRICKS: 10}),
        ),
        WITS: (
            Skill("bookworm", "Bookworm", 0, 3, {LEARN_QUIZ: 5, ROLL_WITS: 1}),
            Skill("handy", "Handy", 0, 3, {WEAR: 5, COUNTER: 4}),
            _move("weak_spot", "Weak spot", 0),
            Skill("engineer", "Engineer", 1, 3, {LEARN_CRAFT: 10, ARMOUR: 1}),
            _move("confuse", "Confuse", 1),
            Skill(
                "strategist",
                "Strategist",
                2,
                1,
                {LEARN_QUIZ: 15, LEARN_CRAFT: 15, COUNTER: 10},
            ),
        ),
        MAGIC: (
            Skill("spark", "Spark", 0, 3, {LEARN_CREATURES: 5, SPECIALS: 2}),
            Skill("sixth_sense", "Sixth sense", 0, 3, {EXPLORE: 2, HEALTH: 1}),
            _move("drain", "Drain", 0),
            Skill("deep_well", "Deep well", 1, 3, {CATCH: 2, SPECIALS: 2}),
            _move("lightning", "Lightning", 1),
            Skill("archmage", "Archmage", 2, 1, {EXPLORE: 5, SPECIALS: 6}),
        ),
        HEART: (
            Skill("big_heart", "Big heart", 0, 3, {EGGS: 4, HEALTH: 2}),
            Skill("gentle_hands", "Gentle hands", 0, 3, {CATCH: 2, ROLL_HEART: 1}),
            _move("second_wind", "Second wind", 0),
            Skill("caretaker", "Caretaker", 1, 3, {LEARN_FARM: 10, HEALING: 6}),
            _move("courage", "Courage", 1),
            Skill("guardian", "Guardian", 2, 1, {EGGS: 10, HEALTH: 5}),
        ),
        LUCK: (
            Skill("lucky_find", "Lucky find", 0, 3, {SHARED_LUCK: 1}),
            Skill("good_nose", "Good nose", 0, 3, {LOOT_BONUS: 1, SECOND_CHANCE: 5}),
            _move("coin_toss", "Coin toss", 0),
            Skill("guardian_angel", "Guardian angel", 1, 3, {WEAR: 5, CRITICAL: 1}),
            _move("lucky_charm", "Lucky charm", 1),
            Skill("chosen_one", "Chosen one", 2, 1, {LOOT_BONUS: 3, SECOND_CHANCE: 15}),
        ),
    }.items()
}

SKILLS: dict[str, Skill] = {s.key: s for t in TREES.values() for s in t.skills}
TREE_OF: dict[str, Tree] = {s.key: t for t in TREES.values() for s in t.skills}


# ---------------------------------------------------------------- what it gives


def perks(ranks: Mapping[str, int]) -> dict[str, int]:
    """Everything that was learned, added up per effect."""
    total: dict[str, int] = {}
    for key, rank in ranks.items():
        skill = SKILLS.get(key)
        if skill is None:  # one that is gone from the trees
            continue
        for effect, amount in skill.at(min(rank, skill.most)).items():
            total[effect] = total.get(effect, 0) + amount
    return total


def skill_stats(ranks: Mapping[str, int]) -> EffectiveStats:
    """The part that works like gear does."""
    has = perks(ranks)
    return EffectiveStats(
        mining_power=has.get(MINING_POWER, 0),
        loot_bonus=has.get(LOOT_BONUS, 0),
        luck=has.get(SHARED_LUCK, 0),
        fishing_power=has.get(FISHING_POWER, 0),
        bite_luck=has.get(BITE_LUCK, 0),
    )


def happens(has: Mapping[str, int], effect: str) -> bool:
    """Whether a chance in percent comes true this time."""
    return random.random() * 100 < has.get(effect, 0)  # noqa: S311


def more(amount: int, has: Mapping[str, int], effect: str) -> int:
    """*amount* with a percentage on top; a part of one is a chance of one."""
    extra = amount * has.get(effect, 0) / 100
    whole = int(extra)
    return amount + whole + (random.random() < extra - whole)  # noqa: S311


def describe(effects: Mapping[str, int]) -> str:
    """What some effects do, in words."""
    texts = [EFFECTS[e].replace("{}", str(n)) for e, n in effects.items() if n]
    return " · ".join(texts)


# ------------------------------------------------------------------- the points


def is_open(skill: Skill, level: int) -> bool:
    return level >= RINGS[skill.ring]


def spent(tree: Tree, ranks: Mapping[str, int]) -> int:
    return sum(min(ranks.get(s.key, 0), s.most) for s in tree.skills)


@dataclass(frozen=True)
class Points:
    """What a member can still learn. *levels* are their stats."""

    levels: Mapping[str, int]
    game_level: int
    ranks: Mapping[str, int]

    def own(self, tree: Tree) -> int:
        """Points left that are only for *tree*."""
        level = min(tree.size, self.levels.get(tree.key, 0))
        return max(0, level - spent(tree, self.ranks))

    def here(self, tree: Tree) -> int:
        """The part of :meth:`own` that can be spent now, with the rings as they are."""
        return min(self.own(tree), self._room(tree))

    @property
    def _any(self) -> int:
        """Points left for every tree; below zero when they learned too much."""
        borrowed = sum(
            max(0, spent(t, self.ranks) - self.levels.get(t.key, 0))
            for t in TREES.values()
        )
        return self.game_level - borrowed

    @property
    def free(self) -> int:
        return max(0, self._any)

    def _room(self, tree: Tree) -> int:
        """How many points *tree* can take now."""
        level = self.levels.get(tree.key, 0)
        return sum(
            s.most - min(s.most, self.ranks.get(s.key, 0))
            for s in tree.skills
            if is_open(s, level)
        )

    @property
    def total(self) -> int:
        """The points that can be spent now; one without a place does not count."""
        own = sum(self.here(t) for t in TREES.values())
        room = sum(self._room(t) for t in TREES.values())
        return own + min(self.free, room - own)

    def why_not(self, skill: Skill) -> str:
        """Why *skill* can't be learned now; empty when it can."""
        tree = TREE_OF[skill.key]
        if self.ranks.get(skill.key, 0) >= skill.most:
            return "You know all of this already."
        if not is_open(skill, self.levels.get(tree.key, 0)):
            return f"You need {tree.stat.label} level {RINGS[skill.ring]} for this."
        if not self.own(tree) and not self.free:
            return (
                f"You have no points for this. A level in {tree.stat.label} or a "
                "game level gives one."
            )
        return ""

    @property
    def is_paid(self) -> bool:
        """Whether these levels can still pay for everything that was learned."""
        return self._any >= 0 and all(
            is_open(SKILLS[key], self.levels.get(TREE_OF[key].key, 0))
            for key, rank in self.ranks.items()
            if rank and key in SKILLS
        )


def find(text: str) -> Skill | None:
    """The skill somebody typed, by its name."""
    wanted = " ".join(text.replace("_", " ").casefold().split())
    for skill in SKILLS.values():
        if wanted == skill.label.casefold():
            return skill
    starts = [s for s in SKILLS.values() if s.label.casefold().startswith(wanted)]
    return starts[0] if wanted and len(starts) == 1 else None


__all__ = [
    "EFFECTS",
    "LEARNS",
    "RINGS",
    "SKILLS",
    "TAKE_ALONG",
    "TREES",
    "TREE_OF",
    "Points",
    "Skill",
    "Tree",
    "describe",
    "find",
    "happens",
    "is_open",
    "more",
    "perks",
    "skill_stats",
    "spent",
]
