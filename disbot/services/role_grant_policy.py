"""Pure Q-0293 decisions for role_grants_service, pending durable receipts.

These plans are not permission checks. Authorize the command, validate its
source and join, and reserve every affected target before applying any plan.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum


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
        if not isinstance(self.kind, Kind) or not self.key.strip():
            raise ValueError("A grant needs a known kind and stable key.")


@dataclass(frozen=True)
class Target:
    guild_id: int
    member_id: int
    joined_at: datetime
    role_id: int

    def __post_init__(self) -> None:
        if min(self.guild_id, self.member_id, self.role_id) <= 0:
            raise ValueError("Invalid grant target.")
        if self.joined_at.utcoffset() is None:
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
