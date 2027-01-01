"""Producer preflight. Trusted readers supply fresh evidence under lock."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest

from services.role_grant_policy import (
    ALLOWED, HOLDER, STAFF, SYSTEM, Authority, Evidence, menu_changes, preflight as _preflight,
    Action, Delta, GrantRequest, Intent, Kind, Plan, Refusal, Snapshot, Source, Target, plan,
)

JOIN = datetime(2026, 12, 31, tzinfo=timezone.utc)
TARGET = Target(10, 20, JOIN, 30)
END = JOIN + timedelta(hours=1)
MENU = Source(Kind.MENU, "17")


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


def test_second_menu_selects_by_source_and_never_adopts_an_unknown_role():
    second = Source(Kind.MENU, "222")
    state = Snapshot(TARGET, 7, frozenset({MENU}))
    assert menu_changes(second, (state,), frozenset({30}), exclusive=False, held=frozenset({30})) == ((state, Action.GRANT),)
    assert menu_changes(second, (state,), frozenset(), exclusive=False, held=frozenset({30})) == ()
    assert menu_changes(second, (state,), frozenset(), exclusive=True, held=frozenset({30})) is Refusal.EXCLUSIVE
    assert menu_changes(second, (state,), frozenset({31}), exclusive=False, held=frozenset({30})) is Refusal.INVALID
    assert menu_changes(second, (replace(state, pending=True),), frozenset(), exclusive=False, held=frozenset({30})) is Refusal.PENDING
    unknown = replace(state, sources=frozenset())
    assert plan(unknown, target=TARGET, expected_revision=7, held=True,
                action=Action.GRANT, source=second) is Refusal.REVIEW
    sibling = replace(unknown, target=replace(TARGET, role_id=31))
    assert menu_changes(second, (unknown, sibling), frozenset({31}), exclusive=True,
                        held=frozenset({30})) is Refusal.REVIEW


@pytest.mark.asyncio
@pytest.mark.parametrize("route", [None, lambda _: None])
async def test_cutover_stops_all_legacy_writers_before_io(monkeypatch, route):
    from types import SimpleNamespace
    from services import automation_executor, reaction_role_service, role_automation
    from services import role_cutover, role_grants_service as timers
    from services.role_lifecycle_service import RoleLifecycleRequest, RoleLifecycleService

    monkeypatch.setattr(role_cutover, "_ROUTES", {10: route})
    assert not role_cutover.legacy_blocked(11)
    guild = SimpleNamespace(id=10)
    choice = await reaction_role_service._apply_in_turn(
        10, 20, None, guild=guild, to_add=(30,), to_remove=(31,)
    )
    assert choice.note == role_cutover.PAUSED
    rule = await automation_executor._apply_rule_role(
        10, 20, guild, JOIN, 30, "assign_role", 1, JOIN, None
    )
    assert rule == {"skipped": True, "reason": role_cutover.PAUSED}
    result = await role_automation._apply_single(10, 20, guild, None, None, "system")
    assert result.code == "ownership_paused"
    with pytest.raises(timers.GrantUnavailableError, match="paused"):
        await timers._grant(10, 20, guild, 30, 60, 99, JOIN)
    with pytest.raises(timers.GrantUnavailableError, match="paused"):
        await timers.retire_timer(10, 20, 30)
    assert not await timers._expire(10, 20, guild, 30, 7, END)
    service = RoleLifecycleService()
    delete = RoleLifecycleRequest(operation="delete", role_id=30)
    assert not (await service.preview(guild, delete)).allowed
    assert (await service.apply(guild, delete, None, confirmed=True)).outcome == "blocked"
