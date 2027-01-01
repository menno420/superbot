"""Pure Q-0293 decisions for role_grants_service, pending durable receipts.

These plans are not permission checks. Authorize the command, validate its
source and join, and reserve every affected target before applying any plan.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from uuid import UUID


class Kind(Enum):
    MENU = "menu"
    REACTION = "reaction"
    TIMER = "timer"
    XP = "xp"
    TENURE = "tenure"
    STAFF = "staff"
    WELCOME = "welcome"
    ADVENTURE = "adventure"
    RULE = "rule"


@dataclass(frozen=True)
class Source:
    kind: Kind
    key: str

    def __post_init__(self) -> None:
        if (
            not isinstance(self.kind, Kind)
            or not isinstance(self.key, str)
            or not self.key.strip()
            or len(self.key) > 160
            or "\x00" in self.key
        ):
            raise ValueError("A grant needs a known kind and stable key.")


@dataclass(frozen=True)
class Target:
    guild_id: int
    member_id: int
    joined_at: datetime
    role_id: int

    def __post_init__(self) -> None:
        ids = (self.guild_id, self.member_id, self.role_id)
        if any(type(value) is not int or not 0 < value < 2**63 for value in ids):
            raise ValueError("Invalid grant target.")
        if (
            not isinstance(self.joined_at, datetime)
            or self.joined_at.utcoffset() is None
        ):
            raise ValueError("An exact membership instant is required.")
        object.__setattr__(self, "joined_at", self.joined_at.astimezone(timezone.utc))


@dataclass(frozen=True)
class Snapshot:
    target: Target
    revision: int
    sources: frozenset[Source]
    revoked: bool = False
    pending: bool = False


class Action(Enum):
    GRANT = "grant"
    RELEASE = "release"
    RECALCULATE = "recalculate"
    REVOKE = "revoke"
    RESTORE = "restore"


@dataclass(frozen=True)
class Intent:
    """One immutable producer instruction. Live Discord observations stay outside."""

    target: Target
    enrollment: UUID
    expected_revision: int
    action: Action
    source: Source
    exclusive_exit: bool = False
    deadline: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.enrollment, UUID) or not self.enrollment.int:
            raise ValueError("Missing membership generation.")
        if not isinstance(self.target, Target) or not isinstance(self.source, Source):
            raise ValueError("Invalid source or target.")
        if not isinstance(self.action, Action) or type(self.exclusive_exit) is not bool:
            raise ValueError("Invalid instruction.")
        if type(self.expected_revision) is not int or not (
            0 <= self.expected_revision < 2**63 - 1
        ):
            raise ValueError("Invalid or exhausted revision.")
        if self.action in (Action.REVOKE, Action.RESTORE):
            if self.source.kind is not Kind.STAFF:
                raise ValueError("Staff intervention requires a staff source.")
        if self.exclusive_exit and self.action is not Action.RELEASE:
            raise ValueError("An exclusive exit must release its own source.")
        timer = self.source.kind is Kind.TIMER
        if timer and self.action is Action.GRANT and self.deadline is None:
            raise ValueError("A timer needs an expiry.")
        if self.deadline is not None:
            if not timer or self.action not in (Action.GRANT, Action.RELEASE):
                raise ValueError("Unexpected timer evidence.")
            if (
                not isinstance(self.deadline, datetime)
                or self.deadline.utcoffset() is None
            ):
                raise ValueError("A timer needs an exact instant.")
            object.__setattr__(self, "deadline", self.deadline.astimezone(timezone.utc))


@dataclass(frozen=True)
class GrantRequest:
    """Canonical manifest. Reuse the producer event ID across retries and sealing."""

    event_id: UUID
    intents: tuple[Intent, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.event_id, UUID) or not self.event_id.int:
            raise ValueError("Missing event identity.")
        if type(self.intents) is not tuple or not 1 <= len(self.intents) <= 25:
            raise ValueError("Expected one to 25 immutable intents.")
        if any(not isinstance(i, Intent) for i in self.intents):
            raise ValueError("Invalid intent.")
        members = {
            (i.target.guild_id, i.target.member_id, i.target.joined_at, i.enrollment)
            for i in self.intents
        }
        if len(members) != 1 or len(set(self.role_ids)) != len(self.intents):
            raise ValueError("Expected distinct roles within one enrollment.")
        ordered = tuple(sorted(self.intents, key=lambda i: i.target.role_id))
        object.__setattr__(self, "intents", ordered)

    @property
    def role_ids(self) -> tuple[int, ...]:
        return tuple(i.target.role_id for i in self.intents)


class Refusal(Enum):
    STALE = "stale"
    PENDING = "pending"
    REVIEW = "review"
    REVOKED = "revoked"
    PROTECTED = "protected"
    INVALID = "invalid"
    EXCLUSIVE = "exclusive"


class Delta(Enum):
    ADD = "add"
    REMOVE = "remove"
    KEEP = "keep"


@dataclass(frozen=True)
class Plan:
    sources: frozenset[Source]
    revoked: bool
    discord: Delta


def _change(
    state: Snapshot, action: Action, source: Source
) -> frozenset[Source] | Refusal:
    if action is Action.RESTORE:
        if source.kind is not Kind.STAFF:
            return Refusal.INVALID
        return state.sources | {source}
    if state.revoked:
        return Refusal.REVOKED
    if action is Action.GRANT:
        return state.sources | {source}
    earned = source.kind in (Kind.XP, Kind.TENURE)
    if action is Action.RELEASE and earned:
        return Refusal.PROTECTED
    if action is Action.RELEASE or (action is Action.RECALCULATE and earned):
        return state.sources - {source}
    return Refusal.INVALID


def plan(
    state: Snapshot,
    *,
    target: Target,
    expected_revision: int,
    held: bool,
    action: Action,
    source: Source | None = None,
    exclusive_exit: bool = False,
) -> Plan | Refusal:
    """Plan a single authorized change against fresh membership evidence.

    An exclusive exit must leave this role absent. Preflight every sibling
    before applying the first change. A refusal invalidates the entire batch.
    """
    if state.target != target or state.revision != expected_revision:
        return Refusal.STALE
    if state.pending:
        return Refusal.PENDING
    if action is Action.REVOKE:
        return Plan(frozenset(), True, Delta.REMOVE if held else Delta.KEEP)
    if held != bool(state.sources) or (state.revoked and state.sources):
        return Refusal.REVIEW
    after = _change(state, action, source) if source else Refusal.INVALID
    return _result(after, held, exclusive_exit)


def _result(
    after: frozenset[Source] | Refusal, held: bool, exclusive_exit: bool
) -> Plan | Refusal:
    if isinstance(after, Refusal):
        return after
    if exclusive_exit and after:
        return Refusal.EXCLUSIVE
    return Plan(after, False, _delta(held, bool(after)))


def _delta(held: bool, wanted: bool) -> Delta:
    if held == wanted:
        return Delta.KEEP
    return Delta.ADD if wanted else Delta.REMOVE


class Authority(Enum):
    HOLDER = "holder"
    STAFF = "staff"
    SYSTEM = "system"


@dataclass(frozen=True)
class Evidence:
    event: UUID
    intent: Intent
    config_revision: int
    authority: Authority
    actor_id: int


HOLDER, STAFF, SYSTEM = Authority.HOLDER, Authority.STAFF, Authority.SYSTEM
# Absence means deny. Retirement of permanent entitlements needs separate review.
ALLOWED = {
    Kind.MENU: {Action.GRANT: HOLDER, Action.RELEASE: HOLDER},
    Kind.REACTION: {Action.GRANT: HOLDER, Action.RELEASE: HOLDER},
    Kind.TIMER: {Action.GRANT: STAFF, Action.RELEASE: SYSTEM},
    Kind.XP: {Action.GRANT: SYSTEM, Action.RECALCULATE: STAFF},
    Kind.TENURE: {Action.GRANT: SYSTEM, Action.RECALCULATE: STAFF},
    Kind.STAFF: {Action.GRANT: STAFF, Action.REVOKE: STAFF, Action.RESTORE: STAFF},
    Kind.WELCOME: {Action.GRANT: SYSTEM},
    Kind.ADVENTURE: {Action.GRANT: SYSTEM},
    Kind.RULE: {Action.GRANT: SYSTEM, Action.RELEASE: SYSTEM},
}


def preflight(
    original: Evidence,
    current: Evidence,
    *,
    authorized: bool,
    held: bool,
    now: datetime,
) -> GrantRequest | None:
    """Compare sealed producer identity to independently refreshed permission and state."""
    if not isinstance(original, Evidence) or not isinstance(current, Evidence):
        return None
    if authorized is not True or type(held) is not bool or original != current:
        return None
    if not _valid_evidence(original) or not _valid_evidence(current):
        return None
    step = current.intent
    if step.exclusive_exit and step.source.kind is not Kind.MENU:
        return None
    if current.authority is not _required(step, now):
        return None
    if current.authority is HOLDER and current.actor_id != step.target.member_id:
        return None
    return GrantRequest(current.event, (step,))


def _valid_evidence(item: Evidence) -> bool:
    return (
        isinstance(item.intent, Intent)
        and isinstance(item.event, UUID)
        and bool(item.event.int)
        and isinstance(item.authority, Authority)
        and all(
            type(value) is int and 0 < value < 2**63
            for value in (item.actor_id, item.config_revision)
        )
    )


def _required(step: Intent, now: datetime) -> Authority | None:
    kind = step.source.kind
    if kind is Kind.TIMER:
        if step.deadline is None:
            return HOLDER if step.action is Action.RELEASE else None
        if (
            not isinstance(now, datetime)
            or now.utcoffset() is None
            or now < step.target.joined_at
        ):
            return None
        if step.deadline <= step.target.joined_at or (
            step.action is Action.RELEASE
        ) != (now >= step.deadline):
            return None
    return ALLOWED[kind].get(step.action)


def menu_changes(
    source: Source,
    options: tuple[Snapshot, ...],
    chosen: frozenset[int],
    *,
    exclusive: bool,
    held: frozenset[int],
) -> tuple[tuple[Snapshot, Action], ...] | Refusal:
    """Compare this menu's recorded choices, never the Discord role list."""
    if source.kind is not Kind.MENU or not options or type(exclusive) is not bool:
        return Refusal.INVALID
    ids = {state.target.role_id for state in options}
    members = {
        (s.target.guild_id, s.target.member_id, s.target.joined_at) for s in options
    }
    if len(members) != 1 or len(ids) != len(options) or not chosen <= ids:
        return Refusal.INVALID
    if any(type(rid) is not int for rid in chosen) or (exclusive and len(chosen) > 1):
        return Refusal.INVALID
    if any(state.pending for state in options):
        return Refusal.PENDING
    if type(held) is not frozenset or any(type(rid) is not int for rid in held):
        return Refusal.INVALID
    if any((s.target.role_id in held) != bool(s.sources) for s in options):
        return Refusal.REVIEW
    changes = []
    for state in options:
        selected = state.target.role_id in chosen
        if exclusive and not selected and state.sources - {source}:
            return Refusal.EXCLUSIVE
        if selected != (source in state.sources):
            changes.append((state, Action.GRANT if selected else Action.RELEASE))
    return tuple(changes)
