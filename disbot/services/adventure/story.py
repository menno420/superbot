"""Stories: data in ``disbot/data/adventure/*.json``, checked when it is read.

A story is scenes that point at later scenes. A scene is one of four things: a
choice, something to do together, a fight, or an ending. The check at the bottom refuses a story with a
dead end, a circle or a name that does not exist, so every adventure ends and a
new story cannot break one that is being played.

Everything somebody can carry or know is an *item*: a rope, but also the trust
of a merchant. Items open options, help rolls and weaken enemies; that is how an
early choice matters later.

A scene can have a menu (``between``): what the Dungeon Master may put between
this scene and the next one. An :class:`Entry` is a side scene, an enemy or a
find, and "nothing" is always allowed too. A side scene and an enemy are scenes
of their own (*detours*) whose outcomes all go to :data:`ONWARD`: on to where the
party was going. So a menu can't change where the story leads.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from services.adventure.heroes import SKILLS
from services.adventure.looks import DEFAULT_LOOK, LOOKS
from services.ai_gateway import StoryMode
from services.fights.moves import KINDS

_FOLDER = Path(__file__).parents[2] / "data" / "adventure"

MAX_OPTIONS = 5  # one row of buttons
_MAX_LABEL = 60
_MAX_TEXT = 900
_MAX_PICTURE = 400
_MAX_TASK_TEXT = 200  # four of them on one page
_EASIEST, _HARDEST = 5, 18

ONWARD = "onward"  # where the outcomes of a detour go
NOTHING = "nothing"  # the Dungeon Master leaves the story as it is
SIDE, ENEMY, FIND = "side", "enemy", "find"
MAX_ENTRIES = 3  # in one menu, besides nothing
_MAX_ABOUT = 200
_MAX_FIND_HEAL = 8
_ENTRY_FIELDS = {
    SIDE: {"scene"},
    ENEMY: {"scene"},
    FIND: {"text", "gain", "heal"},
}


class StoryError(ValueError):
    """The story file is wrong; the message says where."""


@dataclass(frozen=True)
class Item:
    key: str
    label: str
    emoji: str


@dataclass(frozen=True)
class Half:
    """An enemy in the second half of a fight."""

    text: str
    wind_up: str
    weak: str
    strong: str = ""


@dataclass(frozen=True)
class Enemy:
    key: str
    name: str
    emoji: str
    health: int  # against one hero on Normal
    damage: int
    wind_up: str  # what it looks like when the big hit is coming
    weak: str = ""  # which kind of hit hurts it more (services.fights.moves)
    strong: str = ""  # and which one less
    # Both stop for some rounds when somebody hits its weak side, poisons or trips it.
    heals: float = 0.0  # health it gets back every round, as a share
    scales: float = 0.0  # the share of every hit that it stops
    half: Half | None = None  # what changes when half of its health is gone


@dataclass(frozen=True)
class Outcome:
    """What a choice or a fight leads to."""

    text: str
    goto: str
    gain: tuple[str, ...] = ()
    lose: tuple[str, ...] = ()
    hurt: int = 0  # everybody in the party
    heal: int = 0


@dataclass(frozen=True)
class Check:
    skill: str
    target: int  # on Normal; the level moves it
    helped_by: str | None = None  # an item that makes it easier


@dataclass(frozen=True)
class Option:
    key: str
    label: str
    emoji: str
    win: Outcome  # also what happens without a check
    check: Check | None = None
    fail: Outcome | None = None
    needs: str | None = None  # only shown with this item


@dataclass(frozen=True)
class Task:
    """One part of something that a party does together."""

    key: str
    label: str
    emoji: str
    check: Check
    win: str  # only text: where it goes depends on everybody
    fail: str


@dataclass(frozen=True)
class Together:
    """Everybody takes a different task at the same time."""

    tasks: tuple[Task, ...]
    hurt: int  # everybody, for each thing that goes wrong
    win: Outcome
    fail: Outcome


@dataclass(frozen=True)
class Fight:
    enemy: str
    win: Outcome
    lose: Outcome
    weakened_by: str | None = None


@dataclass(frozen=True)
class Ending:
    key: str
    title: str
    emoji: str


@dataclass(frozen=True)
class Entry:
    """One thing on the menu of a scene."""

    kind: str  # SIDE, ENEMY or FIND
    title: str  # the players read it, and the Dungeon Master picks by it
    about: str  # for the Dungeon Master: when this fits
    scene: str = ""  # a side scene or an enemy: the detour
    text: str = ""  # a find: what the players read
    gain: tuple[str, ...] = ()
    heal: int = 0
    needs: str | None = None  # only on the menu with this item


@dataclass(frozen=True)
class Scene:
    key: str
    title: str
    text: str
    options: tuple[Option, ...] = ()
    together: Together | None = None
    fight: Fight | None = None
    ending: Ending | None = None
    look: str = DEFAULT_LOOK  # services.adventure.looks
    # What its picture must show, for a text that a painter would take literally
    # ("like a cat"). Only what the players know by now.
    picture: str = ""
    between: tuple[Entry, ...] = ()  # the menu when the party leaves

    @property
    def is_detour(self) -> bool:
        return any(outcome.goto == ONWARD for outcome in self.outcomes())

    def option(self, key: str) -> Option | Task | None:
        found: list[Option | Task] = [*self.options]
        if self.together is not None:
            found += self.together.tasks
        return next((o for o in found if o.key == key), None)

    def outcomes(self) -> list[Outcome]:
        found = [o.win for o in self.options]
        found += [o.fail for o in self.options if o.fail is not None]
        if self.together is not None:
            found += [self.together.win, self.together.fail]
        if self.fight is not None:
            found += [self.fight.win, self.fight.lose]
        return found


@dataclass(frozen=True)
class Story:
    key: str
    title: str
    emoji: str
    teaser: str
    minutes: str
    start: str
    items: dict[str, Item] = field(default_factory=dict)
    enemies: dict[str, Enemy] = field(default_factory=dict)
    scenes: dict[str, Scene] = field(default_factory=dict)
    #: The server's mode when the AI wrote it; a stricter server doesn't show it.
    mode: StoryMode = StoryMode.STANDARD

    @property
    def endings(self) -> dict[str, Ending]:
        return {s.ending.key: s.ending for s in self.scenes.values() if s.ending}


# ------------------------------------------------------------------- reading


def _outcome(raw: dict[str, Any]) -> Outcome:
    return Outcome(
        text=raw["text"],
        goto=raw["goto"],
        gain=tuple(raw.get("gain", ())),
        lose=tuple(raw.get("lose", ())),
        hurt=raw.get("hurt", 0),
        heal=raw.get("heal", 0),
    )


def _option(raw: dict[str, Any]) -> Option:
    return Option(
        key=raw["key"],
        label=raw["label"],
        emoji=raw["emoji"],
        win=_outcome(raw["win"]),
        check=Check(**raw["check"]) if "check" in raw else None,
        fail=_outcome(raw["fail"]) if "fail" in raw else None,
        needs=raw.get("needs"),
    )


def _together(raw: dict[str, Any]) -> Together:
    return Together(
        tasks=tuple(
            Task(**{**task, "check": Check(**task["check"])}) for task in raw["tasks"]
        ),
        hurt=raw["hurt"],
        win=_outcome(raw["win"]),
        fail=_outcome(raw["fail"]),
    )


def _enemy(key: str, raw: dict[str, Any]) -> Enemy:
    half = Half(**raw["half"]) if "half" in raw else None
    return Enemy(key, **{**raw, "half": half})


def _entry(raw: dict[str, Any]) -> Entry:
    return Entry(**{**raw, "gain": tuple(raw.get("gain", ()))})


def _scene(key: str, raw: dict[str, Any], look: str) -> Scene:
    fight = raw.get("fight")
    return Scene(
        key=key,
        title=raw["title"],
        text=raw["text"],
        options=tuple(_option(o) for o in raw.get("options", ())),
        together=_together(raw["together"]) if "together" in raw else None,
        fight=(
            Fight(
                enemy=fight["enemy"],
                win=_outcome(fight["win"]),
                lose=_outcome(fight["lose"]),
                weakened_by=fight.get("weakened_by"),
            )
            if fight
            else None
        ),
        ending=Ending(**raw["ending"]) if "ending" in raw else None,
        look=raw.get("look", look),
        picture=raw.get("picture", ""),
        between=tuple(_entry(e) for e in raw.get("between", ())),
    )


def parse(key: str, raw: dict[str, Any]) -> Story:
    """Read one story and check it (raises :class:`StoryError`)."""
    try:
        look = raw.get("look", DEFAULT_LOOK)
        story = Story(
            key=key,
            title=raw["title"],
            emoji=raw["emoji"],
            teaser=raw["teaser"],
            minutes=raw["minutes"],
            start=raw["start"],
            items={k: Item(k, **v) for k, v in raw.get("items", {}).items()},
            enemies={k: _enemy(k, v) for k, v in raw.get("enemies", {}).items()},
            scenes={k: _scene(k, v, look) for k, v in raw["scenes"].items()},
            mode=StoryMode(raw.get("mode", StoryMode.STANDARD)),
        )
    except ValueError as exc:
        raise StoryError(f"{key}: {exc}") from exc
    except (KeyError, TypeError) as exc:
        raise StoryError(f"{key}: missing or unknown field {exc}") from exc
    check(story)
    return story


@lru_cache(maxsize=1)
def stories() -> dict[str, Story]:
    """Every story, by key."""
    return {
        path.stem: parse(path.stem, json.loads(path.read_text(encoding="utf-8")))
        for path in sorted(_FOLDER.glob("*.json"))
    }


# ------------------------------------------------------------------ checking


def check(story: Story) -> None:
    """Refuse a story in which somebody could get stuck."""

    def wrong(where: str, what: str) -> StoryError:
        return StoryError(f"{story.key}/{where}: {what}")

    if story.start not in story.scenes:
        raise wrong("start", f"no scene {story.start!r}")
    for enemy in story.enemies.values():
        sides = [enemy.weak, enemy.strong]
        sides += [enemy.half.weak, enemy.half.strong] if enemy.half else []
        if set(sides) - {"", *KINDS}:
            raise wrong(enemy.key, "weak or strong against something unknown")
        if (enemy.heals or enemy.scales) and not enemy.weak:
            raise wrong(enemy.key, "heals or has scales, and no weak side stops it")
    for scene in story.scenes.values():
        kinds = [scene.options, scene.together, scene.fight, scene.ending]
        if sum(map(bool, kinds)) != 1:
            raise wrong(scene.key, "needs options, tasks, a fight or an ending: one")
        if len(scene.text) > _MAX_TEXT:
            raise wrong(scene.key, "the text is too long")
        if scene.look not in LOOKS:
            raise wrong(scene.key, f"no look {scene.look!r}")
        if len(scene.picture) > _MAX_PICTURE:
            raise wrong(scene.key, "the picture line is too long")
        if len(scene.options) > MAX_OPTIONS:
            raise wrong(scene.key, f"more than {MAX_OPTIONS} options")
        if len({o.key for o in scene.options}) != len(scene.options):
            raise wrong(scene.key, "two options with the same key")
        if scene.options and all(o.needs for o in scene.options):
            raise wrong(scene.key, "every option needs an item")
        for option in scene.options:
            _check_option(story, scene, option, wrong)
        if scene.together is not None:
            _check_together(story, scene, scene.together, wrong)
        if scene.fight is not None:
            if scene.fight.enemy not in story.enemies:
                raise wrong(scene.key, f"no enemy {scene.fight.enemy!r}")
            _check_item(story, scene.key, scene.fight.weakened_by, wrong)
        for outcome in scene.outcomes():
            if outcome.goto != ONWARD and outcome.goto not in story.scenes:
                raise wrong(scene.key, f"no scene {outcome.goto!r}")
            if len(outcome.text) > _MAX_TEXT:
                raise wrong(scene.key, "an outcome is too long")
            for item in (*outcome.gain, *outcome.lose):
                _check_item(story, scene.key, item, wrong)
    _check_menus(story, wrong)
    seen = _walk(story, wrong)
    unused = set(story.scenes) - seen
    if unused:
        raise wrong(", ".join(sorted(unused)), "nothing leads here")
    if len(story.endings) != sum(1 for s in story.scenes.values() if s.ending):
        raise wrong("endings", "two endings with the same key")


def _check_item(story: Story, where: str, item: str | None, wrong: Any) -> None:
    if item is not None and item not in story.items:
        raise wrong(where, f"no item {item!r}")


def _check_option(story: Story, scene: Scene, option: Option, wrong: Any) -> None:
    where = f"{scene.key}/{option.key}"
    _check_button(where, option, wrong)
    if (option.check is None) != (option.fail is None):
        raise wrong(where, "a check and a fail belong together")
    _check_item(story, where, option.needs, wrong)
    if option.check is not None:
        _check_check(story, where, option.check, wrong)


def _check_button(where: str, option: Option | Task, wrong: Any) -> None:
    if not option.key.isalnum() or len(option.label) > _MAX_LABEL:
        raise wrong(where, "a key is letters and digits, a label at most 60 long")


def _check_check(story: Story, where: str, check_: Check, wrong: Any) -> None:
    if check_.skill not in SKILLS:
        raise wrong(where, f"no skill {check_.skill!r}")
    if not _EASIEST <= check_.target <= _HARDEST:
        raise wrong(where, f"a target is {_EASIEST} to {_HARDEST}")
    _check_item(story, where, check_.helped_by, wrong)


def _check_together(story: Story, scene: Scene, both: Together, wrong: Any) -> None:
    """One task per skill, so everybody has something and nobody has two."""
    if sorted(task.check.skill for task in both.tasks) != sorted(SKILLS):
        raise wrong(scene.key, "needs one task for every skill")
    if len({task.key for task in both.tasks}) != len(both.tasks):
        raise wrong(scene.key, "two tasks with the same key")
    for task in both.tasks:
        where = f"{scene.key}/{task.key}"
        _check_button(where, task, wrong)
        _check_check(story, where, task.check, wrong)
        if max(len(task.win), len(task.fail)) > _MAX_TASK_TEXT:
            raise wrong(where, "the text of a task is too long")


def _check_menus(story: Story, wrong: Any) -> None:
    """Every menu can only add something, and every detour is on one menu."""
    if ONWARD in story.scenes:
        raise wrong(ONWARD, "this name is taken")
    detours: list[str] = []
    for scene in story.scenes.values():
        if not scene.between:
            continue
        if scene.ending or scene.is_detour:
            raise wrong(scene.key, "an ending and a detour have no menu")
        if any(_ends(story, outcome.goto) for outcome in scene.outcomes()):
            raise wrong(scene.key, "a menu can't come right before an ending")
        if len(scene.between) > MAX_ENTRIES:
            raise wrong(scene.key, f"more than {MAX_ENTRIES} on the menu")
        titles = [entry.title.strip().casefold() for entry in scene.between]
        if len(set(titles)) != len(titles) or NOTHING in titles or "" in titles:
            raise wrong(scene.key, "every entry needs a title of its own")
        for entry in scene.between:
            _check_entry(story, scene, entry, wrong)
            if entry.scene:
                detours.append(entry.scene)
    if len(set(detours)) != len(detours):
        raise wrong("between", "a detour is on one menu only, once")
    for scene in story.scenes.values():
        if any(outcome.goto in detours for outcome in scene.outcomes()):
            raise wrong(scene.key, "only a menu leads to a detour")
        if scene.key in detours:
            if any(outcome.goto != ONWARD for outcome in scene.outcomes()):
                raise wrong(scene.key, f"every outcome of a detour goes {ONWARD!r}")
        elif scene.is_detour:
            raise wrong(scene.key, f"goes {ONWARD!r} and is on no menu")
    if story.start in detours:
        raise wrong("start", "the story can't start with a detour")


def _ends(story: Story, key: str) -> bool:
    found = story.scenes.get(key)
    return found is not None and found.ending is not None


def _check_entry(story: Story, scene: Scene, entry: Entry, wrong: Any) -> None:
    where = f"{scene.key}/{entry.title}"
    allowed = _ENTRY_FIELDS.get(entry.kind)
    if allowed is None:
        raise wrong(where, "an entry is a side scene, an enemy or a find")
    given = {f for f in ("scene", "text", "gain", "heal") if getattr(entry, f)}
    if given - allowed:
        raise wrong(
            where, f"a {entry.kind} has no {', '.join(sorted(given - allowed))}"
        )
    if len(entry.title) > _MAX_LABEL or not 0 < len(entry.about) <= _MAX_ABOUT:
        raise wrong(where, "the title or the about line is too long or missing")
    _check_item(story, where, entry.needs, wrong)
    if entry.kind == FIND:
        if not 0 < len(entry.text) <= _MAX_TEXT:
            raise wrong(where, "a find needs a text")
        if not (entry.gain or entry.heal):
            raise wrong(where, "a find gives something")
        if not 0 <= entry.heal <= _MAX_FIND_HEAL:
            raise wrong(where, f"a find heals at most {_MAX_FIND_HEAL}")
        for item in entry.gain:
            _check_item(story, where, item, wrong)
        return
    detour = story.scenes.get(entry.scene)
    if detour is None:
        raise wrong(where, f"no scene {entry.scene!r}")
    if entry.kind == ENEMY and detour.fight is None:
        raise wrong(where, "an enemy is a scene with a fight")
    if entry.kind == SIDE and not (detour.options or detour.together):
        raise wrong(where, "a side scene has options or tasks")


def _walk(story: Story, wrong: Any) -> set[str]:
    """Every scene that can be reached; a circle would never end."""
    done: set[str] = set()

    def visit(key: str, path: tuple[str, ...]) -> None:
        if key in path:
            raise wrong(key, "the story goes round in a circle")
        if key in done:
            return
        scene = story.scenes[key]
        for outcome in scene.outcomes():
            if outcome.goto != ONWARD:
                visit(outcome.goto, (*path, key))
        for entry in scene.between:
            if entry.scene:
                visit(entry.scene, (*path, key))
        done.add(key)

    visit(story.start, ())
    return done


__all__ = [
    "ENEMY",
    "FIND",
    "MAX_ENTRIES",
    "MAX_OPTIONS",
    "NOTHING",
    "ONWARD",
    "SIDE",
    "Check",
    "Ending",
    "Enemy",
    "Entry",
    "Fight",
    "Half",
    "Item",
    "Option",
    "Outcome",
    "Scene",
    "Story",
    "StoryError",
    "Task",
    "Together",
    "check",
    "parse",
    "stories",
]
