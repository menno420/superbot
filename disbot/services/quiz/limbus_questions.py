"""Limbus Company questions, made from the bot's own Project Moon facts.

Only facts that hold on their own are used. The fixtures' free prose is asked
about for a short list of entries whose first sentence describes one thing only.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from services import projmoon_data_service as data
from services.quiz.questions import EASY, HARD, MEDIUM, Question

TOPIC = "limbus"
_BLANK = "\\_\\_\\_\\_"

# Entries whose first sentence fits no other entry of the same kind.
_DESCRIBED = {
    "status": ("Burn", "Bleed", "Rupture", "Charge", "Haste"),
    "mechanic": (
        "Clash",
        "Speed",
        "Sanity",
        "Stagger",
        "Mental Break",
        "Resonance",
        "Identity",
    ),
}


def _others(names: Iterable[str], answer: str) -> tuple[str, ...]:
    return tuple(name for name in dict.fromkeys(names) if name != answer)


def _hide(name: str, text: str) -> str:
    """The first sentence of ``text`` with every form of ``name`` blanked out."""
    first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
    stem = re.escape(name[:6] if len(name) > 6 and " " not in name else name)
    return re.sub(rf"\b{stem}\w*", _BLANK, first, flags=re.IGNORECASE)


def build() -> Iterable[Question]:
    """Every Limbus question."""
    yield from _origins()
    yield from _sins()
    yield from _grades()
    for kind, names in _DESCRIBED.items():
        entries = data.get_entries(kind)
        for entry in entries:
            if entry.canonical in names:
                text = _hide(entry.canonical, entry.description)
                ask = "Which word is missing?" if _BLANK in text else "What is this?"
                yield Question(
                    id=f"limbus:what:{entry.id}",
                    topic=TOPIC,
                    kind="combat",
                    difficulty=MEDIUM,
                    prompt=f"{ask}\n\n> {text}",
                    answer=entry.canonical,
                    # Sinking reads too much like Burn to be a wrong answer.
                    wrong=_others(
                        (e.canonical for e in entries if e.canonical != "Sinking"),
                        entry.canonical,
                    ),
                )


def _origins() -> Iterable[Question]:
    origins = data.sinner_origins()
    for origin in origins:
        # Yi Sang is named after the author himself, Faust and Don Quixote after
        # the book: asking for those would give the answer away.
        name, work, author = origin.canonical, origin.work, origin.author
        why = f"{name} is drawn from {work} by {author}."
        if name.casefold() not in author.casefold():
            yield Question(
                id=f"limbus:author:{name}",
                topic=TOPIC,
                kind="author",
                difficulty=MEDIUM,
                prompt=f"Which writer created the character that **{name}** is based on?",
                answer=author,
                wrong=_others((o.author for o in origins), author),
                why=why,
                fact=f"origin:{name}",
            )
        if (
            name.casefold() not in work.casefold()
            and name.casefold() not in author.casefold()
        ):
            yield Question(
                id=f"limbus:book:{name}",
                topic=TOPIC,
                kind="book",
                difficulty=EASY,
                prompt=f"Which Sinner is drawn from **{work}**?",
                answer=name,
                wrong=_others((o.canonical for o in origins), name),
                why=why,
                fact=f"origin:{name}",
            )


def _sins() -> Iterable[Question]:
    sins = data.get_entries("sin")
    for sin in sins:
        colour = sin.extra.get("color")
        if not colour:
            continue
        yield Question(
            id=f"limbus:colour:{sin.id}",
            topic=TOPIC,
            kind="sin",
            difficulty=EASY,
            prompt=f"Which colour belongs to the Sin **{sin.canonical}**?",
            answer=colour,
            wrong=_others((s.extra.get("color", "") for s in sins), colour),
            fact=f"sin:{sin.id}",
        )
        yield Question(
            id=f"limbus:sin:{sin.id}",
            topic=TOPIC,
            kind="sin",
            difficulty=EASY,
            prompt=f"Which Sin has the colour **{colour.lower()}**?",
            answer=sin.canonical,
            wrong=_others((s.canonical for s in sins), sin.canonical),
            fact=f"sin:{sin.id}",
        )


def _grades() -> Iterable[Question]:
    grades = sorted(data.get_entries("ego_grade"), key=lambda g: g.extra.get("rank", 0))
    names = [grade.canonical for grade in grades]
    order = " → ".join(names)
    for lower, higher in zip(names, names[1:], strict=False):
        yield Question(
            id=f"limbus:grade-above:{lower}",
            topic=TOPIC,
            kind="grade",
            difficulty=HARD,
            prompt=f"Which E.G.O grade comes right above **{lower}**?",
            answer=higher,
            wrong=tuple(n for n in names if n not in (lower, higher)),
            why=f"From low to high: {order}.",
            fact=f"grade:{lower}",
        )
    if names:
        yield Question(
            id="limbus:grade-top",
            topic=TOPIC,
            kind="grade",
            difficulty=EASY,
            prompt="What is the highest E.G.O grade?",
            answer=names[-1],
            wrong=tuple(names[:-1]),
            why=f"From low to high: {order}.",
        )
