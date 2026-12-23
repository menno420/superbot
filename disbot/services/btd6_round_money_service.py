"""Money from one round to another, as a fixed answer.

The model got these questions right, wrong or refused depending on the wording, and
"r60→r80" was answered for round 60 only (live test 2026-12-23). One reader now finds
the rounds and the game mode in a question; the sums come from
:func:`services.btd6_data_service.round_cash`. No Discord, no network, no model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from services import btd6_data_service
from utils.btd6 import difficulty_costs, tier_codes
from utils.btd6.keywords import ABR_CUE_RE

_ROUND = r"(?:rounds?|rnds?|rds?|r)\s*"
_NUMBER = r"(\d{1,3})(?![\d.,]*\d)(?!\s*[%k$])\b"
_EDGE = r"(?:the\s+)?(?:(?:start|beginning|end)\s+of\s+)?(?:the\s+)?"
_TO = r"\s*(?:up\s+to|to|through|thru|until|untill|till|til|[-–—=]*>|→|[-–—])\s*"
_SPAN_RES = (
    re.compile(rf"\b{_ROUND}{_NUMBER}{_TO}{_EDGE}(?:{_ROUND})?{_NUMBER}", re.I),
    re.compile(
        rf"\b(?:from|between)\s+{_EDGE}(?:{_ROUND})?{_NUMBER}"
        rf"(?:{_TO}|\s+and\s+){_EDGE}(?:{_ROUND})?{_NUMBER}",
        re.I,
    ),
    re.compile(rf"\b{_NUMBER}{_TO}{_EDGE}{_ROUND}{_NUMBER}", re.I),
)
_ONE_RE = re.compile(rf"\b{_ROUND}{_NUMBER}", re.I)
_MONEY_RE = re.compile(
    r"\b(?:cash|money|income|earn(?:ed|ings?|s)?|gain(?:ed|s)?)\b"
    r"|\bhow much (?:does|do|will|did) (?:rounds?\s*|r)\d{1,3} (?:give|pay|make)",
    re.I,
)
_OTHER_SUBJECT_RE = re.compile(
    r"\b(?:rbe|xp|experience|econom\w*|stats?|overview|summary|breakdown|farms?|banks?"
    r"|pops?|bloons? (?:spawn|appear)|lives|tokens?|trophies|monkey money|mm|coins?"
    r"|should i|recommend\w*|worth it|best|battles|boss|bosses)\b",
    re.I,
)
_TOTAL_RE = re.compile(
    r"\bby\b|\bafter\b|\bbefore\b|\btotal\b|\bcumulative\b|\bhave\b|\bso far\b"
    r"|\buntil\b|\btill?\b|\bup to\b|\bthrough\b|\breach\w*\b|\ball the way\b",
    re.I,
)
_BEFORE_RE = re.compile(
    rf"\b(?:before|start of|beginning of)\s+(?:the\s+)?{_ROUND}\d", re.I
)
_EACH_RE = re.compile(r"\b(?:per|each|every) round\b|\bround by round\b", re.I)
_DIFFERENCE_RE = re.compile(r"\bdifference\b", re.I)
_AFFORD_RE = re.compile(r"\bafford\b|\benough (?:cash|money)\b", re.I)
_CODE_RE = re.compile(r"(?<![\d-])([0-5])-?([0-5])-?([0-5])(?![\d-])")
_EACH_LIMIT = 20


@dataclass(frozen=True)
class _Game:
    """What the named mode changes about the money."""

    label: str = ""
    first_round: int = 1
    start_cash: float = 650.0
    factor: float = 1.0
    roundset: str = "default"


def round_span(text: str) -> tuple[int, int] | None:
    """The one stretch of rounds a question names, lowest first; else ``None``."""
    found = {
        (min(a, b), max(a, b))
        for pattern in _SPAN_RES
        for match in pattern.finditer(text)
        for a, b in [(int(match.group(1)), int(match.group(2)))]
    }
    return found.pop() if len(found) == 1 else None


def _named_game(text: str) -> _Game | None:
    """The mode in the question; ``None`` when that mode earns no money at all."""
    modes = {mode.id: mode for mode in btd6_data_service.get_dataset().modes}

    def says(pattern: str) -> bool:
        return re.search(rf"\b(?:{pattern})\b", text, re.I) is not None

    if says("deflation"):
        return None
    label, first, start, factor, roundset = "", 1, 650.0, 1.0, "default"
    if ABR_CUE_RE.search(text):
        label, first, roundset = "Alternate Bloons Rounds", 3, "alternate"
    else:
        for words, mode_id in (
            ("chimps", "chimps"),
            ("impoppable|impop", "impoppable"),
            ("hard", "hard"),
            ("medium", "medium"),
            ("easy", "easy"),
        ):
            if says(words):
                label = modes[mode_id].canonical
                first = modes[mode_id].rules.get("start_round", 1)
                break
    if says("half[ -]cash"):
        half = modes["half_cash"]
        first = max(first, modes["hard"].rules["start_round"])
        factor = half.rules["income_multiplier"]
        label = (
            f"{label} + {half.canonical}" if roundset != "default" else half.canonical
        )
    elif says("double[ -]cash"):
        factor, start = 2.0, start * 2
        label = f"{label} + Double Cash" if label else "Double Cash"
    return _Game(label, first, start, factor, roundset)


def _sum(low: int, high: int, game: _Game) -> float | None:
    found = btd6_data_service.round_cash(low, high, game.roundset)
    amount = found.get("range_cash", found.get("round_cash"))
    if not found.get("found") or amount is None:
        return None
    return float(amount) * game.factor


def _total(high: int, game: _Game) -> float | None:
    """Everything a game has given by the end of round ``high``."""
    if high < game.first_round:
        return game.start_cash
    earned = _sum(game.first_round, high, game)
    return None if earned is None else game.start_cash + earned


def _usd(value: float) -> str:
    return f"${value:,.0f}"


def _so_far(moment: str, total: str, game: _Game) -> str:
    where = f"{game.label} starts at" if game.label else "Played from"
    return (
        f"{where} round {game.first_round}: {moment} you have earned {total}, the "
        f"{_usd(game.start_cash)} you start with included."
    )


def _foot() -> str:
    version = btd6_data_service.get_dataset().game_version or "current"
    return f"_(Every Bloon popped, no farms or other income. Game data {version}.)_"


def _last_round(game: _Game) -> int:
    rounds = btd6_data_service.round_cash(1, 1, game.roundset)
    if not rounds.get("found"):
        return 0
    high = 1
    while btd6_data_service.get_round(high + 1, game.roundset) is not None:
        high += 1
    return high


def _deflation_reply() -> str:
    mode = next(
        mode for mode in btd6_data_service.get_dataset().modes if mode.id == "deflation"
    )
    return (
        f"**Deflation gives no money at all.** You start at round "
        f"{mode.rules['start_round']} with {_usd(mode.rules['starting_cash'])} and "
        "that is everything you get."
    )


def round_money_reply(text: str, *, names_entity: bool = False) -> str | None:
    """The money of one round or a stretch of rounds, or ``None``.

    ``names_entity``: the question also names a tower or hero, so it is about what
    that earns or costs and not about the rounds.
    """
    if names_entity or not _MONEY_RE.search(text) or _OTHER_SUBJECT_RE.search(text):
        return None
    if _AFFORD_RE.search(text) or not _ONE_RE.search(text):
        return None
    from services import ai_round_cash_workflow as workflow
    from services import btd6_context_service

    if len(btd6_context_service.named_round_ranges(text.lower())) > 1:
        return None  # two stretches: the comparison answer
    span = round_span(text)
    plan = workflow.plan_question(text)
    if span is None and plan is not None and plan.round_end is not None:
        span = (
            min(plan.round_start, plan.round_end),
            max(plan.round_start, plan.round_end),
        )
    game = _named_game(text)
    if game is None:
        return _deflation_reply()
    singles = {int(match.group(1)) for match in _ONE_RE.finditer(text)}
    if span is None and len(singles) == 2 and workflow.stated_balance(text):
        span = (min(singles), max(singles))
    if span is None and len(singles) != 1:
        return None
    low, high = span or (min(singles), min(singles))
    last = _last_round(game)
    if high > last:
        return (
            f"My game data has the money of rounds 1 to {last}, so I can't add up "
            f"round {high}."
        )
    on = f" on {game.label}" if game.label else ""
    if span is None or low == high:
        return _one_round(text, high, game, on)
    if _DIFFERENCE_RE.search(text):
        return _difference(low, high, game, on)

    # "I have $5,000 at the end of round 53": round 53 is already in that amount.
    if workflow.starts_after(text, low):
        low += 1
    low = max(low, game.first_round)
    if low > high:
        return None
    amount = _sum(low, high, game)
    total = _total(high, game)
    if amount is None or total is None:
        return None
    rounds = high - low + 1
    lines = [
        f"**Rounds {low} to {high} give {_usd(amount)}**{on} "
        f"({rounds} rounds, both ends counted).",
    ]
    balance = workflow.stated_balance(text)
    if balance:
        lines.append(
            f"• With your {_usd(balance)} that makes **{_usd(balance + amount)}**."
        )
    else:
        lines.append("• " + _so_far(f"by the end of round {high}", _usd(total), game))
    if _EACH_RE.search(text):
        lines.append(f"• That is {_usd(amount / rounds)} per round on average.")
        if rounds <= _EACH_LIMIT:
            each = [
                f"R{number} {_usd(_sum(number, number, game) or 0)}"
                for number in range(low, high + 1)
            ]
            lines.append("• " + " · ".join(each))
    lines.append(_foot())
    return "\n".join(lines)


def _one_round(text: str, number: int, game: _Game, on: str) -> str | None:
    amount = _sum(number, number, game) if number else None
    if amount is None:
        return None
    before = _BEFORE_RE.search(text) is not None
    total = _total(number - 1 if before else number, game)
    if total is None:
        return None
    moment = "at the start of" if before else "by the end of"
    if number < game.first_round:
        return f"{game.label} starts at round {game.first_round} with {_usd(game.start_cash)}."
    if before or _TOTAL_RE.search(text):
        lines = [
            _so_far(f"{moment} round {number}", f"**{_usd(total)}**", game),
            f"• Round {number} itself gives {_usd(amount)}.",
        ]
    else:
        lines = [
            f"**Round {number} gives {_usd(amount)}**{on}.",
            "• " + _so_far(f"{moment} round {number}", _usd(total), game),
        ]
    return "\n".join([*lines, _foot()])


def _difference(low: int, high: int, game: _Game, on: str) -> str | None:
    first, second = _sum(low, low, game), _sum(high, high, game)
    amount = _sum(low, high, game)
    if first is None or second is None or amount is None:
        return None
    gap = round(second) - round(first)
    word = "more" if gap >= 0 else "less"
    return "\n".join(
        [
            f"**Round {high} gives {_usd(abs(gap))} {word} than round {low}**{on}: "
            f"{_usd(second)} against {_usd(first)}.",
            f"• All of rounds {low} to {high} together give {_usd(amount)}.",
            _foot(),
        ],
    )


def _wanted(text: str, towers: list[Any]) -> tuple[Any, str] | None:
    """The one tower and crosspath a question wants to buy."""
    from services import btd6_upgrade_service

    codes = {
        code
        for match in _CODE_RE.finditer(text)
        if tier_codes.is_legal(code := "".join(match.groups()))
    }
    if len(towers) == 1 and len(codes) <= 1:
        if codes:
            return towers[0].canonical, codes.pop()
        named = btd6_upgrade_service.resolve_upgrade(text).upgrade
        if named is None:
            return towers[0].canonical, "000"
    else:
        named = btd6_upgrade_service.resolve_upgrade(text).upgrade
    if named is None or codes:
        return None
    return named.tower_name, named.code


def afford_reply(text: str, towers: list[Any]) -> str | None:
    """Whether a tower fits the money of the rounds so far, or ``None``."""
    if not _AFFORD_RE.search(text) or _OTHER_SUBJECT_RE.search(text):
        return None
    rounds = {int(match.group(1)) for match in _ONE_RE.finditer(text)}
    if len(rounds) != 1 or len(towers) > 1:
        return None
    if re.search(
        r"\$|\d\s?k\b|\bparagons?\b|\band\b|\b[2-9]\d?x?\s+[a-z0-5]", text, re.I
    ):
        return None  # own money, two things or several towers: more than one sum
    wanted = _wanted(text, towers)
    game = _named_game(text)
    if wanted is None or game is None:
        return None
    priced = btd6_data_service.crosspath_cost(*wanted)
    number = rounds.pop()
    total = _total(number, game)
    if not priced.get("found") or total is None:
        return None
    match = re.search(r"\b(easy|medium|hard|impoppable|impop|chimps)\b", text, re.I)
    level = (
        difficulty_costs.normalize_difficulty(match.group(1).lower()) if match else None
    )
    if level is None:
        level = "medium" if game.first_round == 1 else "hard"
    cost = priced["unit_costs_by_difficulty"][level]
    name = f"{priced['code']} {priced['tower']}"
    left = total - cost
    verdict = (
        f"**Yes, with {_usd(left)} left**"
        if left >= 0
        else f"**No, you are {_usd(-left)} short**"
    )
    lines = [
        f"{verdict}, if you buy nothing else.",
        f"• A {name} costs {_usd(cost)} ({level.capitalize()} prices).",
        "• " + _so_far(f"by the end of round {number}", _usd(total), game),
    ]
    if left < 0:
        ready = next(
            (
                later
                for later in range(number + 1, _last_round(game) + 1)
                if (_total(later, game) or 0) >= cost
            ),
            None,
        )
        if ready:
            lines.append(f"• You have earned enough by the end of round {ready}.")
    lines.append(_foot())
    return "\n".join(lines)


__all__ = ["afford_reply", "round_money_reply", "round_span"]
