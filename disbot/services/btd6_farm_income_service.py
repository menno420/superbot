"""Banana Farm money answers: which farm is asked about, and what it makes.

The sums live in :mod:`utils.btd6.farm_income`; this service reads the committed
farm data, finds the farms a question names ("420 farm", "banana central",
"five 2-0-3 farms") and writes the answer or the grounding facts. Read-only.
"""

from __future__ import annotations

import re

from services import btd6_data_service, btd6_stats_service
from utils.btd6 import difficulty_costs, tier_codes
from utils.btd6.farm_income import FarmIncome, from_tier, sum_text
from utils.btd6.quantities import quantity_before

FARM_ID = "banana_farm"
_FARM_NAME = "Banana Farm"
_MAX_FARMS = 6
_FACT_ROW_CHARS = 190  # a grounding line is cut at 240

_CODE_RE = re.compile(r"(?<![\d$,.-])([0-5])-?([0-5])-?([0-5])(?![\d%-]|[,.]\d)")
_FARM_RE = re.compile(r"\bfarms?\b|\bbananas?\b(?! farmers?\b)", re.I)

# What players call the upgrades besides their full names.
_NICKNAMES: dict[str, str] = {
    "plantation": "300",
    "research facility": "400",
    "brf": "400",
    "bank": "030",
    "banks": "030",
    "imf": "040",
    "loan": "040",
    "nomics": "050",
    "monkeynomics": "050",
    "monkey nomics": "050",
    "market place": "003",
    "wall street": "005",
    "mws": "005",
}
# Common words: these name a farm only next to a farm word, a code or "monkey".
_COMMON_WORDS = frozenset({"bank", "banks", "loan", "plantation", "marketplace"})

_MAKES_RE = re.compile(
    r"\bmakes?\b|\bmaking\b|\bearn(?:s|ing|ings)?\b|\bincome\b|\bgenerat\w*\b"
    r"|\bproduc(?:es?|ing|tion)\b|\bprofits?\b|\byields?\b|\bgives?\b"
    r"|\bper round\b|\ba round\b|\beach round\b|\bevery round\b",
    re.I,
)
_MONEY_RE = re.compile(
    r"\bmoney\b|\bcash\b|\bincome\b|\bhow much\b|\bhow many\b|\bearn(?:s|ing|ings)?\b"
    r"|\bprofits?\b|\bmost\b|\$|\bwhat do(?:es)?\b.*\bmakes?\b",
    re.I,
)
_PAYBACK_RE = re.compile(
    r"\bpay(?:s|ing)?\s*(?:back|off|for (?:it|them)sel(?:f|ves))\b|\bpayback\b"
    r"|\bbreak(?:s|ing)?\s*even\b|\bearn(?:s|ed)?\s+(?:it|its (?:cost|money|price)|"
    r"(?:it|them)sel(?:f|ves))\s*back\b|\breturn on investment\b|\broi\b",
    re.I,
)
# A price question, advice, or another money source: not this answer's business.
_COST_RE = re.compile(r"\bcosts?\b|\bprices?\b|\bbuy(?:ing)?\b|\bsell\w*\b", re.I)
_DEFER_RE = re.compile(
    r"\bshould\b|\bbest\b|\brecommend\w*\b|\bworth\b|\bstrateg\w*\b|\bbetter\b"
    r"|\bincreas\w*\b(?! production)|\bways?\b|\bknowledges?\b|\bmk\b|\bfertili[sz]er\b"
    r"|\bbenjamin\b|\bbucc\w*\b|\bmerchant\w*\b|\bvillages?\b|\bmonkey (?:town|city)\b"
    r"|\bdouble cash\b|\b2x cash\b|\bbattles\b|\bbtdb\b|\bparagons?\b|\bsubsid\w*\b",
    re.I,
)
_NO_INCOME_RE = re.compile(r"\b(chimps|deflation)\b", re.I)
_HALF_CASH_RE = re.compile(r"\bhalf cash\b", re.I)
_ALL_RE = re.compile(
    r"\b(?:each|every|all|which)\b[^?]*\b(?:upgrades?|tiers?|farms?|paths?|crosspaths?)\b"
    r"|\bmost (?:money|cash|income)\b",
    re.I,
)
_DIFFICULTY_RE = re.compile(r"\b(easy|medium|hard|impoppable|impop)\b", re.I)
_ROUND_WORD_RE = re.compile(
    r"\b(?:rounds?|r)\s*\d{1,3}(?:\s*(?:to|through|until|till|and|[-–])\s*"
    r"(?:rounds?\s*|r)?\d{1,3})?\b|\b\d{1,3}\s+rounds?\b",
    re.I,
)
_RANGE_RE = re.compile(
    r"\b(?:rounds?|r)\s*(\d{1,3})\s*(?:to|through|until|till|and|[-–])\s*"
    r"(?:rounds?\s*|r)?(\d{1,3})\b",
    re.I,
)
_SPAN_RE = re.compile(r"\b(?:in|over|after|for|every)\s+(\d{1,3})\s+rounds\b", re.I)

# The farms worth listing side by side: every single path, plus the crosspath
# players take on each of the tier 3+ upgrades.
# The bare question only; "best farm for CHIMPS" or "with Benjamin" needs thought.
_BEST_FARM_RE = re.compile(
    r"^\W*(?:<@[!&]?\d+>\s*)?(?:what(?:'s|s| is)?|which)\s+(?:is )?(?:the )?"
    r"(?:best (?:banana )?farm|(?:banana )?farm (?:is|makes) (?:the )?(?:best|most(?: money)?))"
    r"(?: (?:upgrade|crosspath|path))?(?: in (?:btd ?6|bloons))?\W*$",
    re.I,
)
_TABLE_CODES: tuple[str, ...] = (
    "000", "100", "200", "300", "320", "400", "420", "500", "520",
    "020", "030", "230", "040", "240", "050", "250",
    "003", "203", "004", "204", "005", "205",
)  # fmt: skip


def income_for(code: str) -> FarmIncome | None:
    """The income of the farm at crosspath ``code`` ("420"), or ``None``."""
    stats = btd6_stats_service.get_tower_stats(FARM_ID)
    tier = stats.tier(code) if stats is not None else None
    return from_tier(tier) if tier else None


def cost_for(code: str, difficulty: str = "medium") -> int | None:
    """Full price of one farm at ``code``, base and every upgrade included."""
    priced = btd6_data_service.crosspath_cost(_FARM_NAME, code)
    if not priced.get("found"):
        return None
    return priced["unit_costs_by_difficulty"].get(difficulty)


def _upgrade_names() -> dict[str, str]:
    """Lower-case upgrade name → the single-path code it stands for."""
    entry = btd6_data_service.get_tower(FARM_ID)
    names: dict[str, str] = {}
    for index, key in enumerate(("top", "mid", "bot")):
        for tier, name in enumerate(
            (entry.upgrade_paths or {}).get(key, ()) if entry else (),
            1,
        ):
            digits = ["0", "0", "0"]
            digits[index] = str(tier)
            names[name.lower()] = "".join(digits)
    return names


def _merge(left: str, right: str) -> str | None:
    """``left`` with ``right``'s upgrades added, or ``None`` if the game forbids it."""
    code = "".join(max(a, b) for a, b in zip(left, right, strict=True))
    return code if tier_codes.is_legal(code) else None


def _common_words_mean_farm(low: str) -> bool:
    """Whether "bank" or "marketplace" in this text can only be the upgrade."""
    return bool(_FARM_RE.search(low) or _CODE_RE.search(low) or "monkey" in low)


def _names_a_farm(low: str) -> bool:
    """A farm word or one of its upgrades, and no other tower beside it."""
    for tower in btd6_data_service.get_dataset().towers:
        if tower.id == FARM_ID:
            continue
        for name in (tower.canonical, *tower.aliases):
            if len(name) >= 3 and re.search(rf"\b{re.escape(name.lower())}s?\b", low):
                return False
    if _FARM_RE.search(low):
        return True
    common_ok = _common_words_mean_farm(low)
    return any(
        re.search(rf"\b{re.escape(name)}s?\b", low)
        for name in (*_upgrade_names(), *_NICKNAMES)
        if common_ok or name not in _COMMON_WORDS
    )


def farms_in_text(text: str) -> list[tuple[str, int]]:
    """The farms ``text`` names, as ``(code, quantity)`` in order of appearance.

    A bare "farm" is the farm without upgrades. An upgrade name next to a code
    that already contains it ("4-2-0 research facility") is the same farm.
    """
    blanked = _ROUND_WORD_RE.sub(lambda m: " " * len(m.group(0)), text)
    low = blanked.lower()
    found: list[tuple[int, int, str]] = []  # (start, end, code)
    for match in _CODE_RE.finditer(blanked):
        code = "".join(match.groups())
        if tier_codes.is_legal(code):
            found.append((match.start(), match.end(), code))
    has_context = _common_words_mean_farm(low)

    names = {**_upgrade_names(), **_NICKNAMES}
    taken: list[tuple[int, int]] = []
    named: list[tuple[int, int, str]] = []
    for name in sorted(names, key=len, reverse=True):
        if name in _COMMON_WORDS and not has_context:
            continue
        for match in re.finditer(rf"\b{re.escape(name)}s?\b", low):
            span = match.span()
            if any(span[0] < end and span[1] > start for start, end in taken):
                continue
            taken.append(span)
            named.append((*span, names[name]))
    named.sort()

    codes = [code for _s, _e, code in found]
    for start, end, code in named:
        if any(_merge(have, code) == have for have in codes):
            continue
        previous = found[-1] if found else None
        joiner = low[previous[1] : start].strip() if previous else ""
        merged = _merge(previous[2], code) if previous else None
        if previous and merged and joiner in ("with", "+", "and also", "with a"):
            found[-1] = (previous[0], end, merged)
        else:
            found.append((start, end, code))
        codes = [c for _s, _e, c in found]
    found.sort()

    farms: list[tuple[str, int]] = []
    for start, _end, code in found:
        if all(code != have for have, _n in farms):
            farms.append((code, quantity_before(blanked, start) or 1))
    if not farms:
        bare = re.search(r"\b(?:banana )?farms?\b", low) or _FARM_RE.search(low)
        if bare:
            farms.append(("000", quantity_before(blanked, bare.start()) or 1))
    return farms[:_MAX_FARMS]


def is_income_question(text: str) -> bool:
    """True when ``text`` asks what a Banana Farm makes, or when it pays back."""
    low = (text or "").lower()
    if not low or _DEFER_RE.search(low):
        return False
    if not _names_a_farm(low):
        return False
    if _PAYBACK_RE.search(low):
        return True
    if _COST_RE.search(low):
        return False
    return bool(_MAKES_RE.search(low) and _MONEY_RE.search(low))


def _label(code: str) -> str:
    """``4-2-0 Banana Farm (Banana Research Facility + Valuable Bananas)``."""
    if code == "000":
        return "Banana Farm without upgrades"
    names = {c: n for n, c in _upgrade_names().items()}
    parts = []
    for index, tier in enumerate(code):
        if tier != "0":
            digits = ["0", "0", "0"]
            digits[index] = tier
            parts.append((int(tier), names.get("".join(digits), "")))
    parts.sort(key=lambda part: -part[0])
    title = " + ".join(name.title() for _t, name in parts if name)
    return f"{tier_codes.format_code(code)} Banana Farm ({title})"


def _version() -> str:
    return btd6_data_service.get_dataset().game_version or "current"


def _footer(*, bank: bool) -> str:
    interest = (
        " A bank adds 15% at the end of each round, that round's money included."
        if bank
        else ""
    )
    return (
        f"_(Game data {_version()}, all bananas collected, no other buffs.{interest})_"
    )


def _span_rounds(text: str) -> tuple[int, str] | None:
    """The stretch a question asks a total for: ``(31, "rounds 20 to 50")``."""
    match = _RANGE_RE.search(text)
    if match:
        low, high = sorted((int(match.group(1)), int(match.group(2))))
        return high - low + 1, f"rounds {low} to {high}"
    match = _SPAN_RE.search(text)
    if match and int(match.group(1)) > 1:
        return int(match.group(1)), f"{match.group(1)} rounds"
    return None


def _one_farm_lines(
    income: FarmIncome,
    quantity: int,
    *,
    difficulty: str,
    factor: float,
    span: tuple[int, str] | None,
) -> list[str]:
    each = round(income.per_round * factor)
    lines = []
    if quantity > 1:
        lines.append(
            f"**{quantity} × {_label(income.code)}** make "
            f"**${each * quantity:,} per round** (${each:,} each).",
        )
    else:
        lines.append(f"A **{_label(income.code)}** makes **${each:,} per round**.")
    halved = ", halved by Half Cash" if factor != 1 else ""
    lines.append(f"• The sum: {sum_text(income)}{halved}.")
    if income.is_bank:
        lines.append(
            f"• The bank holds ${income.bank_capacity:,}.",
        )
        if factor == 1:
            lines[-1] = (
                f"• With interest, an empty bank reaches its ${income.bank_capacity:,} "
                f"limit in {income.rounds_to_fill()} rounds: about "
                f"${income.bank_per_round():,} per round if you empty it when full."
            )
        if income.code[1] == "4":
            lines.append(
                "• The IMF Loan ability gives $9,000 at once, paid back from income.",
            )
        elif income.code[1] == "5":
            lines.append(
                "• The Monkey-Nomics ability gives $9,000 per use on top of this, "
                "without paying it back.",
            )
    elif span:
        rounds, label = span
        lines.append(
            f"• Over {label}: **${each * quantity * rounds:,}** ({rounds} rounds).",
        )
    cost = cost_for(income.code, difficulty)
    if cost and factor == 1:
        subject = "Each one" if quantity > 1 else "It"
        # The loan is what a 0-4-0 or 0-5-0 is bought for, so a payback time
        # without it would say too little.
        loan = income.code[1] in "45"
        lines.append(
            f"• {subject} costs ${cost:,} in total on {difficulty.capitalize()}"
            + (
                "."
                if loan
                else f" and pays for itself in {income.payback_rounds(cost)} rounds."
            ),
        )
    if income.lives:
        lines.append(f"• It also gives {income.lives} lives per round.")
    return lines


def _compare_lines(
    farms: list[tuple[FarmIncome, int]],
    *,
    difficulty: str,
    factor: float,
) -> list[str]:
    lines = [f"**Banana Farm income per round** ({difficulty.capitalize()} prices)"]
    for income, quantity in farms:
        each = round(income.per_round * factor)
        total = f"**${each * quantity:,}**"
        if quantity > 1:
            total += f" for {quantity} (${each:,} each)"
        if income.is_bank and factor == 1:
            total += f" (about ${income.bank_per_round():,} with interest)"
        line = f"• **{_label(income.code)}**: {total}"
        cost = cost_for(income.code, difficulty)
        if cost and factor == 1:
            line += f", costs ${cost:,}, back in {income.payback_rounds(cost)} rounds"
        lines.append(line)
    if len(farms) == 2 and factor == 1 and all(n == 1 for _i, n in farms):
        (low, _a), (high, _b) = sorted(farms, key=lambda farm: farm[0].earning_rate())
        low_cost, high_cost = (cost_for(i.code, difficulty) for i in (low, high))
        gain = high.earning_rate() - low.earning_rate()
        if _merge(low.code, high.code) == high.code and gain and low_cost and high_cost:
            step = high_cost - low_cost
            lines.append(
                f"→ Going from {tier_codes.format_code(low.code)} to "
                f"{tier_codes.format_code(high.code)} costs ${step:,} and adds "
                f"${gain:,} per round: back in {-(-step // gain)} rounds.",
            )
    return lines


def _table_lines() -> list[str]:
    lines = ["**Banana Farm income per round, by upgrade**"]
    for code in _TABLE_CODES:
        income = income_for(code)
        if income is None:
            continue
        line = f"• **{tier_codes.format_code(code)}**: ${income.per_round:,}"
        if income.is_bank:
            line += f" (about ${income.bank_per_round():,} with interest)"
        lines.append(line)
    lines.append("Ask about one, like “420 farm”, for its cost and payback time.")
    return lines


def _best_lines() -> list[str]:
    farms = []
    for code in _TABLE_CODES:
        income, cost = income_for(code), cost_for(code)
        rounds = income.payback_rounds(cost) if income and cost else None
        if income and cost and rounds:
            farms.append((rounds, cost, income))
    if not farms:
        return []
    quick = sorted(farms, key=lambda farm: farm[:2])[:3]
    rich = max(farms, key=lambda farm: farm[2].earning_rate())
    lines = ["**The best Banana Farm depends on how many rounds are left.**"]
    lines.append("• Pays for itself fastest:")
    lines += [
        f"  - **{_label(income.code)}**: {rounds} rounds, costs ${cost:,}, makes "
        f"${income.earning_rate():,} per round"
        + (" with interest" if income.is_bank else "")
        for rounds, cost, income in quick
    ]
    rounds, cost, income = rich
    lines.append(
        f"• Most income: **{_label(income.code)}**, ${income.earning_rate():,} per "
        f"round, costs ${cost:,}, back in {rounds} rounds.",
    )
    return lines


def income_reply(text: str) -> str | None:
    """The finished answer to a farm money question, or ``None`` if it isn't one."""
    if _BEST_FARM_RE.match(text or ""):
        best = _best_lines()
        return "\n".join([*best, _footer(bank=True)]) if best else None
    if not is_income_question(text):
        return None
    mode = _NO_INCOME_RE.search(text)
    if mode:
        name = "CHIMPS" if mode.group(1).lower() == "chimps" else "Deflation"
        return (
            f"In **{name}** a Banana Farm makes **nothing**: that mode has no income."
        )
    factor = 0.5 if _HALF_CASH_RE.search(text) else 1.0
    match = _DIFFICULTY_RE.search(text)
    difficulty = (
        difficulty_costs.normalize_difficulty(match.group(1).lower())
        if match
        else "medium"
    )
    named = farms_in_text(text)
    farms = [(i, n) for code, n in named if (i := income_for(code)) is not None]
    if not farms:
        return None
    only_bare = [code for code, _n in named] == ["000"]
    if only_bare and _ALL_RE.search(text) and factor == 1:
        lines, bank = _table_lines(), True
    elif len(farms) == 1:
        income, quantity = farms[0]
        lines = _one_farm_lines(
            income,
            quantity,
            difficulty=difficulty,
            factor=factor,
            span=_span_rounds(text),
        )
        bank = income.is_bank
        if only_bare and quantity == 1:
            lines.append(
                "• With upgrades it grows fast: 2-0-0 makes "
                f"${_per_round('200'):,}, 3-2-0 ${_per_round('320'):,}, 4-2-0 "
                f"${_per_round('420'):,} and 5-2-0 ${_per_round('520'):,}.",
            )
    else:
        lines = _compare_lines(farms, difficulty=difficulty, factor=factor)
        bank = any(income.is_bank for income, _n in farms)
    lines.append(_footer(bank=bank))
    return "\n".join(lines)


def _per_round(code: str) -> int:
    income = income_for(code)
    return income.per_round if income else 0


def income_facts() -> list[str]:
    """Grounding lines with the income of every farm the game allows.

    For the questions the fixed answer leaves to the model ("should I buy a 2-0-3
    or a 3-2-0 farm", a follow-up "and with 5-2-0?"), so it quotes and never sums.
    """
    stats = btd6_stats_service.get_tower_stats(FARM_ID)
    if stats is None:
        return []
    entries: list[str] = []
    for code in stats.tier_codes():
        income = income_for(code)
        if income is None:
            continue
        text = f"{tier_codes.format_code(code)} ${income.per_round:,}"
        if income.is_bank:
            text += f" (~${income.bank_per_round():,} with interest)"
        entries.append(text)
    lines = [
        "[btd6_farm_income] Banana Farm TOTAL income per round by crosspath, all "
        "bananas collected, worked out from game data. Quote these totals; never "
        "multiply banana values yourself.",
    ]
    row = ""
    for entry in entries:
        if row and len(row) + len(entry) > _FACT_ROW_CHARS:
            lines.append(f"[btd6_farm_income] per round: {row}")
            row = ""
        row = f"{row}; {entry}" if row else entry
    if row:
        lines.append(f"[btd6_farm_income] per round: {row}")
    return lines


__all__ = [
    "FARM_ID",
    "cost_for",
    "farms_in_text",
    "income_facts",
    "income_for",
    "income_reply",
    "is_income_question",
]
