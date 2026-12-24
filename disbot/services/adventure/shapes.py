"""The shapes of the stories an AI can write, and how its words become a story.

A shape is the skeleton: which scenes there are, where each choice leads, what it
gives and where that helps. The AI only fills in a form about it: texts, names, and
words like "hard" from a short list. :func:`build` puts the two together in the
format of ``disbot/data/adventure/*.json``. So whatever the AI writes, there is no
dead end, no circle and no number that the written stories don't have.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from services.adventure.heroes import SKILLS
from services.adventure.story import StoryError
from services.fights.moves import KINDS

# Only emojis that Discord accepts on a button: one it does not know breaks the message.
EMOJIS = tuple(
    [
        "🗝️",
        "🗺️",
        "🔔",
        "🕯️",
        "📜",
        "📖",
        "💎",
        "🔮",
        "🪞",
        "🧭",
        "🪢",
        "🪓",
        "🔨",
        "🏹",
        "🛡️",
        "🗡️",
        "🧪",
        "🍞",
        "🍎",
        "🍄",
        "🌿",
        "🌹",
        "🌲",
        "🌊",
        "🔥",
        "❄️",
        "⚡",
        "🌙",
        "⭐",
        "☀️",
        "🌀",
        "💨",
        "🪨",
        "⛰️",
        "🏰",
        "🏚️",
        "🚪",
        "🌉",
        "⛵",
        "🎣",
        "🎵",
        "🎭",
        "🎁",
        "👑",
        "💬",
        "🤝",
        "👀",
        "🐾",
        "🦊",
        "🐺",
        "🐻",
        "🦉",
        "🐦",
        "🐍",
        "🕷️",
        "🐉",
        "👻",
        "🧌",
        "🧙",
        "🤖",
        "🐙",
        "🦈",
        "🪵",
        "⚓",
        "⚙️",
        "🧵",
        "🪶",
        "🦴",
        "🥁",
        "😴",
        "💤",
        "❤️",
        "🩹",
        "✨",
    ]
)

_HARD = {"easy": 11, "normal": 12, "hard": 14}
_HARDEST = 15
# health and damage, against one hero on Normal; the simulator tunes the health
_FIRST = {"tough": (32, 4), "quick": (25, 6), "wild": (28, 5)}
_LAST = {"tough": (50, 5), "quick": (40, 7), "wild": (46, 6)}
_GIFTS = {"none": {}, "heals": {"heals": 0.08}, "scales": {"scales": 0.35}}

_LABEL, _NAME, _TITLE = 45, 30, 50
_TEASER, _SCENE, _RESULT, _TASK = 200, 420, 300, 160
_MARKUP = re.compile(r"[<>@#`*_~|\[\]\\\x00-\x1f]")
_LINK = re.compile(r"://|www\.|discord\.gg", re.IGNORECASE)
# What only the program calls something; it means the text explains the form.
_LEAK = re.compile(
    r"\b(the|your) (give|take|dare) (answer|ending|choice)|\bitem ?\d|\bend\d\b",
    re.IGNORECASE,
)
_ITEM_KEY = re.compile(r"\bitem ?(\d)\b", re.IGNORECASE)
_SENTENCE_END = re.compile(r"[.!?…][\"'”’)]*(?=\s|$)")


@dataclass(frozen=True)
class Way:
    """One choice in a scene: what it is for, and what the code does with it."""

    key: str
    about: str  # for the AI
    to: str
    fail_to: str = ""  # with a check; empty: it always works
    gives: str = ""
    needs: str = ""
    helped_by: str = ""
    hardest: bool = False
    hurt: int = 0  # when it fails
    heal: int = 0


@dataclass(frozen=True)
class Place:
    """One scene: exactly one of ways, tasks, enemy and ending."""

    key: str
    about: str
    ways: tuple[Way, ...] = ()
    tasks_to: str = ""
    enemy: str = ""
    win_to: str = ""
    lose_to: str = ""
    weakened_by: str = ""
    ending: bool = False


@dataclass(frozen=True)
class Shape:
    key: str
    items: dict[str, str]  # what each one is for
    places: tuple[Place, ...] = field(default_factory=tuple)

    @property
    def start(self) -> str:
        return self.places[0].key


# Where an item helps: the AI wrote "you use the map" for players who had no map.
_BARE = (
    "A way that needs no item at all, with only hands, eyes, words or wits. It names "
    "none of the items."
)


def _rest(helped_by: str) -> Place:
    return Place(
        "rest",
        "A quiet moment before the last enemy. The players learn who or what it is.",
        (
            Way("sleep", "Rest here. It always works.", "boss", heal=14),
            Way(
                "search",
                "Look around here for its weakness; that is item5. No other item is named.",
                "boss",
                "boss",
                gives="item5",
                helped_by=helped_by,
                hurt=3,
            ),
            Way(
                "talk",
                "Somebody or something here can tell its weakness; that is item5.",
                "boss",
                "boss",
                gives="item5",
            ),
        ),
    )


_END = (
    Place(
        "boss",
        "The last enemy, face to face. Winning is not killing: it gives up, goes "
        "away, changes or falls asleep.",
        enemy="last",
        win_to="after",
        lose_to="lost",
        weakened_by="item5",
    ),
    Place(
        "after",
        "The enemy is beaten and the problem of the story is open: now the players "
        "decide how it ends. Three different answers, none of them silly.",
        (
            Way("take", "An answer that is good for the players.", "end1"),
            Way("give", "An answer that is good for somebody else.", "end2"),
            Way(
                "dare",
                "A daring third answer that is best for everybody. In fails it does "
                "not work, and the players do the second, kind answer after all.",
                "end3",
                "end2",
                helped_by="item5",
                hardest=True,
            ),
        ),
    ),
    Place("end1", "The ending after the first answer (take).", ending=True),
    Place("end2", "The ending after the kind answer (give).", ending=True),
    Place("end3", "The best ending, after the daring answer (dare).", ending=True),
    Place(
        "lost",
        "The ending when the last enemy was too strong: the players get away safe, "
        "and something small was still won.",
        ending=True,
    ),
)

_JOURNEY = Shape(
    "journey",
    {
        "item1": "from opening.first; handy for road.second, which can be done without it",
        "item2": "from opening.second; opens gate.key",
        "item3": "from opening.third; handy for gate.clever, which can be done without it",
        "item4": "from road.first; handy for rest.search, which can be done without it",
        "item5": "the weakness of the last enemy: something to know or to use",
    },
    (
        Place(
            "opening",
            "Where it begins: what is wrong, and three ways to begin.",
            (
                Way("first", "Gives item1.", "road", "road", gives="item1", hurt=4),
                Way("second", "Gives item2.", "road", "road", gives="item2"),
                Way("third", "Gives item3.", "road", "road", gives="item3", hurt=3),
            ),
        ),
        Place(
            "road",
            "Something is in the way, further on.",
            (
                Way(
                    "first",
                    "The slow way; gives item4.",
                    "gate",
                    "gate",
                    gives="item4",
                    hurt=5,
                ),
                Way(
                    "second",
                    _BARE,
                    "gate",
                    "gate",
                    helped_by="item1",
                    hurt=5,
                ),
                Way("third", "Another way past it.", "gate", "gate", hurt=4),
            ),
        ),
        Place(
            "gate",
            "A guarded place. When a way fails, the first enemy comes.",
            (
                Way("key", "Uses item2. It always works.", "rest", needs="item2"),
                Way("clever", _BARE, "rest", "guard", helped_by="item3"),
                Way("strong", "The direct way.", "rest", "guard"),
                Way("quiet", "The quiet way.", "rest", "guard"),
            ),
        ),
        Place(
            "guard",
            "The first enemy has noticed the players.",
            enemy="first",
            win_to="rest",
            lose_to="rest",
        ),
        _rest("item4"),
        *_END,
    ),
)

_COMPANY = Shape(
    "company",
    {
        "item1": "from opening.first; opens gate.key",
        "item2": "from opening.second; handy for gate.clever, which can be done without it",
        "item3": "from opening.third; handy for gate.quiet, which can be done without it",
        "item4": "from opening.fourth; handy for rest.search, which can be done without it",
        "item5": "the weakness of the last enemy: something to know or to use",
    },
    (
        Place(
            "opening",
            "A village, a camp or a ship: what is wrong, and four people to help first.",
            (
                Way("first", "Gives item1.", "together", "together", gives="item1"),
                Way("second", "Gives item2.", "together", "together", gives="item2"),
                Way("third", "Gives item3.", "together", "together", gives="item3"),
                Way("fourth", "Gives item4.", "together", "together", gives="item4"),
            ),
        ),
        Place(
            "together",
            "Something goes wrong all at once. Everybody has to do a different task at "
            "the same time.",
            tasks_to="gate",
        ),
        Place(
            "gate",
            "A guarded place. When a way fails, the first enemy comes.",
            (
                Way("key", "Uses item1. It always works.", "rest", needs="item1"),
                Way("clever", _BARE, "rest", "guard", helped_by="item2"),
                Way("quiet", _BARE, "rest", "guard", helped_by="item3"),
            ),
        ),
        Place(
            "guard",
            "The first enemy has noticed the players.",
            enemy="first",
            win_to="rest",
            lose_to="rest",
        ),
        _rest("item4"),
        *_END,
    ),
)

SHAPES = (_JOURNEY, _COMPANY)


# --------------------------------------------------------------- the form


def _object(fields: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": fields,
        "required": list(fields),
        "additionalProperties": False,
    }


_TEXT = {"type": "string"}


def _ref(name: str) -> dict[str, str]:
    return {"$ref": f"#/$defs/{name}"}


def _named(form: Any, items: dict[str, str]) -> Any:
    """The form with the name of a thing where the AI left its key ("item5")."""
    if isinstance(form, dict):
        return {key: _named(value, items) for key, value in form.items()}
    if isinstance(form, str):
        return _ITEM_KEY.sub(lambda m: items.get(f"item{m[1]}", m[0]), form)
    return form


def _place_form(place: Place) -> dict[str, Any]:
    form: dict[str, Any] = {"title": _TEXT, "text": _TEXT}
    if place.ways:
        form["ways"] = _object(
            {way.key: _ref("try" if way.fail_to else "sure") for way in place.ways},
        )
    elif place.tasks_to:
        form["tasks"] = _object({skill: _ref("task") for skill in SKILLS})
        form |= {"went_well": _TEXT, "went_wrong": _TEXT}
    elif place.enemy:
        form |= {"won": _TEXT, "lost": _TEXT}
    else:
        form["emoji"] = _ref("emoji")
    return _object(form)


def schema(shape: Shape) -> dict[str, Any]:
    """The form for a shape, as strict JSON."""
    enemy = {
        "name": _TEXT,
        "emoji": _ref("emoji"),
        "before_big_hit": _TEXT,
        "weak_against": {"type": "string", "enum": list(KINDS)},
        "is": {"type": "string", "enum": list(_LAST)},
        "gift": {"type": "string", "enum": list(_GIFTS)},
    }
    sure = {"label": _TEXT, "emoji": _ref("emoji"), "works": _TEXT}
    try_ = {
        **sure,
        "fails": _TEXT,
        "skill": {"type": "string", "enum": list(SKILLS)},
        "difficulty": {"type": "string", "enum": list(_HARD)},
    }
    task = {"label": _TEXT, "emoji": _ref("emoji"), "works": _TEXT, "fails": _TEXT}
    form = _object(
        {
            "title": _TEXT,
            "emoji": _ref("emoji"),
            "teaser": _TEXT,
            "items": _object({key: _ref("item") for key in shape.items}),
            "enemies": _object({"first": _ref("enemy"), "last": _ref("enemy")}),
            "scenes": _object({p.key: _place_form(p) for p in shape.places}),
        },
    )
    form["$defs"] = {
        "emoji": {"type": "string", "enum": list(EMOJIS)},
        "item": _object({"label": _TEXT, "emoji": _ref("emoji")}),
        "enemy": _object(enemy),
        "sure": _object(sure),
        "try": _object(try_),
        "task": _object(task),
    }
    return {"name": "adventure_story", "strict": True, "schema": form}


def _about(way: Way) -> str:
    if way.hardest:
        return way.about
    if way.fail_to == "guard":
        return f"{way.about} When it fails, the first enemy notices the players."
    if way.fail_to:
        return f"{way.about} When it fails, the players lose time and go on without it."
    return way.about


def plan(shape: Shape) -> dict[str, Any]:
    """What each part of the form is for, in words."""
    return {
        "items": shape.items,
        "scenes": {
            p.key: (
                {
                    "is": p.about,
                    "ways": {w.key: _about(w) for w in p.ways},
                }
                if p.ways
                else p.about
            )
            for p in shape.places
        },
    }


# ------------------------------------------------------------- form to story


def _clean(value: Any, most: int) -> str:
    """Plain text of at most so many characters (raises :class:`StoryError`)."""
    if not isinstance(value, str) or _LINK.search(value):
        raise StoryError("a text is missing or has a link")
    text = " ".join(_MARKUP.sub(" ", value).split())
    if _LEAK.search(text):
        raise StoryError(f"a text talks about the form: {text[:60]!r}")
    if len(text) > most:
        ends = [m.end() for m in _SENTENCE_END.finditer(text[:most])]
        if most <= _LABEL or not ends:
            raise StoryError(f"a text is longer than {most}: {text[:30]!r}")
        text = text[: ends[-1]]
    if not text:
        raise StoryError(f"a text is empty: {value[:30]!r}")
    return text


def _name(value: Any) -> str:
    """A name goes into sentences as "the ..."."""
    return re.sub(r"^(the|an|a)\s+", "", _clean(value, _NAME), flags=re.IGNORECASE)


def _pick(value: Any, allowed: Any) -> Any:
    if not isinstance(value, str) or value not in allowed:
        raise StoryError(f"{str(value)[:30]!r} is not on the list")
    return value


def _way(way: Way, form: dict[str, Any]) -> dict[str, Any]:
    win: dict[str, Any] = {"text": _clean(form["works"], _RESULT), "goto": way.to}
    if way.gives:
        win["gain"] = [way.gives]
    if way.heal:
        win["heal"] = way.heal
    raw: dict[str, Any] = {
        "key": way.key,
        "label": _clean(form["label"], _LABEL),
        "emoji": _pick(form["emoji"], EMOJIS),
        "win": win,
    }
    if way.needs:
        raw["needs"] = way.needs
        win["lose"] = [way.needs]
    if way.fail_to:
        target = _HARD[_pick(form["difficulty"], _HARD)]
        raw["check"] = {
            "skill": _pick(form["skill"], SKILLS),
            "target": _HARDEST if way.hardest else target,
        }
        if way.helped_by:
            raw["check"]["helped_by"] = way.helped_by
        raw["fail"] = {"text": _clean(form["fails"], _RESULT), "goto": way.fail_to}
        if way.hurt:
            raw["fail"]["hurt"] = way.hurt
    return raw


def _tasks(place: Place, form: dict[str, Any]) -> dict[str, Any]:
    return {
        "tasks": [
            {
                "key": skill,
                "label": _clean(form["tasks"][skill]["label"], _LABEL),
                "emoji": _pick(form["tasks"][skill]["emoji"], EMOJIS),
                "check": {"skill": skill, "target": 11},
                "win": _clean(form["tasks"][skill]["works"], _TASK),
                "fail": _clean(form["tasks"][skill]["fails"], _TASK),
            }
            for skill in SKILLS
        ],
        "hurt": 4,
        "win": {"text": _clean(form["went_well"], _RESULT), "goto": place.tasks_to},
        "fail": {"text": _clean(form["went_wrong"], _RESULT), "goto": place.tasks_to},
    }


def _scene(place: Place, form: dict[str, Any]) -> dict[str, Any]:
    raw: dict[str, Any] = {
        "title": _clean(form["title"], _TITLE),
        "text": _clean(form["text"], _SCENE),
    }
    if place.ways:
        raw["options"] = [_way(way, form["ways"][way.key]) for way in place.ways]
        labels = {option["label"].lower() for option in raw["options"]}
        if len(labels) != len(place.ways):
            raise StoryError(f"{place.key}: two choices with the same name")
    elif place.tasks_to:
        raw["together"] = _tasks(place, form)
    elif place.enemy:
        raw["fight"] = {
            "enemy": place.enemy,
            "win": {"text": _clean(form["won"], _RESULT), "goto": place.win_to},
            "lose": {"text": _clean(form["lost"], _RESULT), "goto": place.lose_to},
        }
        if place.weakened_by:
            raw["fight"]["weakened_by"] = place.weakened_by
        raw["look"] = "dark"
    else:
        raw["ending"] = {
            "key": place.key,
            "title": raw["title"],
            "emoji": _pick(form["emoji"], EMOJIS),
        }
    return raw


def _enemy(form: dict[str, Any], numbers: dict[str, tuple[int, int]]) -> dict[str, Any]:
    health, damage = numbers[_pick(form["is"], numbers)]
    raw = {
        "name": _name(form["name"]),
        "emoji": _pick(form["emoji"], EMOJIS),
        "health": health,
        "damage": damage,
        "wind_up": _clean(form["before_big_hit"], _TASK),
        "weak": _pick(form["weak_against"], KINDS),
    }
    # One gift is enough, and only the last enemy has one.
    gift = _GIFTS[_pick(form["gift"], _GIFTS)]
    return {**raw, **gift} if numbers is _LAST else raw


def _only_with_the_item(scene: dict[str, Any], items: dict[str, Any]) -> None:
    """A choice whose words use the item that helps it is only for who has it.

    One choice always stays open to everybody.
    """
    for option in scene.get("options", ()):
        item = option.get("check", {}).get("helped_by")
        others = [o for o in scene["options"] if o is not option]
        if item is None or all("needs" in other for other in others):
            continue
        told = [option["label"], option["win"]["text"], option["fail"]["text"]]
        used = set(re.findall(r"\w+", " ".join(told).lower()))
        if used.issuperset(re.findall(r"\w+", items[item]["label"].lower())):
            option["needs"] = item


def build(shape: Shape, form: dict[str, Any]) -> dict[str, Any]:
    """The form as a story file (raises :class:`StoryError`)."""
    try:
        form = _named(
            form,
            {
                key: f"the {_name(form['items'][key]['label']).lower()}"
                for key in shape.items
            },
        )
        raw = {
            "title": _clean(form["title"], _TITLE),
            "emoji": _pick(form["emoji"], EMOJIS),
            "teaser": _clean(form["teaser"], _TEASER),
            "minutes": "about 20 minutes",
            "start": shape.start,
            "items": {
                key: {
                    "label": _name(form["items"][key]["label"]),
                    "emoji": _pick(form["items"][key]["emoji"], EMOJIS),
                }
                for key in shape.items
            },
            "enemies": {
                "first": _enemy(form["enemies"]["first"], _FIRST),
                "last": _enemy(form["enemies"]["last"], _LAST),
            },
            "scenes": {p.key: _scene(p, form["scenes"][p.key]) for p in shape.places},
        }
    except (KeyError, TypeError, AttributeError) as exc:
        raise StoryError(f"the form is not complete: {exc}") from exc
    for scene in raw["scenes"].values():
        _only_with_the_item(scene, raw["items"])
    return raw


# Fields of a story that are for the program; everything else is read by players.
_NO_TEXT = frozenset(
    {"goto", "key", "skill", "start", "enemy", "emoji", "weak", "look", "minutes"}
    | {"gain", "needs", "helped_by", "weakened_by"},
)


def words(raw: dict[str, Any]) -> list[str]:
    """Every text a player can read in a story, for the safety check."""
    found: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, inner in value.items():
                if key not in _NO_TEXT:
                    walk(inner)
        elif isinstance(value, list):
            for inner in value:
                walk(inner)
        elif isinstance(value, str):
            found.append(value)

    walk(raw)
    return found


__all__ = [
    "EMOJIS",
    "SHAPES",
    "Place",
    "Shape",
    "Way",
    "build",
    "plan",
    "schema",
    "words",
]
