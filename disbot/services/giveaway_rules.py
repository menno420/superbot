"""Who can enter a giveaway, and how many tickets each member has.

Pure rules, no database and no Discord calls: :class:`GiveawayRules` is what
staff chose for one giveaway, :class:`MemberFacts` what is true about a member
right now, and the functions say what is missing and how many tickets that
gives. ``services/giveaway_service.py`` reads the facts and draws.

Without rules everybody may enter and every entry has the same chance. With
extra tickets on, every entry starts with :data:`BASE_TICKETS`, so a member who
won lately can still have fewer than somebody new. Everybody who may win keeps
at least one ticket, and nobody gets more than the maximum.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import date, datetime, timedelta, timezone
from typing import Any

from services.rank_providers import RankProvider, get_provider, provider_names

BASE_TICKETS = 10
MIN_MAX_TICKETS = BASE_TICKETS
MAX_MAX_TICKETS = 100
DEFAULT_MAX_TICKETS = 50

MAX_ROLES = 10
MAX_ROLE_TICKETS = 5  # roles that give extra tickets
MAX_SCORE_NEEDS = 3
MAX_LEVEL = 500
MAX_XP = 100_000_000
MAX_DAYS = 3650
MAX_SCORE = 1_000_000_000
MAX_SCORE_DAYS = 365  # the scorebook keeps its days 400 days
MAX_EXTRA = 50
MAX_WIN_DAYS = 365
MONTH_DAYS = 30


@dataclass(frozen=True)
class ScoreNeed:
    """A minimum on one leaderboard category, counted from ``days`` before the
    giveaway started. The start of the period is fixed, so somebody who had
    enough when they entered still has enough at the draw.
    """

    board: str
    amount: int
    days: int = 0

    def since(self, started: datetime) -> date:
        return started.astimezone(timezone.utc).date() - timedelta(days=self.days)


@dataclass(frozen=True)
class GiveawayRules:
    """Everything staff can set for one giveaway besides prize and time."""

    # Who can enter
    roles: tuple[int, ...] = ()
    all_roles: bool = False  # every role instead of one of them
    excluded_roles: tuple[int, ...] = ()
    bypass_roles: tuple[int, ...] = ()
    min_level: int = 0
    min_xp: int = 0
    min_member_days: int = 0
    min_account_days: int = 0
    scores: tuple[ScoreNeed, ...] = ()
    # Extra tickets
    role_tickets: tuple[tuple[int, int], ...] = ()  # (role, extra)
    per_level: int = 0
    per_month: int = 0  # for every 30 days in the server
    per_loss: int = 0  # for every giveaway in a row without a win
    win_keep: int = 100  # percent of the tickets left after a recent win
    win_days: int = 30  # how long a win counts as recent
    max_tickets: int = DEFAULT_MAX_TICKETS

    @property
    def has_requirements(self) -> bool:
        return bool(
            self.roles
            or self.excluded_roles
            or self.min_level
            or self.min_xp
            or self.min_member_days
            or self.min_account_days
            or self.scores,
        )

    @property
    def has_chances(self) -> bool:
        return bool(
            self.role_tickets
            or self.per_level
            or self.per_month
            or self.per_loss
            or self.win_keep < 100,
        )

    @property
    def needs_level(self) -> bool:
        return bool(self.min_level or self.min_xp or self.per_level)

    @property
    def needs_history(self) -> bool:
        return bool(self.per_loss or self.win_keep < 100)

    def to_json(self) -> dict[str, Any]:
        """Only what differs from the default, so no rules is ``{}``."""
        default = asdict(NO_RULES)
        return {k: v for k, v in asdict(self).items() if v != default[k]}

    @classmethod
    def from_json(cls, raw: Mapping[str, Any] | None) -> GiveawayRules:
        """Read a stored row; a field this version does not know is left out."""
        if not raw:
            return NO_RULES
        known = {f.name for f in fields(cls)}
        values: dict[str, Any] = {k: v for k, v in raw.items() if k in known}
        for name in ("roles", "excluded_roles", "bypass_roles"):
            if name in values:
                values[name] = tuple(int(r) for r in values[name])
        if "scores" in values:
            values["scores"] = tuple(
                ScoreNeed(str(s["board"]), int(s["amount"]), int(s["days"]))
                for s in values["scores"]
            )
        if "role_tickets" in values:
            values["role_tickets"] = tuple(
                (int(role), int(extra)) for role, extra in values["role_tickets"]
            )
        return cls(**values)

    def only_roles(self, existing: Iterable[int]) -> GiveawayRules:
        """These rules without roles that are gone (for using them again)."""
        there = set(existing)
        return replace(
            self,
            roles=tuple(r for r in self.roles if r in there),
            excluded_roles=tuple(r for r in self.excluded_roles if r in there),
            bypass_roles=tuple(r for r in self.bypass_roles if r in there),
            role_tickets=tuple(rt for rt in self.role_tickets if rt[0] in there),
        )


NO_RULES = GiveawayRules()

# What "Fill in a good start" sets: loyalty counts, a win counts against you,
# and somebody new still has a fair chance (at most five times less).
SUGGESTED_CHANCES: dict[str, Any] = {
    "per_level": 1,
    "per_month": 1,
    "per_loss": 5,
    "win_keep": 50,
    "win_days": 30,
    "max_tickets": DEFAULT_MAX_TICKETS,
}


@dataclass(frozen=True)
class MemberFacts:
    """What the rules look at, for one member."""

    role_ids: frozenset[int] = frozenset()
    level: int = 0
    xp: int = 0
    member_days: int = 0
    account_days: int = 0
    scores: tuple[int, ...] = ()  # in the order of ``GiveawayRules.scores``
    losses: int = 0
    days_since_win: int | None = None


@dataclass(frozen=True)
class Check:
    """One requirement for one member."""

    ok: bool
    need: str
    have: str = ""


@dataclass(frozen=True)
class Tickets:
    """A member's tickets, with the sum in words."""

    total: int
    lines: tuple[str, ...] = field(default=())


def score_boards() -> list[RankProvider]:
    """The leaderboard categories that are counted per day."""
    found = (get_provider(name) for name in provider_names())
    return [p for p in found if p is not None and p.stat]


def _count(amount: int, one: str, many: str) -> str:
    return f"{amount:,} {one if amount == 1 else many}"


def _days(amount: int) -> str:
    return _count(amount, "day", "days")


def _mentions(role_ids: Iterable[int]) -> str:
    return ", ".join(f"<@&{r}>" for r in role_ids)


def _roles_need(rules: GiveawayRules) -> str:
    if len(rules.roles) == 1:
        return f"The role {_mentions(rules.roles)}"
    how = "All of these roles" if rules.all_roles else "One of these roles"
    return f"{how}: {_mentions(rules.roles)}"


def _score_amount(need: ScoreNeed, amount: int) -> str:
    provider = get_provider(need.board)
    return provider.amount(amount) if provider else f"{amount:,}"


def score_need_text(need: ScoreNeed, started: datetime) -> str:
    """For example ``Creature battles: 5 wins since 18 December``."""
    provider = get_provider(need.board)
    since = need.since(started)
    label = provider.select_label if provider else need.board
    return (
        f"{label}: {_score_amount(need, need.amount)} since {since.day} {since:%B %Y}"
    )


def checks(
    rules: GiveawayRules,
    facts: MemberFacts,
    started: datetime,
) -> list[Check]:
    """Every requirement with whether this member meets it."""
    found: list[Check] = []
    if rules.excluded_roles:
        hit = [r for r in rules.excluded_roles if r in facts.role_ids]
        found.append(
            Check(
                not hit,
                f"Not have the role {_mentions(hit)}"
                if hit
                else f"Not have {_mentions(rules.excluded_roles)}",
            ),
        )
    if rules.roles:
        held = [r in facts.role_ids for r in rules.roles]
        found.append(
            Check(all(held) if rules.all_roles else any(held), _roles_need(rules)),
        )
    if rules.min_level:
        found.append(
            Check(
                facts.level >= rules.min_level,
                f"Level {rules.min_level}",
                f"you are level {facts.level}",
            ),
        )
    if rules.min_xp:
        found.append(
            Check(
                facts.xp >= rules.min_xp,
                f"{rules.min_xp:,} XP",
                f"you have {facts.xp:,}",
            ),
        )
    if rules.min_member_days:
        found.append(
            Check(
                facts.member_days >= rules.min_member_days,
                f"{_days(rules.min_member_days)} in this server",
                f"you are here for {_days(facts.member_days)}",
            ),
        )
    if rules.min_account_days:
        found.append(
            Check(
                facts.account_days >= rules.min_account_days,
                f"A Discord account of at least {_days(rules.min_account_days)}",
                f"yours is {_days(facts.account_days)} old",
            ),
        )
    for need, have in zip(rules.scores, facts.scores, strict=True):
        found.append(
            Check(
                have >= need.amount,
                score_need_text(need, started),
                f"you have {_score_amount(need, have)}",
            ),
        )
    return found


def is_excluded(rules: GiveawayRules, facts: MemberFacts) -> bool:
    return any(r in facts.role_ids for r in rules.excluded_roles)


def is_bypassed(rules: GiveawayRules, facts: MemberFacts) -> bool:
    """Whether a role lets this member skip the requirements.

    An excluded role is stronger: it says "not this member", not "not yet".
    """
    return not is_excluded(rules, facts) and any(
        r in facts.role_ids for r in rules.bypass_roles
    )


def missing(
    rules: GiveawayRules,
    facts: MemberFacts,
    started: datetime,
) -> list[Check]:
    """What this member still needs; empty means they may enter and win."""
    if is_bypassed(rules, facts):
        return []
    return [c for c in checks(rules, facts, started) if not c.ok]


def _keep_text(percent: int) -> str:
    return {50: "half", 25: "a quarter", 10: "a tenth"}.get(percent, f"{percent}%")


def tickets(rules: GiveawayRules, facts: MemberFacts) -> Tickets:
    """How many tickets a member has, and why."""
    if not rules.has_chances:
        return Tickets(BASE_TICKETS)
    lines = [f"{BASE_TICKETS} that everybody starts with"]
    total = BASE_TICKETS

    def extra(amount: int, why: str) -> None:
        nonlocal total
        if amount > 0:
            total += amount
            lines.append(f"+{amount:,} {why}")

    for role_id, amount in rules.role_tickets:
        if role_id in facts.role_ids:
            extra(amount, f"for the role <@&{role_id}>")
    extra(rules.per_level * facts.level, f"for level {facts.level}")
    months = facts.member_days // MONTH_DAYS
    extra(
        rules.per_month * months,
        f"for {_days(months * MONTH_DAYS)} in this server",
    )
    extra(
        rules.per_loss * facts.losses,
        f"for {_count(facts.losses, 'giveaway', 'giveaways')} in a row without a win",
    )
    if total > rules.max_tickets:
        total = rules.max_tickets
        lines.append(f"The most anybody can have is {rules.max_tickets}")
    if (
        rules.win_keep < 100
        and facts.days_since_win is not None
        and facts.days_since_win < rules.win_days
    ):
        total = max(1, total * rules.win_keep // 100)
        lines.append(
            f"You won in the last {_days(rules.win_days)}, so "
            f"{_keep_text(rules.win_keep)} of them counts: {total}",
        )
    return Tickets(total, tuple(lines))


def requirement_lines(rules: GiveawayRules, started: datetime) -> list[str]:
    """Who can enter, for everybody to read."""
    lines = []
    if rules.roles:
        lines.append(_roles_need(rules))
    if rules.min_level:
        lines.append(f"Level {rules.min_level} or higher")
    if rules.min_xp:
        lines.append(f"At least {rules.min_xp:,} XP")
    if rules.min_member_days:
        lines.append(f"At least {_days(rules.min_member_days)} in this server")
    if rules.min_account_days:
        lines.append(
            f"A Discord account of at least {_days(rules.min_account_days)}",
        )
    lines += [score_need_text(need, started) for need in rules.scores]
    if rules.excluded_roles:
        lines.append(f"Not for {_mentions(rules.excluded_roles)}")
    if rules.bypass_roles and rules.has_requirements:
        lines.append(
            f"{_mentions(rules.bypass_roles)} can enter without the rest",
        )
    return lines


def chance_lines(rules: GiveawayRules) -> list[str]:
    """How tickets work here, for everybody to read; empty is equal chances."""
    if not rules.has_chances:
        return []
    lines = [f"Everybody starts with {BASE_TICKETS} tickets"]
    lines += [f"+{extra} for <@&{role}>" for role, extra in rules.role_tickets]
    if rules.per_level:
        lines.append(f"+{rules.per_level} for every level")
    if rules.per_month:
        lines.append(f"+{rules.per_month} for every {MONTH_DAYS} days in this server")
    if rules.per_loss:
        lines.append(f"+{rules.per_loss} for every giveaway in a row without a win")
    if rules.win_keep < 100:
        lines.append(
            f"A win in the last {_days(rules.win_days)}: "
            f"{_keep_text(rules.win_keep)} of your tickets",
        )
    lines.append(f"Never more than {rules.max_tickets}")
    return lines


__all__ = [
    "BASE_TICKETS",
    "NO_RULES",
    "SUGGESTED_CHANCES",
    "Check",
    "GiveawayRules",
    "MemberFacts",
    "ScoreNeed",
    "Tickets",
    "chance_lines",
    "checks",
    "is_bypassed",
    "is_excluded",
    "missing",
    "requirement_lines",
    "score_boards",
    "score_need_text",
    "tickets",
]
