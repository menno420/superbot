"""Fixed Bloons answers for questions the model kept getting wrong or refused.

Each builder returns a finished answer for one kind of question, or ``None``.
They came out of the AI review log (2026-12-23): an alphabetical list the guard
refused twice, a paragon requirement whose extra sum was wrong, a boss crossing
time nobody could work out, and the DDT question answered with towers that cannot
hurt a DDT. Pure data and arithmetic; no Discord, no network.
"""

from __future__ import annotations

import math
import re
from typing import Any

from services import (
    btd6_data_service,
    btd6_estimator_service,
    btd6_stats_service,
    btd6_upgrade_service,
)
from utils.btd6 import difficulty_costs, tier_codes
from utils.btd6 import paragon_math as pm
from utils.btd6.damage_types import DAMAGE_MODIFIER_LABELS
from utils.btd6.keywords import DEGREE_CUE_RE, degree_in_text
from utils.btd6.quantities import quantity_before

_DIFFICULTY_RE = re.compile(r"\b(easy|medium|hard|impoppable|impop)\b", re.I)


def _version() -> str:
    return btd6_data_service.get_dataset().game_version or "current"


# --- alphabetical lists -------------------------------------------------------

_ALPHABETICAL_RE = re.compile(r"\balphabet\w*\b|\ba\s*(?:-|to)\s*z\b", re.I)
_LIST_SUBJECTS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("paragons", re.compile(r"\bparagons\b", re.I)),
    ("bosses", re.compile(r"\bboss(?:es)?\b", re.I)),
    ("maps", re.compile(r"\bmaps\b", re.I)),
    ("relics", re.compile(r"\brelics\b", re.I)),
    ("heroes", re.compile(r"\bhero(?:es|s)?\b", re.I)),
    ("towers", re.compile(r"\btowers?\b", re.I)),
    ("monkeys", re.compile(r"\bmonke(?:ys|ies)\b", re.I)),
)


def alphabetical_reply(text: str) -> str | None:
    """Towers, heroes, maps and so on in alphabetical order, from the dataset."""
    if not _ALPHABETICAL_RE.search(text):
        return None
    wanted = [key for key, pattern in _LIST_SUBJECTS if pattern.search(text)]
    if not wanted:
        return None
    data = btd6_data_service.get_dataset()
    names = {
        "towers": [t.canonical for t in data.towers],
        "heroes": [h.canonical for h in data.heroes],
        "maps": [m.canonical for m in data.maps],
        "bosses": [b.canonical for b in data.bosses],
        "relics": [
            r.canonical
            for group in btd6_data_service.relics_by_category().values()
            for r in group
        ],
        "paragons": [p.name for p in pm.PARAGONS],
    }
    # "All monkeys" means both kinds, unless towers or heroes were named too.
    if "monkeys" in wanted:
        wanted.remove("monkeys")
        if not {"towers", "heroes"} & set(wanted):
            wanted += ["towers", "heroes"]
    parts = []
    for key in wanted:
        items = sorted(names[key], key=str.lower)
        # Maps are too many for a line each.
        body = (
            ", ".join(items)
            if len(items) > 40
            else "\n".join(f"{n}. {item}" for n, item in enumerate(items, 1))
        )
        parts.append(f"**{key.capitalize()} ({len(items)})**\n{body}")
    return "\n\n".join(parts) + f"\n_(Game data {_version()}.)_"


# --- what a paragon degree takes ----------------------------------------------

_REQUIREMENT_RE = re.compile(
    r"\brequire\w*\b|\bneed(?:s|ed)?\b|\bhow (?:do|can|to|would)\b.*\b(?:get|make|reach)\b"
    r"|\bwhat does it take\b|\b(?:least|minimum|min|fewest|lowest)\b"
    r"|\bbalanc\w*\b|\bwell[- ]round\w*\b"
    r"|\b(?:even(?:ly)?|calculate)\b(?=.*\b(?:pops?|cash|money|sacrific\w*|power)\b)"
    r"|\bhow (?:many|much) (?:pops|cash|money)\b",
    re.I,
)
# These ask about the paragon itself, not about what it takes to get there.
_NOT_REQUIREMENT_RE = re.compile(
    r"\bdps\b|\bdamage\b|\bworth\b|\bstats?\b|\bstrong\w*\b|\bbeat\b|\bkill\b",
    re.I,
)
_LEAST_RE = r"\b(?:least|less|minimum|min|fewest|lowest|cheapest)\b[^?]*"
_LEAST_CASH_RE = re.compile(_LEAST_RE + r"\b(?:cash|money|cost)\b|\bcheapest\b", re.I)
_LEAST_POPS_RE = re.compile(_LEAST_RE + r"\bpops?\b", re.I)
_PLAYERS_RE = re.compile(r"\b([234])[ -]?players?\b", re.I)
_COOP_RE = re.compile(r"\bco-?op\b", re.I)


def _build_line(title: str, solution: pm.RequirementSolution) -> str:
    need = solution.inputs
    bits = []
    if need.pops:
        bits.append(
            f"**{need.pops:,}** pops (or ${need.pops // pm.INCOME_TO_POPS:,} income)",
        )
    if need.cash_spent:
        bits.append(f"**${need.cash_spent:,}** spent on the sacrificed towers")
    if need.tier5_count:
        extra = "extra tier 5" + ("s" if need.tier5_count > 1 else "")
        bits.append(f"**{need.tier5_count}** {extra}")
    if need.geraldo_totems:
        bits.append(f"**{need.geraldo_totems}** Geraldo totems")
    return f"• **{title}:** " + " + ".join(bits or ["just the three tier 5s"]) + "."


def any_paragon_line(degree: int) -> str:
    """What a degree takes when no paragon is named.

    The pops are the same for all of them and the cash scales with the paragon's own
    price, so one paragon stands in for the rest (the Dart one has its own tier 5 rule).
    """
    sample = pm.PARAGONS[1]
    price = pm.base_price(sample, "medium")
    lines = [
        f"**A Degree {degree} paragon** needs **{pm.threshold(degree):,} power**. The "
        "pops are the same for every paragon; the cash depends on its price. Any one "
        "of these gets there:",
    ]
    for title, strategy in (
        ("Balanced", pm.SolveStrategy.BALANCED),
        ("Least cash", pm.SolveStrategy.LEAST_CASH),
        ("Fewest pops", pm.SolveStrategy.LEAST_POPS),
    ):
        need = pm.solve_requirements(
            sample,
            degree,
            strategy,
            player_count=1,
            difficulty="medium",
        ).inputs
        bits = []
        if need.pops:
            bits.append(f"**{need.pops:,}** pops")
        if need.cash_spent:
            bits.append(
                # Rounded up: 3.90x instead of 3.902x would stop at degree 99.
                f"**{math.ceil(need.cash_spent / price * 100) / 100:.2f}x** the paragon's price in sacrifices "
                f"({sample.name}: ${need.cash_spent:,})",
            )
        lines.append(f"• **{title}:** {' + '.join(bits) or 'just the three tier 5s'}.")
    lines.append(
        "_(Solo, on top of the paragon itself and its three tier 5s. Geraldo totems, and "
        "extra tier 5s in co-op, lower both. Name a paragon for its own amounts.)_",
    )
    return "\n".join(lines)


def paragon_requirement_reply(text: str) -> str | None:
    """What a paragon needs for a named degree, from its power formula."""
    degree = degree_in_text(text.lower())
    if degree is None or not 1 <= degree <= pm.MAX_DEGREE:
        return None
    if not _REQUIREMENT_RE.search(text) and not _LEAST_POPS_RE.search(text):
        return None
    if _NOT_REQUIREMENT_RE.search(text):
        return None
    found = btd6_stats_service.resolve_paragon(text)
    paragon = pm.resolve_paragon(found or text)
    if paragon is None:
        return (
            any_paragon_line(degree)
            if re.search(r"\bparagons?\b", text, re.I)
            else None
        )
    match = _DIFFICULTY_RE.search(text)
    difficulty = match.group(1).lower() if match else "medium"
    if difficulty == "impop":
        difficulty = "impoppable"
    players_match = _PLAYERS_RE.search(text)
    players = int(players_match.group(1)) if players_match else 1
    if players == 1 and _COOP_RE.search(text):
        players = 2
    if _LEAST_POPS_RE.search(text):
        plans = [("Fewest pops", pm.SolveStrategy.LEAST_POPS)]
    elif _LEAST_CASH_RE.search(text):
        plans = [("Least cash", pm.SolveStrategy.LEAST_CASH)]
    else:
        plans = [
            ("Balanced", pm.SolveStrategy.BALANCED),
            ("Least cash", pm.SolveStrategy.LEAST_CASH),
            ("Fewest pops", pm.SolveStrategy.LEAST_POPS),
        ]
    lines = [
        f"**Degree {degree} {paragon.name}** ({paragon.tower}) needs "
        f"**{pm.threshold(degree):,} power**. Any one of these gets there:"
        if len(plans) > 1
        else f"**Degree {degree} {paragon.name}** ({paragon.tower}) needs "
        f"**{pm.threshold(degree):,} power**:",
    ]
    lines += [
        _build_line(
            title,
            pm.solve_requirements(
                paragon,
                degree,
                strategy,
                player_count=players,
                difficulty=difficulty,
            ),
        )
        for title, strategy in plans
    ]
    where = "solo" if players == 1 else f"{players}-player co-op"
    lines.append(
        f"_(On top of the paragon's own price of "
        f"${pm.base_price(paragon, difficulty):,} and the three tier 5s. "
        f"{difficulty.capitalize()}, {where}, formula of game version 58.)_",
    )
    return "\n".join(lines)


# --- how long a boss is on the track ------------------------------------------

_HOW_LONG_RE = re.compile(
    r"\bhow (?:long|many (?:seconds|minutes)|much time|fast)\b|\btime\b",
    re.I,
)
_CROSS_RE = re.compile(
    r"\b(?:end|exit|cross\w*|reach\w*|travel\w*|leak\w*|track|through|get to|takes?)\b",
    re.I,
)
_KILL_RE = re.compile(r"\b(?:kill|beat|defeat|pop|damage|dps)\b", re.I)
_TIER_RE = re.compile(r"\b(?:tier|t)\s*-?\s*([1-5])\b", re.I)


def _duration(seconds: float) -> str:
    whole = round(seconds)
    if whole < 60:
        return f"{whole} seconds"
    minutes, rest = divmod(whole, 60)
    text = f"{minutes} minute" + ("s" if minutes > 1 else "")
    return f"{text} {rest} seconds" if rest else text


def boss_crossing_reply(text: str) -> str | None:
    """How long a boss needs to cross a named map."""
    if not (_HOW_LONG_RE.search(text) and _CROSS_RE.search(text)):
        return None
    if _KILL_RE.search(text):
        return None
    boss = btd6_estimator_service.find_boss(text)
    track = btd6_estimator_service.find_map_track(text)
    if boss is None or track is None:
        return None
    elite = bool(re.search(r"\belite\b", text, re.I))
    rows = boss.elite_tiers if elite and boss.elite_tiers else boss.tiers
    match = _TIER_RE.search(text)
    wanted = {int(match.group(1))} if match else {1, 2, 3, 4, 5}
    map_name, red_seconds = track
    times = [
        (row["tier"], row["speed"], seconds)
        for row in rows
        if row.get("tier") in wanted
        and (
            seconds := btd6_estimator_service.crossing_seconds(
                red_seconds,
                row.get("speed"),
            )
        )
    ]
    if not times:
        return None
    kind = "Elite " if elite else ""
    if len(times) == 1:
        tier, speed, seconds = times[0]
        lines = [
            f"**{kind}{boss.canonical} Tier {tier}** needs about "
            f"**{_duration(seconds)}** to cross **{map_name}**.",
            f"• A red bloon takes {red_seconds:g} seconds there at speed "
            f"{btd6_estimator_service.RED_BLOON_SPEED:g}; this boss moves at {speed:g}.",
        ]
    else:
        lines = [f"**{kind}{boss.canonical} crossing {map_name}, without stops:**"]
        lines += [f"• Tier {tier}: about {_duration(sec)}" for tier, _s, sec in times]
    lines.append(
        "_(An estimate for the main track. Skulls and other pauses make it longer.)_",
    )
    return "\n".join(lines)


# --- dealing with DDTs --------------------------------------------------------

_DDT_RE = re.compile(r"\bddts?\b", re.I)
_DDT_COUNTER_RE = re.compile(
    r"\b(?:deal|dealing|handle|beat|kill|counter|stop|defend|pop|destroy|defeat|help)\b",
    re.I,
)
_NAMED_CODE_RE = re.compile(r"(?<!\d)[0-5]-?[0-5]-?[0-5](?!\d)")


def ddt_reply(text: str) -> str | None:
    """The rules for beating a DDT; never a list of towers.

    An automatic tower list was tried and taken back (PR 1492): the data does not
    say which towers can hurt MOAB-class, so it named towers that cannot.
    """
    if not (_DDT_RE.search(text) and _DDT_COUNTER_RE.search(text)):
        return None
    if _NAMED_CODE_RE.search(text) or _names_an_entity(text):
        return None
    return (
        "**DDTs are fast MOAB-class blimps with Camo, Lead and Black.** A tower "
        "needs all three of these at once:\n"
        "• **Camo detection**, or it can't target them.\n"
        "• **A damage type they don't resist:** Normal, Fire, Plasma, Acid or "
        "Glacier. Sharp, Shatter, Cold, Energy and Explosion do nothing.\n"
        "• **It must be able to hit MOAB-class.** Ice Monkey only can from "
        "Embrittlement (4-0-0), and Glue Gunner needs MOAB Glue (0-0-3).\n"
        "**Support that helps other towers:** Monkey Village 0-2-0 (Radar Scanner) "
        "gives towers around it camo detection, and 0-3-0 (Monkey Intelligence "
        "Bureau) lets them pop every bloon type. Alchemist 2-0-0 (Acidic Mixture "
        "Dip) lets nearby towers pop Lead.\n"
        "Ask about one tower, like “can a 0-2-5 ninja pop DDTs”, and I'll check it. "
        f"_(Game data {_version()}.)_"
    )


def _names_an_entity(text: str) -> bool:
    data = btd6_data_service.get_dataset()
    low = text.lower()
    for entry in (*data.towers, *data.heroes):
        for name in (entry.canonical, *entry.aliases):
            if len(name) >= 3 and re.search(rf"\b{re.escape(name.lower())}s?\b", low):
                return True
    return False


# --- one tower at one upgrade -------------------------------------------------

_CODE_RE = re.compile(r"(?<![\d-])([0-5])-?([0-5])-?([0-5])(?![\d-])")
_PRICE_RE = re.compile(
    r"\bcosts?\b|\bprices?\b|\bhow much (?:is|are|for|does it cost)\b|\bexpensive\b",
    re.I,
)
_PRICE_DEFER_RE = re.compile(
    r"\bcheap\w*\b|\bcompare\w*\b|\bvs\b|\bversus\b|\bmore\b|\bless\b|\bdiscount\w*\b"
    r"|\bsell\w*\b|\bparagons?\b|\bmk\b|\bknowledges?\b|\bxp\b|\bwith(?:out)?\b"
    r"|\bdamage\b|\bdps\b|\bincome\b|\bmake\b|\bearn\w*\b|\bbattles\b|\bshould\b"
    r"|\bbest\b|\bworth\b|\bhp\b|\bhealth\b|\bfrom\b|\bupgrade (?:a|my|to)\b",
    re.I,
)
_GLOBAL_RANGE = {
    "sniper_monkey": "can hit any Bloon on the map",
    "mortar_monkey": "can aim at any spot on the map",
    "dartling_gunner": "shoots across the whole map, toward your cursor or a locked spot",
    "monkey_ace": "flies over the map, so it is not tied to a range circle",
    "heli_pilot": "flies where you send it, so it is not tied to a range circle",
}
_RANGE_RE = re.compile(r"\brange\b", re.I)
_RANGE_DEFER_RE = re.compile(
    r"\bincreas\w*\b|\bbuff\w*\b|\bboost\w*\b|\bextra\b|\bmore\b|\bin range\b|\bbest\b"
    r"|\blongest\b|\bmost\b|\blargest\b|\bbiggest\b|\bparagons?\b|\bprice\b|\bvs\b",
    re.I,
)
_DPS_RE = re.compile(r"\bdps\b|\bdamage per second\b", re.I)


def _code_in(text: str) -> str | None:
    # "d100 ace" names a paragon degree, not a 1-0-0 ace.
    codes = {
        code
        for match in _CODE_RE.finditer(DEGREE_CUE_RE.sub(" ", text))
        if tier_codes.is_legal(code := "".join(match.groups()))
    }
    return codes.pop() if len(codes) == 1 else None


_PARAGON_PRICE_DEFER_RE = re.compile(
    _PRICE_DEFER_RE.pattern.replace(r"|\bparagons?\b", "") + r"|\bsacrific\w*\b",
    re.I,
)


_PARAGON_LIST_RE = re.compile(
    r"\b(?:cheapest|least expensive|most expensive|priciest)\b"
    r"|\b(?:costs?|prices?|how much)\b",
    re.I,
)
_PARAGON_LIST_DEFER_RE = re.compile(
    r"\bupgrades?\b|\btier\b|\bsacrific\w*\b|\bpops?\b|\bdps\b|\bdamage\b|\bincome\b"
    r"|\bbest\b|\bworth\b|\bcompare\w*\b|\bvs\b|\bversus\b|\bpower\b|\btotems?\b"
    r"|\bxp\b|\bunlock\w*\b|\bsell\w*\b|\bsold\b|\bdiscount\w*\b|\bearn\w*\b|\bmake\b",
    re.I,
)


def paragon_price_list_reply(text: str) -> str | None:
    """Every paragon with its price, cheapest first, when none is named."""
    if not re.search(r"\bparagons?\b", text, re.I) or not _PARAGON_LIST_RE.search(text):
        return None
    if _PARAGON_LIST_DEFER_RE.search(text) or degree_in_text(text) is not None:
        return None
    if pm.resolve_paragon(btd6_stats_service.resolve_paragon(text) or text):
        return None
    difficulty = _difficulty_in(text) or "medium"
    ranked = sorted(
        (pm.base_price(paragon, difficulty), paragon.name, paragon.tower)
        for paragon in pm.PARAGONS
    )
    cheap, dear = ranked[0], ranked[-1]
    lines = [
        f"Cheapest paragon: **{cheap[1]}** ({cheap[2]}), **${cheap[0]:,}**. "
        f"Most expensive: **{dear[1]}** ({dear[2]}), **${dear[0]:,}**.",
        *(f"• {name} ({tower}): ${price:,}" for price, name, tower in ranked),
        f"_({difficulty.capitalize()} prices, on top of the three tier 5s you need "
        "first.)_",
    ]
    return "\n".join(lines)


def paragon_price_reply(text: str) -> str | None:
    """What one named paragon costs, on all four difficulties."""
    if not re.search(r"\bparagon\b", text, re.I) or not _PRICE_RE.search(text):
        return None
    if _PARAGON_PRICE_DEFER_RE.search(text) or degree_in_text(text) is not None:
        return None
    paragon = pm.resolve_paragon(btd6_stats_service.resolve_paragon(text) or text)
    if paragon is None:
        return None
    prices = {
        name: f"**${pm.base_price(paragon, name):,}**"
        for name in ("easy", "medium", "hard", "impoppable")
    }
    return (
        f"The **{paragon.name}** ({paragon.tower} paragon) costs {prices['medium']} on "
        f"Medium.\nEasy {prices['easy']}, Hard {prices['hard']}, Impoppable "
        f"{prices['impoppable']}.\n_(On top of the three tier 5s you need first.)_"
    )


def tower_price_reply(text: str, tower: Any) -> str | None:
    """The full price of one tower at a named crosspath ("420 sniper cost")."""
    if not _PRICE_RE.search(text) or _PRICE_DEFER_RE.search(text):
        return None
    code = _code_in(text)
    if code is None or code == "000":
        return None
    match = _CODE_RE.search(text)
    quantity = quantity_before(text, match.start()) if match else None
    priced = btd6_data_service.crosspath_cost(tower.canonical, code)
    if not priced.get("found"):
        return None
    unit = priced["unit_costs_by_difficulty"]
    many = quantity if quantity and quantity > 1 else 1
    wanted = _difficulty_in(text)
    shown = wanted or "medium"
    names = " + ".join(priced["upgrade_names"])
    head = f"**{priced['code']} {tower.canonical}** ({names})"
    if many > 1:
        lines = [
            f"**{many}** × {head} cost **${unit[shown] * many:,}** on "
            f"{shown.capitalize()} (${unit[shown]:,} each).",
        ]
    else:
        lines = [f"{head} costs **${unit[shown]:,}** on {shown.capitalize()}."]
    others = [
        f"{name.capitalize()} ${cost * many:,}"
        for name, cost in unit.items()
        if name != shown
    ]
    lines.append("• " + " · ".join(others) + ".")
    lines.append(
        f"_(The whole tower with every upgrade, no discounts. Game data {_version()}.)_",
    )
    return "\n".join(lines)


def _difficulty_in(text: str) -> str | None:
    match = _DIFFICULTY_RE.search(text)
    if match is None:
        return None
    return difficulty_costs.normalize_difficulty(match.group(1).lower())


def tower_range_reply(text: str, tower: Any) -> str | None:
    """How far one tower reaches, with the towers that reach everywhere named so."""
    if not _RANGE_RE.search(text) or _RANGE_DEFER_RE.search(text):
        return None
    reach = _GLOBAL_RANGE.get(tower.id)
    if reach:
        return f"The **{tower.canonical}** {reach}.\n_(Game data {_version()}.)_"
    stats = btd6_stats_service.get_tower_stats(tower.id)
    code = _code_in(text) or "000"
    tier = stats.tier(code) if stats is not None else None
    if not tier or not tier.get("range"):
        return None
    base = stats.tier("000") if stats is not None else None
    line = (
        f"A **{tier_codes.format_code(code)} {tower.canonical}** has a range of "
        f"**{tier['range']:g}**."
    )
    if code != "000" and base and base.get("range"):
        line += f" Without upgrades it is {base['range']:g}."
    scale = (
        "" if tower.id == "dart_monkey" else f" A Dart Monkey has {_dart_range():g}."
    )
    return f"{line}{scale}\n_(In the game's own units. Game data {_version()}.)_"


def _dart_range() -> float:
    stats = btd6_stats_service.get_tower_stats("dart_monkey")
    tier = stats.tier("000") if stats is not None else None
    return float((tier or {}).get("range") or 32)


def _named_upgrade_code(text: str, tower_id: str) -> str | None:
    """The code of an upgrade named by its own name ("tack zone" is 0-0-5)."""
    upgrade = btd6_upgrade_service.resolve_upgrade(text).upgrade
    if upgrade is None or upgrade.tower_id != tower_id:
        return None
    return upgrade.code


def _shot_groups(tier: dict[str, Any]) -> list[tuple[int, dict[str, Any]]]:
    """The tier's shots with equal ones added together (quad darts are two pairs)."""
    groups: dict[tuple[Any, ...], tuple[int, dict[str, Any]]] = {}
    for attack in tier.get("attacks", []):
        for shot in attack.get("shots", []):
            bonus = shot.get("bonus") or {}
            key = (shot["damage"], shot["rate"], tuple(sorted(bonus.items())))
            count = groups[key][0] if key in groups else 0
            groups[key] = (count + shot["count"], shot)
    return list(groups.values())


def _dps_of(groups: list[tuple[int, dict[str, Any]]], tag: str | None = None) -> float:
    """Count x damage / seconds between shots, summed; ``tag`` adds that bonus."""
    return sum(
        count
        * (shot["damage"] + ((shot.get("bonus") or {}).get(tag, 0) if tag else 0))
        / shot["rate"]
        for count, shot in groups
    )


def _dps_text(value: float) -> str:
    return f"{value:,.0f}" if value >= 20 else f"{value:,.1f}"


def _maximum_dps_reply(name: str, tier: dict[str, Any], code: str) -> str | None:
    """The highest possible DPS on one Bloon, for a tier whose damage is all known."""
    groups = _shot_groups(tier) if tier.get("allDamageKnown") else []
    if not groups:
        return None
    lines = [
        f"A **{tier_codes.format_code(code)} {name}** does at most about "
        f"**{_dps_text(_dps_of(groups))} damage per second**. That is the theoretical "
        "maximum, when every projectile hits the same Bloon.",
    ]
    for count, shot in groups:
        plural = "s" if count > 1 else ""
        every = "second" if shot["rate"] == 1 else f"**{shot['rate']:g}** seconds"
        lines.append(
            f"• **{count}** projectile{plural} × **{shot['damage']:g}** damage, every "
            f"{every}",
        )
    for field_name, label in DAMAGE_MODIFIER_LABELS:
        tag = field_name.removeprefix("damageModifierFor")
        if any(tag in (shot.get("bonus") or {}) for _count, shot in groups):
            lines.append(
                f"• With its bonus damage against {label}: at most about "
                f"**{_dps_text(_dps_of(groups, tag))}**",
            )
    lines.append(
        "In a real game it is lower, because projectiles miss. Hitting several Bloons "
        f"at once, abilities and buffs are not counted. _(Game data {_version()}.)_",
    )
    return "\n".join(lines)


def tower_dps_reply(text: str, tower: Any) -> str | None:
    """The theoretical maximum DPS of one tower, or why there is no such figure.

    A sum is only given where the import could read every part of the damage
    (``allDamageKnown``). Burns, critical hits, minions and the like have no fixed
    amount per shot, so those towers keep their damage, pierce and speed.
    """
    if not _DPS_RE.search(text) or re.search(r"\bparagons?\b", text, re.I):
        return None
    if degree_in_text(text) is not None:  # a paragon's DPS, which has its own facts
        return None
    stats = btd6_stats_service.get_tower_stats(tower.id)
    named = _code_in(text) or _named_upgrade_code(text, tower.id)
    code = named or "000"
    tier = stats.tier(code) if stats is not None else None
    if tier:
        maximum = _maximum_dps_reply(tower.canonical, tier, code)
        if maximum is not None:
            return maximum
    if named is None:
        return (
            f"I can't give a DPS figure for the {tower.canonical}: part of its damage "
            "has no fixed amount per shot in my game data.\n"
            f"Ask about one upgrade, like “0-2-4 {tower.canonical.lower()} stats”, for "
            f"its damage, pierce and attack speed. _(Game data {_version()}.)_"
        )
    if not tier:
        return None
    normal = btd6_stats_service.normal_stats(tier)
    bits = []
    if normal.damage is not None:
        kind = f" ({normal.damage_type})" if normal.damage_type else ""
        bits.append(f"**{normal.damage}** damage{kind}")
    if normal.pierce is not None:
        bits.append(f"**{normal.pierce}** pierce")
    if normal.cooldown:
        bits.append(f"one attack every **{normal.cooldown:g}** seconds")
    if not bits:
        return None
    bits += [f"{special} damage" for special in normal.specials if special[0] == "+"]
    return (
        f"The main attack of a **{tier_codes.format_code(code)} {tower.canonical}**: "
        + ", ".join(bits)
        + ".\nThat is per projectile. The rest of its damage (like burning, critical "
        "hits, minions or extra attacks) has no fixed amount per shot in my game data, "
        f"so I won't guess a DPS total. _(Game data {_version()}.)_"
    )


# --- the most and least expensive upgrades ------------------------------------

_SUPERLATIVE_RE = re.compile(
    r"\b(most expensive|priciest|highest priced|cheapest|least expensive)\b[^?]*?"
    r"\b(?:(upgrade)s?|t([1-5])s?|tier[ -]?([1-5]|one|two|three|four|five)s?)\b",
    re.I,
)
_SUPERLATIVE_DEFER_RE = re.compile(
    r"\bparagons?\b|\bknowledges?\b|\bmk\b|\bheroe?s?\b|\bfor (?:chimps|round|r\d)"
    r"|\bdps\b|\bagainst\b|\bcamo\b|\blead\b|\bbeat\b|\bto win\b|\bvs\b|\bthan\b",
    re.I,
)
_TIER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def upgrade_price_ranking_reply(text: str, towers: list[Any]) -> str | None:
    """The most or least expensive upgrades, for the game or for one tower."""
    match = _SUPERLATIVE_RE.search(text)
    if match is None or _SUPERLATIVE_DEFER_RE.search(text) or len(towers) > 1:
        return None
    raw_tier = match.group(3) or match.group(4)
    if raw_tier is None:
        tier_match = re.search(r"\b(?:t|tier[ -]?)([1-5])\b", text, re.I)
        raw_tier = tier_match.group(1) if tier_match else None
    tier = None
    if raw_tier:
        tier = _TIER_WORDS.get(raw_tier.lower()) or int(raw_tier)
    cheap = match.group(1).lower() in {"cheapest", "least expensive"}
    rows = []
    for tower in towers or btd6_data_service.get_dataset().towers:
        for path, costs in (tower.upgrade_costs or {}).items():
            names = (tower.upgrade_paths or {}).get(path, ())
            for index, (name, cost) in enumerate(zip(names, costs, strict=False), 1):
                if cost and tier in (None, index):
                    rows.append((cost, name, tower.canonical, index))
    if not rows:
        return None
    rows.sort(key=lambda row: row[0], reverse=not cheap)
    where = f" of the {towers[0].canonical}" if towers else " in the game"
    what = f"tier {tier} upgrade" if tier else "upgrade"
    word = "cheapest" if cheap else "most expensive"
    cost, name, owner, index = rows[0]
    owner_text = "" if towers else f" ({owner})"
    lines = [
        f"The {word} {what}{where} is **{name}**{owner_text}: **${cost:,}** on Medium.",
        "• Next: "
        + ", ".join(
            f"{n}{'' if towers else f' ({o})'} ${c:,}" for c, n, o, _i in rows[1:4]
        )
        + ".",
        f"_(The upgrade alone, paragons not counted. Game data {_version()}.)_",
    ]
    return "\n".join(lines)


# --- one game mode --------------------------------------------------------------

_MODE_QUESTION_RE = re.compile(
    r"^\W*(?:hey |yo )?(?:what(?:'s|s| is| are| does)?|explain|how does|tell me about)\s+"
    r"(?:the )?(.+?)(?: mode| modifier)?(?: rules?| mean| work| do)?"
    r"(?: (?:in|on) (?:btd ?6|bloons))?\W*$",
    re.I,
)
# Everyday words that are also a short name for a mode.
_PLAIN_WORDS = frozenset(
    {"half", "magic", "military", "primary", "normal", "alternate", "practice"}
    | {"reverse", "reversed", "backwards", "standard", "std", "easy", "medium", "hard"},
)


def mode_reply(text: str) -> str | None:
    """What one game mode or modifier does ("what is half cash")."""
    match = _MODE_QUESTION_RE.match(re.sub(r"<@[!&]?\d+>", " ", text).strip())
    if match is None:
        return None
    wanted = match.group(1).strip().lower()
    says_mode = re.search(r"\bmode\b|\bmodifier\b", text, re.I)
    if wanted in _PLAIN_WORDS and not says_mode:
        return None
    for mode in btd6_data_service.get_dataset().modes:
        names = {mode.canonical.lower(), mode.id.replace("_", " ")}
        names |= {alias.lower() for alias in mode.aliases}
        names |= {name.removesuffix(" mode") for name in names}
        if wanted in names:
            return (
                f"**{mode.canonical}**: {mode.description}\n_(Game data {_version()}.)_"
            )
    return None


__all__ = [
    "alphabetical_reply",
    "boss_crossing_reply",
    "ddt_reply",
    "mode_reply",
    "paragon_requirement_reply",
    "tower_dps_reply",
    "tower_price_reply",
    "tower_range_reply",
    "upgrade_price_ranking_reply",
]
