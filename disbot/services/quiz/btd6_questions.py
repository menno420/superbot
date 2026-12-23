"""Bloons TD 6 questions, made from the bot's own game data.

Everything comes from the validated data set through its typed accessors
(:mod:`services.btd6_data_service`), so a new game version brings new questions
and new right answers. A question is made only when the data settles it:

* a name that gives its own answer away is skipped (Banana Plantation);
* a name that two towers share is skipped;
* a price comparison needs a clear gap between the prices.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable

from services import btd6_data_service as data
from services import btd6_stats_service as stats
from services.quiz.questions import EASY, HARD, MEDIUM, Question

TOPIC = "btd6"
_PATHS = {"top": "top", "mid": "middle", "bot": "bottom"}
_TIER_DIFFICULTY = {1: HARD, 2: HARD, 3: MEDIUM, 4: MEDIUM, 5: EASY}
_PRICE_GAP = 0.8  # a wrong answer costs at most this share of the right one
# Words that say nothing about which tower or hero is meant.
_COMMON_WORDS = frozenset({"monkey", "the", "of", "captain", "admiral"})
# The bloons every player meets in a normal game.
_CLASSIC_BLOONS = (
    "Black Bloon",
    "White Bloon",
    "Purple Bloon",
    "Lead Bloon",
    "Zebra Bloon",
    "Rainbow Bloon",
    "Ceramic Bloon",
    "MOAB",
    "BFB",
    "ZOMG",
    "DDT",
    "BAD",
)


def version() -> str:
    dataset = data.get_dataset()
    return f"{dataset.game_version}/{dataset.data_version}/{id(dataset)}"


def build() -> Iterable[Question]:
    """Every Bloons question for the current game version."""
    dataset = data.get_dataset()
    yield from _towers(dataset)
    yield from _paragons(dataset)
    yield from _prices(dataset)
    yield from _heroes(dataset)
    yield from _maps(dataset)
    yield from _bloons(dataset)
    yield from _descriptions(dataset)


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{3,}", text.casefold())) - _COMMON_WORDS


def _gives_away(clue: str, answer: str) -> bool:
    """Whether the clue contains a telling word of the answer (or its stem)."""
    return any(
        a[:5] == b[:5] or a in b or b in a for a in _words(clue) for b in _words(answer)
    )


def _article(name: str) -> str:
    return "an" if name[0] in "AEIOU" else "a"


def _towers(dataset: data.BTD6DataSet) -> Iterable[Question]:
    times_used = Counter(
        name.casefold()
        for tower in dataset.towers
        for names in tower.upgrade_paths.values()
        for name in names
    )
    for tower in dataset.towers:
        others = tuple(
            t.canonical
            for t in dataset.towers
            if t.id != tower.id and t.category == tower.category
        )
        yield Question(
            id=f"btd6:class:{tower.id}",
            topic=TOPIC,
            kind="class",
            difficulty=EASY,
            prompt=f"What kind of tower is the **{tower.canonical}**?",
            answer=tower.category.title(),
            wrong=tuple(
                c
                for c in ("Primary", "Military", "Magic", "Support")
                if c != tower.category.title()
            ),
        )
        for path, names in tower.upgrade_paths.items():
            for tier, name in enumerate(names, start=1):
                if (
                    not name
                    or times_used[name.casefold()] > 1
                    or _gives_away(name, tower.canonical)
                ):
                    continue
                yield Question(
                    id=f"btd6:upgrade:{tower.id}:{path}{tier}",
                    topic=TOPIC,
                    kind="upgrade",
                    difficulty=_TIER_DIFFICULTY[tier],
                    prompt=f"Which tower has the upgrade **{name}**?",
                    answer=tower.canonical,
                    wrong=others,
                    why=(
                        f"{name} is tier {tier} on the {_PATHS[path]} path of the "
                        f"{tower.canonical}."
                    ),
                    fact=f"upgrade:{tower.id}:{path}{tier}",
                )
            if len(names) < 5 or not names[4]:
                continue
            high_tiers = [
                other
                for each in tower.upgrade_paths.values()
                for other in each[3:5]
                if other and other != names[4]
            ]
            yield Question(
                id=f"btd6:top-tier:{tower.id}:{path}",
                topic=TOPIC,
                kind="tier 5",
                difficulty=MEDIUM,
                prompt=(
                    f"What is the tier 5 upgrade on the **{_PATHS[path]}** path of "
                    f"the **{tower.canonical}**?"
                ),
                answer=names[4],
                wrong=tuple(dict.fromkeys(high_tiers)),
                fact=f"upgrade:{tower.id}:{path}5",
            )


def _paragons(dataset: data.BTD6DataSet) -> Iterable[Question]:
    named: dict[str, str] = {}
    for tower in dataset.towers:
        entry = stats.get_tower_stats(tower.id)
        name = getattr(entry, "paragon_name", None)
        if name:
            named[tower.canonical] = name
    for tower_name, paragon in named.items():
        if _gives_away(paragon, tower_name):
            continue
        yield Question(
            id=f"btd6:paragon:{tower_name}",
            topic=TOPIC,
            kind="paragon",
            difficulty=MEDIUM,
            prompt=f"Which tower has the Paragon **{paragon}**?",
            answer=tower_name,
            wrong=tuple(t for t in named if t != tower_name),
        )


def _prices(dataset: data.BTD6DataSet) -> Iterable[Question]:
    top: list[tuple[str, int]] = []
    for tower in dataset.towers:
        for path, names in tower.upgrade_paths.items():
            costs = tower.upgrade_costs.get(path, ())
            if len(names) == len(costs) == 5 and names[4] and costs[4] > 0:
                top.append((names[4], costs[4]))
    for name, cost in top:
        cheaper = [n for n, c in top if c <= cost * _PRICE_GAP and n != name]
        if len(cheaper) < 6:
            continue
        yield Question(
            id=f"btd6:price:{name}",
            topic=TOPIC,
            kind="price",
            difficulty=HARD,
            prompt="Which of these tier 5 upgrades costs the most?",
            answer=name,
            wrong=tuple(dict.fromkeys(cheaper)),
            why=f"{name} costs ${cost:,} on Medium.",
        )


def _heroes(dataset: data.BTD6DataSet) -> Iterable[Question]:
    names = [hero.canonical for hero in dataset.heroes]
    times_used = Counter(
        ability.name.casefold() for hero in dataset.heroes for ability in hero.abilities
    )
    for hero in dataset.heroes:
        for ability in hero.abilities:
            if times_used[ability.name.casefold()] > 1 or _gives_away(
                ability.name,
                hero.canonical,
            ):
                continue
            name = re.sub(r"\s+ability$", "", ability.name, flags=re.IGNORECASE)
            yield Question(
                id=f"btd6:ability:{hero.id}:{ability.level}",
                topic=TOPIC,
                kind="hero",
                difficulty=EASY if ability.level >= 10 else MEDIUM,
                prompt=f"Which hero has the ability **{name}**?",
                answer=hero.canonical,
                wrong=tuple(n for n in names if n != hero.canonical),
                why=f"{hero.canonical} gets it at level {ability.level}.",
            )


def _maps(dataset: data.BTD6DataSet) -> Iterable[Question]:
    levels = tuple(dict.fromkeys(m.difficulty for m in dataset.maps))
    beginner = tuple(m.canonical for m in dataset.maps if m.difficulty == "Beginner")
    for each in dataset.maps:
        yield Question(
            id=f"btd6:map:{each.id}",
            topic=TOPIC,
            kind="map",
            difficulty=MEDIUM if each.difficulty in ("Beginner", "Expert") else HARD,
            prompt=f"What kind of map is **{each.canonical}**?",
            answer=each.difficulty,
            wrong=tuple(level for level in levels if level != each.difficulty),
            fact=f"map:{each.id}",
        )
        if each.difficulty == "Expert":
            yield Question(
                id=f"btd6:expert-map:{each.id}",
                topic=TOPIC,
                kind="map",
                difficulty=EASY,
                prompt="Which of these is an Expert map?",
                answer=each.canonical,
                wrong=beginner,
                why="The other three are Beginner maps.",
                fact=f"map:{each.id}",
            )


def _bloons(dataset: data.BTD6DataSet) -> Iterable[Question]:
    classic = [
        b for b in dataset.bloons if b.canonical in _CLASSIC_BLOONS and b.children
    ]
    contents = tuple(dict.fromkeys(b.children for b in classic))
    for bloon in classic:
        # From round 81 a Ceramic turns into something else.
        when = " (before round 81)" if bloon.canonical == "Ceramic Bloon" else ""
        yield Question(
            id=f"btd6:inside:{bloon.id}",
            topic=TOPIC,
            kind="bloon",
            difficulty=MEDIUM,
            prompt=(
                f"What comes out when you pop {_article(bloon.canonical)} "
                f"**{bloon.canonical}**{when}?"
            ),
            answer=bloon.children,
            wrong=tuple(c for c in contents if c != bloon.children),
        )


def _descriptions(dataset: data.BTD6DataSet) -> Iterable[Question]:
    bosses = [b for b in dataset.bosses if b.tagline]
    for boss in bosses:
        if not _gives_away(boss.tagline, boss.canonical):
            yield Question(
                id=f"btd6:boss:{boss.id}",
                topic=TOPIC,
                kind="boss",
                difficulty=MEDIUM,
                prompt=f"Which boss is announced like this?\n\n> {boss.tagline}",
                answer=boss.canonical,
                wrong=tuple(b.canonical for b in bosses if b.id != boss.id),
            )
    same_effect = Counter(relic.effect for relic in dataset.ct_relics)
    for relic in dataset.ct_relics:
        if same_effect[relic.effect] == 1 and not _gives_away(
            relic.effect,
            relic.canonical,
        ):
            yield Question(
                id=f"btd6:relic:{relic.id}",
                topic=TOPIC,
                kind="relic",
                difficulty=HARD,
                prompt=f"Which Contested Territory relic does this?\n\n> {relic.effect}",
                answer=relic.canonical,
                wrong=tuple(r.canonical for r in dataset.ct_relics if r.id != relic.id),
            )
