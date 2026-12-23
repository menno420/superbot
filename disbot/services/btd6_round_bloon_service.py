"""Which Bloons a round has, and which rounds have a Bloon, as fixed answers.

Asked live on 2026-12-23 the model put the first BFB on round 100 (it is round 60)
and said Camo Leads do not exist (rounds 59, 90 and 95). The round data was right, so
these answers are read straight from it. No Discord, no network, no model.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from services import btd6_data_service
from utils.btd6.keywords import ABR_CUE_RE

_KINDS = (
    ("red", r"reds?"),
    ("blue", r"blues?"),
    ("green", r"greens?"),
    ("yellow", r"yellows?"),
    ("pink", r"pinks?"),
    ("black", r"blacks?"),
    ("white", r"whites?"),
    ("purple", r"purples?"),
    ("lead", r"leads?"),
    ("zebra", r"zebras?"),
    ("rainbow", r"rainbows?"),
    ("ceramic", r"ceramics?|cerams?|cerams"),
    ("moab", r"moabs?"),
    ("bfb", r"bfbs?"),
    ("zomg", r"zomgs?"),
    ("ddt", r"ddts?"),
)
# "Bad" is also a plain word: it is the blimp in capitals or right after these.
_BAD_RE = re.compile(
    r"\bBADs?\b|\b(?i:bads|(?:first|last|a|the|fortified|many|have|any) bad)\b"
    r"(?! (?:round|idea|start))",
)
_MODIFIERS = (
    ("camo", r"camos?|camgrows?"),
    ("regrow", r"regrows?|regrowth|regens?|camgrows?"),
    ("fortified", r"fortified|forts?"),
)
_BLIMPS = ("moab", "bfb", "zomg", "ddt", "bad")
_BLIMP_CLASS_RE = re.compile(r"\bblimps?\b|\bmoab[- ]class\b", re.I)
_NUMBER_RE = re.compile(r"\b(?:rounds?|rnds?|rds?|r)\s*(\d{1,3})\b", re.I)
_WHICH_ROUNDS_RE = re.compile(
    r"\b(?:which|what|all|list|how many) (?:are )?(?:the )?rounds?\b"
    r"|\brounds? (?:with|that have|have|has|contain\w*|do|does|is|are)\b"
    r"|\bfirst\b|\blast\b|\bwhen (?:do|does|is|are|will)\b",
    re.I,
)
_CONTENT_RE = re.compile(
    r"\bwhat(?:'?s| is| are| comes?| spawns?| bloons?| appears?)?\b.*\b(?:on|in|at|of|is)\b"
    r"|\bwhat does\b.*\b(?:have|spawn|contain|bring)\b|\bwhich bloons?\b|\bhow many\b"
    r"|\b(?:does|do|is|are|has|have)\b.*\b(?:have|has|there|in|on)\b"
    r"|\bbloons? (?:on|in|of|from)\b|\bcomposition\b|\d\W+bloons?\W*$",
    re.I,
)
_OTHER_QUESTION_RE = re.compile(
    r"\b(?:cash|money|income|earn\w*|cost\w*|price|xp|experience|rbe|econom\w*|stats?"
    r"|overview|summary|rewards?|hp|health|speed|immun\w*|beat\w*|handle\w*|defend\w*"
    r"|kill\w*|pop|pops|popping|counter\w*|stop\w*|solo|deal with|good|best|need\w*"
    r"|should|strat\w*|tips?|tower\w*|hero\w*|hard|hardest|difficult|danger\w*|boss\w*"
    r"|race|odyssey|win|happens?|reach\w*|record|properties|detect\w*|see|sees|layers?|children"
    r"|parent|total|vs|versus|afford|give|pay|how long|time|seconds?|minutes?)\b",
    re.I,
)
_LAST_NORMAL_ROUND = 100


def _wanted(text: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The Bloon types and modifiers a question names."""
    kinds = [
        kind for kind, words in _KINDS if re.search(rf"\b(?:{words})\b", text, re.I)
    ]
    if _BAD_RE.search(text):
        kinds.append("bad")
    if _BLIMP_CLASS_RE.search(text):
        kinds = list(_BLIMPS)
    modifiers = tuple(
        name for name, words in _MODIFIERS if re.search(rf"\b(?:{words})\b", text, re.I)
    )
    return tuple(kinds), modifiers


def _fits(group: Any, kinds: tuple[str, ...], modifiers: tuple[str, ...]) -> bool:
    if kinds and group.get("bloon_id") not in kinds:
        return False
    has = set(group.get("modifiers") or ())
    if group.get("bloon_id") == "ddt":
        has.add("camo")  # every DDT is Camo; the data does not always write it down
    return set(modifiers) <= has


def _rounds(text: str) -> tuple[tuple[Any, ...], str]:
    if ABR_CUE_RE.search(text):
        entries = btd6_data_service.rounds_in_set("alternate")
        # Alternate Bloons Rounds starts at round 3.
        return tuple(e for e in entries if e.round_number >= 3), (
            "Alternate Bloons Rounds"
        )
    return btd6_data_service.rounds_in_set("default"), "normal rounds"


def _name(kind: str, modifiers: tuple[str, ...], count: int = 2) -> str:
    bloon = btd6_data_service.get_bloon(kind)
    base = bloon.canonical if bloon is not None else kind
    words = [m.capitalize() for m in ("camo", "regrow", "fortified") if m in modifiers]
    return " ".join([*words, base + ("" if count == 1 else "s")])


def _title(kinds: tuple[str, ...], modifiers: tuple[str, ...], count: int = 2) -> str:
    if len(kinds) == 1:
        return _name(kinds[0], modifiers, count)
    words = " ".join(m.capitalize() for m in modifiers)
    if kinds == _BLIMPS:
        base = "blimp" if count == 1 else "blimps"
    elif kinds:
        return " or ".join(_name(kind, modifiers, count) for kind in kinds)
    else:
        base = "Bloon" if count == 1 else "Bloons"
    return f"{words} {base}".strip()


def _joined(numbers: list[int]) -> str:
    """``[24, 25, 26, 40]`` as ``24 to 26 and 40``."""
    runs: list[list[int]] = []
    for number in numbers:
        if runs and number == runs[-1][1] + 1:
            runs[-1][1] = number
        else:
            runs.append([number, number])
    parts: list[str] = []
    for low, high in runs:
        if high - low >= 2:
            parts.append(f"{low} to {high}")
        else:
            parts.extend(str(number) for number in range(low, high + 1))
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


def _foot(where: str) -> str:
    version = btd6_data_service.get_dataset().game_version or "current"
    return f"_({where[0].upper()}{where[1:]}, game data {version}.)_"


def bloon_rounds_reply(text: str, *, names_tower: bool = False) -> str | None:
    """Which rounds have a Bloon ("first BFB", "rounds with camo leads"), or ``None``."""
    if names_tower or _OTHER_QUESTION_RE.search(text):
        return None
    from services.btd6_round_money_service import round_span

    span = round_span(text)
    if span is None and _NUMBER_RE.search(text):
        return None
    if span is not None and not re.search(
        r"\b(?:which|what|list) rounds?\b", text, re.I
    ):
        return None  # "which Bloons from round 40 to 60" has its own answer
    if not _WHICH_ROUNDS_RE.search(text) or not re.search(
        r"\brounds?\b|\b(?:first|last)\b|\bwhen\b",
        text,
        re.I,
    ):
        return None
    kinds, modifiers = _wanted(text)
    if not kinds and not modifiers:
        return None
    if not kinds and not re.search(r"\brounds?\b", text, re.I):
        return None  # "what was the first camo" without a round is too vague
    entries, where = _rounds(text)
    counts = {
        entry.round_number: sum(
            int(group.get("count", 0))
            for group in entry.groups
            if _fits(group, kinds, modifiers)
        )
        for entry in entries
    }
    found = [number for number in sorted(counts) if counts[number]]
    if span is not None:
        low, high = span
        inside = [number for number in found if low <= number <= high]
        title = _title(kinds, modifiers)
        return (
            f"From round {low} to {high}, {title} come on "
            f"**round{'s' if len(inside) > 1 else ''} {_joined(inside)}**.\n{_foot(where)}"
            if inside
            else f"**No round from {low} to {high} sends {title}.**\n{_foot(where)}"
        )
    if not found:
        return (
            f"**No round up to {max(counts)} sends {_title(kinds, modifiers)}.**\n"
            f"{_foot(where)}"
        )
    normal = [number for number in found if number <= _LAST_NORMAL_ROUND]
    later = [number for number in found if number > _LAST_NORMAL_ROUND]
    title = _title(kinds, modifiers)
    lines: list[str] = []
    if re.search(r"\blast\b", text, re.I):
        lines.append(
            f"Up to round {_LAST_NORMAL_ROUND}, the last {title} come on "
            f"**round {(normal or found)[-1]}**.",
        )
    else:
        first = found[0]
        lines.append(
            f"The first {title} come on **round {first}** ({counts[first]:,} of them)."
            if counts[first] > 1
            else f"The first {_title(kinds, modifiers, 1)} comes on **round {first}**.",
        )
    if len(normal) > 1:
        lines.append(
            f"• Up to round {_LAST_NORMAL_ROUND} they are on "
            f"**round{'s' if len(normal) > 1 else ''} {_joined(normal)}**.",
        )
    if later:
        lines.append(f"• After that, up to round {max(counts)}: {_joined(later)}.")
    if kinds == ("lead",) and "camo" in modifiers:
        ddts = [
            entry.round_number
            for entry in entries
            if entry.round_number <= _LAST_NORMAL_ROUND
            and any(group.get("bloon_id") == "ddt" for group in entry.groups)
        ]
        if ddts:
            lines.append(
                f"• DDTs are Camo and Lead too: round{'s' if len(ddts) > 1 else ''} "
                f"{_joined(ddts)}.",
            )
    lines.append(_foot(where))
    return "\n".join(lines)


def round_content_reply(text: str, *, names_tower: bool = False) -> str | None:
    """What one round sends ("what is on round 63"), or ``None``."""
    numbers = {int(match.group(1)) for match in _NUMBER_RE.finditer(text)}
    if names_tower or len(numbers) != 1 or _OTHER_QUESTION_RE.search(text):
        return None
    if not _CONTENT_RE.search(text):
        return None
    from services.btd6_round_money_service import round_span

    if round_span(text) is not None:
        return None  # a stretch of rounds has its own answer
    number = numbers.pop()
    entries, where = _rounds(text)
    entry = next((e for e in entries if e.round_number == number), None)
    if entry is None or not entry.groups:
        return None
    sent: Counter[tuple[str, tuple[str, ...]]] = Counter()
    for group in entry.groups:
        kind = str(group.get("bloon_id"))
        sent[kind, tuple(sorted(group.get("modifiers") or ()))] += int(
            group.get("count", 0),
        )
    parts = [
        f"**{count:,} {_name(kind, mods, count)}**"
        for (kind, mods), count in sent.items()
    ]
    everything = (
        parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"
    )
    kinds, modifiers = _wanted(text)
    lines = []
    if kinds or modifiers:
        count = sum(
            int(group.get("count", 0))
            for group in entry.groups
            if _fits(group, kinds, modifiers)
        )
        title = _title(kinds, modifiers, count)
        lines.append(
            f"Round {number} has **{count:,} {title}**."
            if count
            else f"Round {number} has **no {_title(kinds, modifiers)}**.",
        )
        if len(parts) > 1 or not count:
            lines.append(f"• The whole round: {everything}.")
    else:
        lines.append(f"Round {number} has {everything}.")
        if len(parts) > 1:
            lines.append(f"• That is {sum(sent.values()):,} Bloons in total.")
    lines.append(_foot(where))
    return "\n".join(lines)


def first_round(bloon_id: str) -> int | None:
    """The first normal round that sends this Bloon."""
    return next(
        (
            entry.round_number
            for entry in btd6_data_service.rounds_in_set("default")
            if any(group.get("bloon_id") == bloon_id for group in entry.groups)
        ),
        None,
    )


__all__ = ["bloon_rounds_reply", "first_round", "round_content_reply"]
