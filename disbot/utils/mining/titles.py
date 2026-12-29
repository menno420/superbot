"""Titles — pure, table-driven earned-title model (brainstorm §7.6 identity).

The cheapest identity feature: earned, equippable text titles. Each title is
**derived** from existing progression — deeds (adventures, duels, catches,
quizzes), a skill tree that was learned completely, depth milestones and
game-level milestones — so nothing new has to be *granted* on a mutation path: a
player's earned set is a pure function of state they already have
(``TitleContext``). Only the player's *equipped choice* is persisted
(``mining_player_state.equipped_title``).

One rule per title says how far somebody is and how far they have to be; being
earned and "nearest title" both come from that, so they can't disagree.

Pure + stdlib-only (no Discord / DB / state), like :mod:`utils.skill_trees` and
:mod:`utils.equipment`, so the catalogue and earn checks are trivially unit-tested
and shared across layers. Thresholds are the recommended v1 defaults — tunable;
pin changes in ``docs/planning/titles-numbers-2026-06-15.md`` + a test.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from utils.characters import AGILITY, HEART, LUCK, MAGIC, STRENGTH, WITS
from utils.skill_trees import TREES, spent

# Depth band indices (utils.mining.world): Surface 0 → Cavern 1 → Deep 2 →
# Magma core 3.  Milestone titles fire on reaching each biome (max_depth ≥ band).
# These are biome-*named* (not absolute "depth 50") on purpose: the brainstorm's
# P6 grid arc expands depth well beyond today's 4 bands, at which point new
# deeper-milestone titles are simply appended to _RULES — the ``max_depth >= N``
# check already extends, nothing here assumes 3 is the floor of the world.
_CAVERN, _DEEP, _MAGMA = 1, 2, 3

# Game-level milestones (the shared game-XP level — game_xp_service).
_VETERAN_LEVEL, _LEGEND_LEVEL = 10, 25


@dataclass(frozen=True)
class Title:
    """One earnable title: its id, display text, and how it's earned."""

    id: str
    label: str  # display name, e.g. "the Deep One"
    emoji: str
    requirement: str  # human description, shown locked in the panel
    where: str = ""  # where to work on it

    @property
    def name(self) -> str:
        """The label alone; the member card reads a title by this."""
        return self.label


@dataclass(frozen=True)
class Deeds:
    """What stored rows show a member did (:mod:`services.hero_record_service`)."""

    adventures: int = 0  # finished
    together: int = 0  # of those, with somebody else
    hard: int = 0  # of those, on Hard or Legend
    endings: int = 0  # different ones
    duel_wins: int = 0  # equal duels against members
    battle_wins: int = 0  # creature battles
    quiz_wins: int = 0  # group quizzes
    fish_kinds: int = 0
    creature_kinds: int = 0
    best_run: int = 0  # opponents beaten in one endless run


@dataclass(frozen=True)
class TitleContext:
    """The progression a title earn-check reads — all already-owned state."""

    skills: dict[str, int]  # skill -> rank
    max_depth: int  # deepest band ever reached
    level: int  # shared game-XP level
    deeds: Deeds = field(default_factory=Deeds)


@dataclass(frozen=True)
class Progress:
    """How far somebody is towards a title."""

    title: Title
    have: int
    need: int

    @property
    def is_earned(self) -> bool:
        return self.have >= self.need


_Measure = Callable[[TitleContext], tuple[int, int]]  # (have, need)


def _mastered(tree: str) -> _Measure:
    """Earned when everything in the tree is learned."""
    return lambda c: (spent(TREES[tree], c.skills), TREES[tree].size)


def _reached(depth: int) -> _Measure:
    return lambda c: (c.max_depth, depth)


def _levelled(level: int) -> _Measure:
    return lambda c: (c.level, level)


def _done(deed: str, need: int) -> _Measure:
    return lambda c: (getattr(c.deeds, deed), need)


_ADVENTURE = "`!adventure`"
_SKILLS = "🌳 Skills"
_MINE = "`!mine`"
_PLAY = "any game"

# The catalogue: (Title, measure).  Order is the display order in the panel, and
# which title is suggested when two are equally far: deeds first, the easiest
# first. Then mastery → depth → level. A title is a one-line append here.
_RULES: tuple[tuple[Title, _Measure], ...] = (
    (
        Title("adventurer", "the Adventurer", "🗺️", "Finish an adventure", _ADVENTURE),
        _done("adventures", 1),
    ),
    (
        Title(
            "storyseeker",
            "the Storyseeker",
            "📖",
            "Find 4 different endings",
            _ADVENTURE,
        ),
        _done("endings", 4),
    ),
    (
        Title(
            "companion",
            "the Companion",
            "🤝",
            "Finish 3 adventures with others",
            _ADVENTURE,
        ),
        _done("together", 3),
    ),
    (
        Title("pathfinder", "the Pathfinder", "🥾", "Finish 10 adventures", _ADVENTURE),
        _done("adventures", 10),
    ),
    (
        Title(
            "undaunted",
            "the Undaunted",
            "💀",
            "Finish an adventure on Hard or Legend",
            _ADVENTURE,
        ),
        _done("hard", 1),
    ),
    (
        Title(
            "duelist",
            "the Duelist",
            "🤺",
            "Win 10 equal duels against members",
            "`!deathmatch`",
        ),
        _done("duel_wins", 10),
    ),
    (
        Title(
            "unbroken",
            "the Unbroken",
            "🏃",
            "Beat 10 opponents in one endless run",
            "`!deathmatch`",
        ),
        _done("best_run", 10),
    ),
    (
        Title("tamer", "the Tamer", "🐾", "Catch 10 kinds of creature", "`!catch`"),
        _done("creature_kinds", 10),
    ),
    (
        Title("angler", "the Angler", "🎣", "Catch 15 kinds of fish", "`!fish`"),
        _done("fish_kinds", 15),
    ),
    (
        Title("sage", "the Sage", "🦉", "Win 5 group quizzes", "`!quiz`"),
        _done("quiz_wins", 5),
    ),
    (
        Title(
            "the_deep", "the Deep One", "⛏️", "Learn the whole Strength tree", _SKILLS
        ),
        _mastered(STRENGTH),
    ),
    (
        Title("shadow", "the Shadow", "🤸", "Learn the whole Agility tree", _SKILLS),
        _mastered(AGILITY),
    ),
    (
        Title("ironclad", "the Ironclad", "⚔️", "Learn the whole Heart tree", _SKILLS),
        _mastered(HEART),
    ),
    (
        Title("archmage", "the Archmage", "✨", "Learn the whole Magic tree", _SKILLS),
        _mastered(MAGIC),
    ),
    (
        Title("the_lucky", "the Lucky", "🍀", "Learn the whole Luck tree", _SKILLS),
        _mastered(LUCK),
    ),
    (
        Title(
            "master_smith",
            "Master Smith",
            "🛠️",
            "Learn the whole Wits tree",
            _SKILLS,
        ),
        _mastered(WITS),
    ),
    (
        Title("spelunker", "the Spelunker", "🪨", "Reach the Cavern", _MINE),
        _reached(_CAVERN),
    ),
    (
        Title("deepdelver", "the Deepdelver", "💎", "Reach the Deep", _MINE),
        _reached(_DEEP),
    ),
    (
        Title("coreborn", "the Coreborn", "🌋", "Reach the Magma core", _MINE),
        _reached(_MAGMA),
    ),
    (
        Title("veteran", "the Veteran", "🎖️", "Reach game level 10", _PLAY),
        _levelled(_VETERAN_LEVEL),
    ),
    (
        Title("legend", "the Legend", "👑", "Reach game level 25", _PLAY),
        _levelled(_LEGEND_LEVEL),
    ),
)

ALL_TITLES: tuple[Title, ...] = tuple(t for t, _ in _RULES)
_BY_ID: dict[str, Title] = {t.id: t for t in ALL_TITLES}
_MEASURE_BY_ID: dict[str, _Measure] = {t.id: m for t, m in _RULES}


def get_title(title_id: str | None) -> Title | None:
    """The :class:`Title` with this id, or None if it's not a real title."""
    if not title_id:
        return None
    return _BY_ID.get(title_id)


def progress(title: Title, ctx: TitleContext) -> Progress:
    """How far *ctx* is towards *title*; ``have`` never passes ``need``."""
    have, need = _MEASURE_BY_ID[title.id](ctx)
    return Progress(title, max(0, min(have, need)), need)


def is_earned(title_id: str, ctx: TitleContext) -> bool:
    """True if *title_id* is a real title and *ctx* satisfies its requirement."""
    title = get_title(title_id)
    return title is not None and progress(title, ctx).is_earned


def earned_titles(ctx: TitleContext) -> tuple[Title, ...]:
    """Every title *ctx* currently qualifies for, in catalogue order."""
    return tuple(t for t in ALL_TITLES if progress(t, ctx).is_earned)


def nearest(ctx: TitleContext) -> Progress | None:
    """The title *ctx* is closest to: the largest part done, then the fewest still
    to do, then catalogue order. ``None`` when they have every title.
    """
    locked = [p for p in (progress(t, ctx) for t in ALL_TITLES) if not p.is_earned]
    if not locked:
        return None
    return min(locked, key=lambda p: (-p.have / p.need, p.need - p.have))


def display(title: Title) -> str:
    """The one-line display form — ``"🪨 the Spelunker"``."""
    return f"{title.emoji} {title.label}"


__all__ = [
    "Deeds",
    "Progress",
    "Title",
    "TitleContext",
    "ALL_TITLES",
    "get_title",
    "progress",
    "is_earned",
    "earned_titles",
    "nearest",
    "display",
]
