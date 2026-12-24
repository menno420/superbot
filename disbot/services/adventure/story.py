"""Stories: data in ``disbot/data/adventure/*.json``, checked when it is read.

A story is scenes that point at later scenes. A scene is one of four things: a
choice, something to do together, a fight, or an ending. The check at the bottom refuses a story with a
dead end, a circle or a name that does not exist, so every adventure ends and a
new story cannot break one that is being played.

Everything somebody can carry or know is an *item*: a rope, but also the trust
of a merchant. Items open options, help rolls and weaken enemies; that is how an
early choice matters later.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from services.adventure.heroes import SKILLS
from services.adventure.looks import DEFAULT_LOOK, LOOKS
from services.fights.moves import KINDS

_FOLDER = Path(__file__).parents[2] / "data" / "adventure"

MAX_OPTIONS = 5  # one row of buttons
_MAX_LABEL = 60
_MAX_TEXT = 900
_MAX_PICTURE = 400
_MAX_TASK_TEXT = 200  # four of them on one page
_EASIEST, _HARDEST = 5, 18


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
        )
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
            if outcome.goto not in story.scenes:
                raise wrong(scene.key, f"no scene {outcome.goto!r}")
            if len(outcome.text) > _MAX_TEXT:
                raise wrong(scene.key, "an outcome is too long")
            for item in (*outcome.gain, *outcome.lose):
                _check_item(story, scene.key, item, wrong)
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


def _walk(story: Story, wrong: Any) -> set[str]:
    """Every scene that can be reached; a circle would never end."""
    done: set[str] = set()

    def visit(key: str, path: tuple[str, ...]) -> None:
        if key in path:
            raise wrong(key, "the story goes round in a circle")
        if key in done:
            return
        for outcome in story.scenes[key].outcomes():
            visit(outcome.goto, (*path, key))
        done.add(key)

    visit(story.start, ())
    return done


__all__ = [
    "MAX_OPTIONS",
    "Check",
    "Ending",
    "Enemy",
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
