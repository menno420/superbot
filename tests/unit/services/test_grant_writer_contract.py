"""Disposable producer preflight. Trusted readers supply fresh evidence under lock."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from enum import Enum
from uuid import UUID

import pytest

from services.role_grant_policy import (
    Action, Delta, GrantRequest, Intent, Kind, Plan, Refusal, Snapshot, Source, Target, plan,
)

JOIN = datetime(2026, 12, 31, tzinfo=timezone.utc)
TARGET = Target(10, 20, JOIN, 30)
END = JOIN + timedelta(hours=1)
MENU = Source(Kind.MENU, "17")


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


def _preflight(original, current, *, authorized, held, now):
    """Rebuild current independently from resolved IDs, eligibility and permissions."""
    if not isinstance(original, Evidence) or not isinstance(current, Evidence):
        return None
    if authorized is not True or type(held) is not bool or original != current:
        return None
    for evidence in (original, current):
        for value in (evidence.actor_id, evidence.config_revision):
            if type(value) is not int or value < 1:
                return None
        if not isinstance(evidence.intent, Intent) or not isinstance(evidence.event, UUID) or not evidence.event.int:
            return None
    step = current.intent
    kind = step.source.kind
    required = ALLOWED[kind].get(step.action)
    if step.exclusive_exit and kind is not Kind.MENU:
        return None
    if kind is Kind.TIMER:
        if step.deadline is None:
            if step.action is not Action.RELEASE:
                return None
            required = HOLDER  # explicit early exit, never a sweep
        elif not isinstance(now, datetime) or now.utcoffset() is None or now < step.target.joined_at:
            return None
        elif step.deadline <= step.target.joined_at or (step.action is Action.RELEASE) != (now >= step.deadline):
            return None
    if required is None or current.authority is not required:
        return None
    if required is HOLDER and current.actor_id != step.target.member_id:
        return None
    return GrantRequest(current.event, (step,))


def _evidence(kind, action=Action.GRANT, *, authority=None):
    authority = authority or ALLOWED[kind][action]
    step = Intent(TARGET, UUID(int=1), 7, action, Source(kind, "18"),
                  deadline=END if kind is Kind.TIMER else None)
    return Evidence(UUID(int=2), step, 3, authority, 20 if authority is HOLDER else 99)


@pytest.mark.parametrize("kind", list(Kind))
def test_each_writer_needs_independent_evidence_even_if_role_is_present(kind):
    old = _evidence(kind)
    step = old.intent
    kwargs = dict(authorized=True, held=True, now=JOIN)
    for changed in (
        None, replace(old, event=UUID(int=3)), replace(old, config_revision=4),
        replace(old, actor_id=21),
        replace(old, intent=replace(step, enrollment=UUID(int=4))),
        replace(old, intent=replace(step, source=Source(kind, "19"))),
        replace(old, intent=replace(step, target=replace(TARGET, role_id=31))),
        replace(old, intent=replace(step, target=replace(
            TARGET, joined_at=JOIN + timedelta(microseconds=1)))),
    ):
        assert _preflight(old, changed, **kwargs) is None
    for bad in (False, None, 1):
        assert _preflight(old, old, authorized=bad, held=True, now=JOIN) is None

    request = _preflight(old, old, **kwargs)
    assert request == GrantRequest(old.event, (step,))
    grant = dict(target=step.target, expected_revision=step.expected_revision,
                 held=True, action=step.action, source=step.source)
    assert plan(Snapshot(TARGET, 7, frozenset()), **grant) is Refusal.REVIEW
    both = frozenset({MENU, step.source})
    assert plan(Snapshot(TARGET, 7, frozenset({MENU})), **grant) == Plan(
        both, False, Delta.KEEP
    )
    assert plan(Snapshot(TARGET, 8, both), target=TARGET, expected_revision=8,
                held=True, action=Action.RELEASE, source=MENU) == Plan(
        frozenset({step.source}), False, Delta.KEEP
    )


@pytest.mark.parametrize("kind", list(Kind))
@pytest.mark.parametrize("action", list(Action))
def test_no_implicit_authority_from_matching_evidence(kind, action):
    if action in (Action.REVOKE, Action.RESTORE) and kind is not Kind.STAFF:
        with pytest.raises(ValueError):
            _evidence(kind, action, authority=SYSTEM)
        return
    if kind is Kind.TIMER and action is Action.RECALCULATE:
        with pytest.raises(ValueError):
            _evidence(kind, action, authority=STAFF)
        return
    for authority in Authority:
        event = _evidence(kind, action, authority=authority)
        now = END if action is Action.RELEASE else JOIN
        result = _preflight(event, event, authorized=True, held=True, now=now)
        assert (result is not None) == (ALLOWED[kind].get(action) is authority)


def test_sweep_cannot_be_reinterpreted_as_early_exit():
    sweep = _evidence(Kind.TIMER, Action.RELEASE)
    early = replace(sweep, intent=replace(sweep.intent, deadline=None))
    owner = replace(early, authority=HOLDER, actor_id=20)
    args = dict(authorized=True, held=True, now=JOIN)
    assert _preflight(sweep, sweep, **args) is None
    assert _preflight(early, early, **args) is None
    assert _preflight(sweep, owner, **args) is None
    assert _preflight(owner, owner, **args) is not None


@pytest.mark.parametrize("kind,action", [
    (Kind.STAFF, Action.RESTORE), (Kind.STAFF, Action.REVOKE),
    (Kind.XP, Action.RECALCULATE), (Kind.TENURE, Action.RECALCULATE),
])
def test_automation_cannot_claim_staff_authority(kind, action):
    event = _evidence(kind, action, authority=SYSTEM)
    assert _preflight(event, event, authorized=True, held=True, now=JOIN) is None
