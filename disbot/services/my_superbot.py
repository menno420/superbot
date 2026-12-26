"""What My SuperBot opens with: the member's own things in this server.

Everything here is read, never written, and only for the member it is about. Each part
is read on its own: one that fails is left out and the page still opens. ``options`` is
what this member may open here (:func:`services.member_menu.available`), so a game that
is off, or that they hid from their menus, is not mentioned.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable
from dataclasses import dataclass, field
from typing import TypeVar

import discord

from services import adventure_service, member_card_service, member_menu
from utils import db
from utils.cooldowns import check_cooldown
from utils.db.economy import last_claims
from utils.member_card import MemberFacts

logger = logging.getLogger("bot.services.my_superbot")

_T = TypeVar("_T")


@dataclass(frozen=True)
class Group:
    """A part of a collection, such as the fish near the shore."""

    name: str
    have: int
    total: int


@dataclass(frozen=True)
class Collection:
    game: str  # the key in ``options``
    emoji: str
    name: str
    have: int
    total: int
    groups: tuple[Group, ...] = ()
    #: What can be found now, by name.
    within_reach: tuple[str, ...] = ()
    best: str = ""


@dataclass(frozen=True)
class Home:
    about: MemberFacts | None = None
    adventures: list[adventure_service.Game] = field(default_factory=list)
    ready: list[str] = field(default_factory=list)
    collections: list[Collection] = field(default_factory=list)
    favourites: dict[str, str] = field(default_factory=dict)


async def or_none(part: Awaitable[_T], name: str) -> _T | None:
    """*part*, or nothing when it fails."""
    try:
        return await part
    except Exception:  # noqa: BLE001 — the page opens without this part
        logger.warning("my_superbot: %s left out", name, exc_info=True)
        return None


async def fish(member: int, guild: int) -> Collection:
    from services import fishing_workflow, game_xp_service
    from utils.fishing import venue
    from utils.fishing.fish import max_size_rank_for_level, species_for_venue

    log = await db.get_fishing_log(member, guild)
    records = await db.get_fishing_records(member, guild)
    xp = (await db.get_game_xp(member, guild)).get(game_xp_service.GAME_FISHING, 0)
    level = fishing_workflow.fishing_level_from_xp(xp)
    groups, reach, known = [], [], set()
    for place, label in (
        (venue.SHORE, "🏖️ Shore"),
        (venue.DEEPWATER, "⛵ Deep water"),
    ):
        kinds = species_for_venue(place)
        known |= {kind.name for kind in kinds}
        groups.append(
            Group(label, sum(1 for k in kinds if log.get(k.name)), len(kinds))
        )
        cap = max_size_rank_for_level(level, place)
        reach += [
            kind.name.title() + (" (deep water)" if place == venue.DEEPWATER else "")
            for kind in kinds
            if not log.get(kind.name) and kind.size_rank <= cap
        ]
    records = {name: kilo for name, kilo in records.items() if name in known}
    heaviest = max(records, key=lambda name: records[name], default="")
    return Collection(
        "game:fishing",
        "🎣",
        "Fish",
        sum(group.have for group in groups),
        sum(group.total for group in groups),
        tuple(groups),
        tuple(reach),
        f"{heaviest.title()}, {records[heaviest]:g} kg" if heaviest else "",
    )


async def creatures(member: int, guild: int) -> Collection:
    from utils.creatures import CREATURES, ELEMENTS

    log = await db.get_creature_collection(member, guild)
    groups = tuple(
        Group(
            element.capitalize(),
            sum(1 for c in CREATURES if c.element == element and log.get(c.name)),
            sum(1 for c in CREATURES if c.element == element),
        )
        for element in ELEMENTS
    )
    return Collection(
        "game:creature",
        "🐾",
        "Creatures",
        sum(group.have for group in groups),
        len(CREATURES),
        groups,
    )


async def _shown(
    member: int, guild: int, options: dict[str, str]
) -> tuple[member_menu.Choices, dict[str, str]]:
    """What they chose for their menus, and the options without what they hid."""
    saved = await or_none(member_menu.choices(member, guild), "choices")
    if saved is None:
        # What they hid is not known, so nothing is mentioned.
        return member_menu.Choices(), {}
    shown = {key: name for key, name in options.items() if key not in saved.hidden}
    if "hub:games" not in shown:  # hiding a menu hides what is behind it too
        shown = {k: n for k, n in shown.items() if not k.startswith("game:")}
    return saved, shown


async def collections(
    member: int, guild: int, options: dict[str, str]
) -> list[Collection]:
    """The collections this member may open here and did not hide, started or not."""
    _, shown = await _shown(member, guild, options)
    return await _collections(member, guild, shown)


async def _collections(
    member: int, guild: int, options: dict[str, str]
) -> list[Collection]:
    found = []
    for key, read in (("game:fishing", fish), ("game:creature", creatures)):
        if key in options:
            one = await or_none(read(member, guild), key)
            if one is not None:
                found.append(one)
    return found


async def _ready(member: int, guild: int) -> list[str]:
    """Coins to collect right now. Reading this never makes a wallet."""
    from services.economy_helpers import _DAILY_COOLDOWN, _WORK_COOLDOWN

    daily, worked = await last_claims(member, guild)
    found = []
    if not check_cooldown(daily, _DAILY_COOLDOWN)[0]:
        found.append("🎁 Your daily reward")
    if not check_cooldown(worked, _WORK_COOLDOWN)[0]:
        found.append("💼 Work")
    return found


async def gather(member: discord.Member, options: dict[str, str]) -> Home:
    guild = member.guild.id
    saved, shown = await _shown(member.id, guild, options)

    async def about() -> MemberFacts:
        return (await member_card_service.facts(member, member, private=True))[0]

    async def adventures() -> list[adventure_service.Game]:
        if "game:adventure" not in shown:
            return []
        return await adventure_service.mine(guild, member.id)

    async def ready_now() -> list[str]:
        return await _ready(member.id, guild) if "hub:economy" in shown else []

    facts, games, ready, found = await asyncio.gather(
        or_none(about(), "card"),
        or_none(adventures(), "adventures"),
        or_none(ready_now(), "coins"),
        _collections(member.id, guild, shown),
    )
    return Home(
        facts,
        games or [],
        ready or [],
        found,
        {key: shown[key] for key in saved.pins if key in shown},
    )


__all__ = [
    "Collection",
    "Group",
    "Home",
    "collections",
    "creatures",
    "fish",
    "gather",
    "or_none",
]
