"""Fixed Bloons answers for questions the model kept getting wrong or refused.

Each builder returns a finished answer for one kind of question, or ``None``.
They came out of the AI review log (2026-12-23): an alphabetical list the guard
refused twice, a paragon requirement whose extra sum was wrong, a boss crossing
time nobody could work out, and the DDT question answered with towers that cannot
hurt a DDT. Pure data and arithmetic; no Discord, no network.
"""

from __future__ import annotations

import re

from services import btd6_data_service, btd6_estimator_service, btd6_stats_service
from utils.btd6 import paragon_math as pm
from utils.btd6.keywords import degree_in_text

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
    r"|\bwhat does it take\b|\b(?:least|minimum|min|fewest|lowest)\b",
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


def paragon_requirement_reply(text: str) -> str | None:
    """What a paragon needs for a named degree, from its power formula."""
    degree = degree_in_text(text.lower())
    if degree is None or not 1 <= degree <= pm.MAX_DEGREE:
        return None
    if not _REQUIREMENT_RE.search(text) and not _LEAST_POPS_RE.search(text):
        return None
    found = btd6_stats_service.resolve_paragon(text)
    paragon = pm.resolve_paragon(found or text)
    if paragon is None:
        return None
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


__all__ = [
    "alphabetical_reply",
    "boss_crossing_reply",
    "ddt_reply",
    "paragon_requirement_reply",
]
