"""One look at a server: what is saved, what works, and what needs somebody.

Reads only, and decides nothing itself: the checklist is
:mod:`services.setup_essentials`, whether a feature works is
:func:`services.setup_review.limitation`, and permissions are
:func:`services.setup_capabilities.assess`. Saved, working and permitted are
separate counts; they are never one score.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from services import setup_essentials, setup_review
from services.setup_capabilities import Action, Status, assess
from utils.ux_patterns.states import State

if TYPE_CHECKING:
    import discord

logger = logging.getLogger("bot.services.server_check")

SPAM = "automod"

#: Where each one is changed; the same places Help and Settings open.
_WHERE = {
    "welcome": "settings:welcome",
    "moderation": "settings:moderation",
    SPAM: "settings:automod",
    "logging": "settings:logging",
    "xp": "config:xp",
    "ticket": "config:help_desk",
}


@dataclass(frozen=True)
class Item:
    key: str
    label: str
    state: State
    note: str = ""
    #: Discord permissions that would solve it; no setting can.
    missing: tuple[str, ...] = ()

    @property
    def destination(self) -> str:
        return _WHERE[self.key]


@dataclass
class Group:
    """The text channels of one category."""

    name: str
    works: list[str] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.works) + len(self.blocked)


@dataclass(frozen=True)
class Coverage:
    """Where SuperBot may remove messages. Text channels only."""

    works: int = 0
    blocked: int = 0
    unknown: int = 0
    exempt: int = 0
    #: Only channels the reader can see.
    groups: tuple[Group, ...] = ()
    #: Counted above, but not visible to the reader.
    hidden: int = 0
    #: The permissions that are missing somewhere, most common first.
    missing: tuple[str, ...] = ()

    @property
    def total(self) -> int:
        return self.works + self.blocked


@dataclass(frozen=True)
class ServerCheck:
    items: tuple[Item, ...]
    #: ``None`` while the spam filter is off or has no rules.
    coverage: Coverage | None = None

    @property
    def saved(self) -> list[Item]:
        return [i for i in self.items if i.state is not State.OFF]

    @property
    def working(self) -> list[Item]:
        return [i for i in self.items if i.state is State.WORKING]

    @property
    def attention(self) -> list[Item]:
        order = (State.BLOCKED, State.PARTLY, State.NEEDS_YOU, State.UNKNOWN)
        found = [i for i in self.items if i.state in order]
        return sorted(found, key=lambda i: order.index(i.state))


def coverage(
    guild: discord.Guild,
    exempt: frozenset[int],
    viewer: discord.Member | None,
) -> Coverage:
    """Check every text channel; name only the ones *viewer* can see."""
    works = blocked = unknown = skipped = hidden = 0
    groups: dict[str, Group] = {}
    missing: dict[str, int] = {}
    for channel in guild.text_channels:
        if channel.id in exempt:
            skipped += 1
            continue
        check = assess(Action.CLEANUP, guild, channel=channel)
        if check.status is Status.UNKNOWN:
            unknown += 1
            continue
        works += check.available
        blocked += not check.available
        for name in check.missing:
            missing[name] = missing.get(name, 0) + 1
        if viewer is None or not channel.permissions_for(viewer).view_channel:
            hidden += 1
            continue
        category = getattr(channel, "category", None)
        name = category.name if category is not None else "No category"
        group = groups.setdefault(name, Group(name))
        (group.works if check.available else group.blocked).append(channel.mention)
    return Coverage(
        works=works,
        blocked=blocked,
        unknown=unknown,
        exempt=skipped,
        groups=tuple(sorted(groups.values(), key=lambda g: -g.total)),
        hidden=hidden,
        missing=tuple(sorted(missing, key=lambda n: -missing[n])),
    )


async def _spam(
    guild: discord.Guild, label: str, viewer: discord.Member | None
) -> tuple[Item, Coverage | None]:
    from services import message_filters
    from services.automod_config import load_policy

    policy = await load_policy(guild.id)
    if not policy.enabled:
        return Item(SPAM, label, State.OFF), None
    idle = await message_filters.idle_channels(guild, policy)
    if not policy.any_rule_enabled and len(idle) == len(guild.text_channels):
        note = "It is on, but no rule is chosen, so it removes nothing."
        return Item(SPAM, label, State.NEEDS_YOU, note), None
    found = coverage(guild, idle, viewer)
    if not found.total:
        if found.unknown:
            return Item(SPAM, label, State.UNKNOWN, "I could not check it now."), found
        return Item(SPAM, label, State.OFF, "Every channel is left out."), found
    if not found.blocked:
        return Item(SPAM, label, State.WORKING), found
    where = f"{found.works} of {found.total} channels"
    if not found.works:
        note = f"It is on, but works in {where}."
        return Item(SPAM, label, State.BLOCKED, note), found
    return Item(SPAM, label, State.PARTLY, f"It is on, but works in {where}."), found


def _or(words: list[str]) -> str:
    """``time out, kick or ban``."""
    return " or ".join(filter(None, [", ".join(words[:-1]), words[-1]]))


def _moderation(guild: discord.Guild, label: str) -> Item:
    checks = {
        "time out": Action.TIMEOUT,
        "kick": Action.KICK,
        "ban": Action.BAN,
    }
    results = {word: assess(action, guild) for word, action in checks.items()}
    if any(check.status is Status.UNKNOWN for check in results.values()):
        return Item("moderation", label, State.UNKNOWN, "I could not check it now.")
    cannot = [word for word, check in results.items() if not check.available]
    if not cannot:
        return Item("moderation", label, State.WORKING)
    state = State.PARTLY if len(cannot) < len(checks) else State.BLOCKED
    return Item(
        "moderation",
        label,
        state,
        f"I am not allowed to {_or(cannot)} members in this server.",
        tuple(dict.fromkeys(p for check in results.values() for p in check.missing)),
    )


async def _item(guild: discord.Guild, key: str, label: str) -> Item:
    if key == "moderation":
        return _moderation(guild, label)
    if key in ("welcome", "logging", "ticket"):
        note = await setup_review.limitation(key, guild)
        return Item(key, label, State.NEEDS_YOU if note else State.WORKING, note)
    return Item(key, label, State.WORKING)


async def collect(
    guild: discord.Guild, viewer: discord.Member | None = None
) -> ServerCheck:
    """Check now, from Discord's current permissions. Never raises."""
    status = await setup_essentials.collect(guild.id)
    items: list[Item] = []
    found: Coverage | None = None
    for essential in status.items:
        key, label = essential.key, essential.label
        if not essential.done:
            items.append(Item(key, label, State.OFF))
            continue
        try:
            if key == SPAM:
                item, found = await _spam(guild, label, viewer)
            else:
                item = await _item(guild, key, label)
        except Exception:
            logger.exception("server_check: %s failed (guild=%s)", key, guild.id)
            item = Item(key, label, State.UNKNOWN, "I could not check it now.")
        items.append(item)
    return ServerCheck(tuple(items), found)


__all__ = ["SPAM", "Coverage", "Group", "Item", "ServerCheck", "collect", "coverage"]
