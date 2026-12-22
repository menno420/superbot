"""Pure readers that turn a player's raw BTD6 documents into page texts.

Every part of both documents is optional: new accounts lack sections, and one
document may be missing altogether. A number that is absent or nonsense
(Ninja Kiwi's boss damage overflows to negative) is left out, never shown as 0.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

Doc = dict[str, Any]
#: One block of a page: (heading, lines).
Section = tuple[str, list[str]]

_WORD_BREAK = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")

# (key in the public document, where it sits in the save, label)
_MODES: tuple[tuple[str, tuple[str, str], str], ...] = (
    ("Easy", ("Easy", "Standard"), "Easy"),
    ("PrimaryOnly", ("Easy", "PrimaryOnly"), "Primary Only"),
    ("Deflation", ("Easy", "Deflation"), "Deflation"),
    ("Medium", ("Medium", "Standard"), "Medium"),
    ("MilitaryOnly", ("Medium", "MilitaryOnly"), "Military Only"),
    ("Apopalypse", ("Medium", "Apopalypse"), "Apopalypse"),
    ("Reverse", ("Medium", "Reverse"), "Reverse"),
    ("Hard", ("Hard", "Standard"), "Hard"),
    ("MagicOnly", ("Hard", "MagicOnly"), "Magic Monkeys Only"),
    ("DoubleMoabHealth", ("Hard", "DoubleMoabHealth"), "Double HP MOABs"),
    ("HalfCash", ("Hard", "HalfCash"), "Half Cash"),
    (
        "AlternateBloonsRounds",
        ("Hard", "AlternateBloonsRounds"),
        "Alternate Bloons Rounds",
    ),
    ("Impoppable", ("Hard", "Impoppable"), "Impoppable"),
    ("Clicks", ("Hard", "Clicks"), "CHIMPS"),
)
_BLACK = "CHIMPS-BLACK"

_EVENT_MEDALS: tuple[tuple[str, str], ...] = (
    ("BlackDiamond", "Black Diamond"),
    ("RedDiamond", "Red Diamond"),
    ("BlueDiamond", "Diamond"),
    ("GoldDiamond", "Gold Diamond"),
    ("DoubleGold", "Double Gold"),
    ("GoldSilver", "Gold Silver"),
    ("DoubleSilver", "Double Silver"),
    ("Silver", "Silver"),
    ("Bronze", "Bronze"),
)


def pretty(name: str) -> str:
    """``MonkeyBuccaneer`` -> ``Monkey Buccaneer``; ``#`` and such stay as-is."""
    return _WORD_BREAK.sub(" ", name)


def as_map(value: Any) -> Doc:
    return value if isinstance(value, dict) else {}


def number(value: Any) -> int | None:
    """A non-negative whole number, or ``None`` when there is none."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        result = int(value)
    except (ValueError, OverflowError):
        return None
    return result if result >= 0 else None


def short(value: int) -> str:
    """Full digits up to ten million, then e.g. ``3.59 billion``."""
    for size, word in (
        (10**15, "quadrillion"),
        (10**12, "trillion"),
        (10**9, "billion"),
        (10**7, "million"),
    ):
        if value >= size:
            unit = 10**6 if word == "million" else size
            return f"{value / unit:,.2f} {word}"
    return f"{value:,}"


def _line(label: str, value: Any) -> list[str]:
    n = number(value)
    return [] if n is None else [f"{label}: **{short(n)}**"]


def _first(*values: Any) -> int | None:
    return next((n for n in map(number, values) if n is not None), None)


def _unlocked(value: Any) -> list[str]:
    return [k for k, on in as_map(value).items() if on]


def _count_line(label: str, value: Any) -> list[str]:
    """A count of unlocked things; silent when the save lacks the section."""
    return [f"{label}: **{len(_unlocked(value)):,}**"] if as_map(value) else []


def _top(value: Any, limit: int = 5) -> list[str]:
    rows = [(k, n) for k, v in as_map(value).items() if (n := number(v))]
    rows.sort(key=lambda row: (-row[1], row[0]))
    return [
        f"{i}. {pretty(name)}: **{short(n)}**"
        for i, (name, n) in enumerate(rows[:limit], 1)
    ]


def _sections(*sections: Section) -> list[Section]:
    return [section for section in sections if section[1]]


# --- pages ------------------------------------------------------------------


def rank_text(save: Doc, public: Doc) -> str | None:
    rank = _first(public.get("rank"), save.get("rank"))
    if rank is None:
        return None
    veteran = _first(public.get("veteranRank"), save.get("veteranRank"))
    return f"Level {rank}" + (f" · Veteran level {veteran}" if veteran else "")


def overview(save: Doc, public: Doc) -> list[Section]:
    play, pops = as_map(public.get("gameplay")), as_map(public.get("bloonsPopped"))
    claimed = save.get("achievementsClaimed")
    achievements = _first(
        public.get("achievements"),
        len(claimed) if isinstance(claimed, list) else None,
    )
    return _sections(
        (
            "🎮 Games",
            [
                *_line(
                    "Played", _first(play.get("gameCount"), save.get("gamesPlayed"))
                ),
                *_line("Won", play.get("gamesWon")),
                *_line(
                    "Highest round",
                    _first(play.get("highestRound"), save.get("highestSeenRound")),
                ),
                *_line("Highest CHIMPS round", play.get("highestRoundCHIMPS")),
                *_line("Achievements", achievements),
            ],
        ),
        (
            "💰 In the bank",
            [
                *_line("Monkey Money", save.get("monkeyMoney")),
                *_line("Trophies", save.get("trophies")),
                *_line(
                    "Trophies earned in total",
                    _first(
                        save.get("lifetimeTrophies"),
                        play.get("totalTrophiesEarned"),
                    ),
                ),
                *_line("Knowledge points to spend", save.get("knowledgePoints")),
            ],
        ),
        (
            "🎈 Popped",
            [
                *_line("Bloons", pops.get("bloonsPopped")),
                *_line("MOABs", pops.get("moabsPopped")),
                *_line("BFBs", pops.get("bfbsPopped")),
                *_line("ZOMGs", pops.get("zomgsPopped")),
                *_line("DDTs", pops.get("ddtsPopped")),
                *_line("BADs", pops.get("badsPopped")),
                *_line("Bosses", pops.get("bossesPopped")),
            ],
        ),
    )


def monkeys(save: Doc, public: Doc) -> list[Section]:
    stats, play = as_map(public.get("stats")), as_map(public.get("gameplay"))
    favourite = public.get("mostExperiencedMonkey")
    return _sections(
        ("🗼 Most placed monkeys", _top(public.get("towersPlaced"))),
        ("🦸 Most placed heroes", _top(public.get("heroesPlaced"))),
        ("🔮 Most bought paragons", _top(stats.get("paragonsPurchasedByName"))),
        ("⭐ Most experience", _top(save.get("towerXP"))),
        (
            "📈 Totals",
            [
                *(
                    [f"Most experienced monkey: **{pretty(favourite)}**"]
                    if isinstance(favourite, str) and favourite
                    else []
                ),
                *_line("Monkeys placed", play.get("monkeysPlaced")),
                *_line("Abilities used", play.get("abilitiesUsed")),
                *_line("Cash earned", play.get("cashEarned")),
            ],
        ),
    )


def medals_from_save(save: Doc, side: str) -> dict[str, int]:
    """Count medals per mode from the save (``side``: ``single`` or ``coop``)."""
    counts: dict[str, int] = {}
    for progress in as_map(save.get("mapProgress")).values():
        difficulty = as_map(as_map(progress).get("difficulty"))
        for key, (level, mode), _label in _MODES:
            result = as_map(as_map(as_map(difficulty.get(level)).get(side)).get(mode))
            if result.get("completed"):
                counts[key] = counts.get(key, 0) + 1
                if key == "Clicks" and result.get("completedWithoutLoadingSave"):
                    counts[_BLACK] = counts.get(_BLACK, 0) + 1
    return counts


def _medal_lines(counts: Doc) -> list[str]:
    lines = []
    for key, _path, label in _MODES:
        n = number(counts.get(key))
        if not n:
            continue
        black = number(counts.get(_BLACK)) if key == "Clicks" else None
        lines.append(f"{label}: **{n}**" + (f" (black: **{black}**)" if black else ""))
    return lines


def maps_without_chimps(save: Doc) -> list[str]:
    """Maps the player has touched but not beaten on CHIMPS, alone or co-op."""
    missing = []
    for name, progress in as_map(save.get("mapProgress")).items():
        hard = as_map(as_map(as_map(progress).get("difficulty")).get("Hard"))
        if not any(
            as_map(as_map(hard.get(side)).get("Clicks")).get("completed")
            for side in ("single", "coop")
        ):
            missing.append(pretty(name))
    return sorted(missing)


def maps(save: Doc, public: Doc) -> list[Section]:
    single = as_map(public.get("_medalsSinglePlayer")) or medals_from_save(
        save,
        "single",
    )
    coop = as_map(public.get("_medalsMultiplayer")) or medals_from_save(save, "coop")
    missing = maps_without_chimps(save)
    more = f" and {len(missing) - 10} more" if len(missing) > 10 else ""
    return _sections(
        ("🏅 Medals, solo", _medal_lines(single)),
        ("🤝 Medals, co-op", _medal_lines(coop)),
        (
            "🎯 Played, no CHIMPS medal yet",
            [", ".join(missing[:10]) + more] if missing else [],
        ),
    )


def _event_medals(value: Any) -> list[str]:
    counts = as_map(value)
    return [
        f"{label}: **{n}**"
        for key, label in _EVENT_MEDALS
        if (n := number(counts.get(key)))
    ]


def _badges(normal: Any, elite: Any) -> list[str]:
    normal, elite = as_map(normal), as_map(elite)
    lines = []
    for boss in dict.fromkeys([*normal, *elite]):
        n, e = number(normal.get(boss)) or 0, number(elite.get(boss)) or 0
        if n or e:
            lines.append(f"{pretty(boss)}: **{n}** normal, **{e}** elite")
    return lines


def events(save: Doc, public: Doc) -> list[Section]:
    play, stats = as_map(public.get("gameplay")), as_map(public.get("stats"))
    return _sections(
        (
            "👹 Bosses beaten",
            _badges(public.get("bossBadgesNormal"), public.get("bossBadgesElite")),
        ),
        ("🏆 Boss medals", _event_medals(public.get("_medalsBoss"))),
        ("🏆 Elite boss medals", _event_medals(public.get("_medalsBossElite"))),
        ("🏁 Race medals", _event_medals(public.get("_medalsRace"))),
        ("🗺️ CT medals, player", _event_medals(public.get("_medalsCTLocal"))),
        ("🗺️ CT medals, team", _event_medals(public.get("_medalsCTGlobal"))),
        (
            "📅 Taken part",
            [
                *_line("Races entered", save.get("totalRacesEntered")),
                *_line(
                    "Odysseys completed",
                    _first(
                        play.get("totalOdysseysCompleted"),
                        save.get("totalCompletedOdysseys"),
                    ),
                ),
                *_line("Odyssey stars", play.get("totalOdysseyStars")),
                *_line(
                    "Daily challenges completed",
                    save.get("totalDailyChallengesCompleted"),
                ),
                *_line("CT tiles captured", stats.get("ctCapturedTiles")),
            ],
        ),
    )


def _insta_counts(value: Any) -> tuple[int, int, list[int]]:
    """(total owned, different kinds, owned per tier 0-5)."""
    total, kinds, tiers = 0, 0, [0] * 6
    for owned in as_map(value).values():
        for build, count in as_map(owned).items():
            digits = [int(c) for c in str(build) if c.isdecimal()]
            n = number(count)
            if not n or not digits:
                continue
            total, kinds = total + n, kinds + 1
            tier = max(digits)
            if tier <= 5:
                tiers[tier] += n
    return total, kinds, tiers


def _quantities(rows: Iterable[Any]) -> int:
    return sum(number(as_map(row).get("quantity")) or 0 for row in rows)


def collection(save: Doc, _public: Doc) -> list[Section]:
    upgrades = _unlocked(save.get("acquiredUpgrades"))
    paragons = [u for u in upgrades if "Paragon" in u and u != "Sentry Paragon"]
    total, kinds, tiers = _insta_counts(save.get("instaTowers"))
    heroes = {
        k: v for k, v in as_map(save.get("unlockedHeroes")).items() if k != "Sheriff"
    }
    quests = save.get("quests")
    return _sections(
        (
            "🔓 Unlocked",
            [
                *_count_line("Monkeys", save.get("unlockedTowers")),
                *_count_line("Heroes", heroes),
                *_count_line("Hero skins", save.get("unlockedSkins")),
                *(
                    [
                        f"Upgrades: **{len(upgrades) - len(paragons)}**",
                        f"Paragons: **{len(paragons)}**",
                    ]
                    if upgrades
                    else []
                ),
                *_count_line("Monkey Knowledge", save.get("acquiredKnowledge")),
                *_count_line("Trophy Store items", save.get("trophyStoreItems")),
                *(
                    [
                        "Quests completed: "
                        f"**{sum(bool(as_map(q).get('complete')) for q in quests)}**",
                    ]
                    if isinstance(quests, list)
                    else []
                ),
            ],
        ),
        (
            "🐒 Insta Monkeys",
            [
                f"Owned: **{total:,}** ({kinds:,} different)",
                *(f"Tier {t}: **{n:,}**" for t, n in enumerate(tiers) if n),
            ]
            if total
            else [],
        ),
        (
            "⚡ Powers",
            [f"In stock: **{_quantities(as_map(save.get('powers')).values()):,}**"]
            if as_map(save.get("powers"))
            else [],
        ),
    )


__all__ = [
    "Section",
    "as_map",
    "collection",
    "events",
    "maps",
    "maps_without_chimps",
    "medals_from_save",
    "monkeys",
    "number",
    "overview",
    "pretty",
    "rank_text",
    "short",
]
