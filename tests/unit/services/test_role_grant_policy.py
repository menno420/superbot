"""Q-0293 contract tests. No database or Discord client required."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone, tzinfo
from itertools import combinations

import pytest

from services.role_grant_policy import (
    Action,
    Delta,
    Kind,
    Plan,
    Refusal,
    Snapshot,
    Source,
    Target,
    plan,
)

JOIN = datetime(2026, 12, 30, tzinfo=timezone.utc)
TARGET = Target(10, 20, JOIN, 30)
MENU = Source(Kind.MENU, "17")
OTHER_MENU = Source(Kind.MENU, "18")
REACTION = Source(Kind.REACTION, "17")
TIMER = Source(Kind.TIMER, "17")
XP = Source(Kind.XP, "17")
STAFF = Source(Kind.STAFF, "17")
SOURCES = (MENU, OTHER_MENU, REACTION, TIMER, XP, STAFF)


def decide(*sources, action=Action.RELEASE, source=MENU, **kwargs):
    return plan(
        Snapshot(TARGET, 7, frozenset(sources)),
        target=TARGET,
        expected_revision=7,
        held=bool(sources),
        action=action,
        source=source,
        **kwargs,
    )


def test_every_overlap_preserves_exact_independent_sources():
    for size in range(len(SOURCES) + 1):
        for subset in combinations(SOURCES, size):
            before = frozenset(subset)
            for source in SOURCES:
                add = decide(*subset, action=Action.GRANT, source=source)
                assert add == Plan(
                    before | {source}, False, Delta.KEEP if before else Delta.ADD
                )
                release = decide(*subset, source=source)
                if source == XP:
                    assert release is Refusal.PROTECTED
                    continue
                remaining = before - {source}
                remove = bool(before) and not remaining
                assert release == Plan(
                    remaining, False, Delta.REMOVE if remove else Delta.KEEP
                )


@pytest.mark.parametrize("protected", [XP, STAFF, TIMER, OTHER_MENU, REACTION])
def test_exclusive_exit_refuses_any_surviving_source(protected):
    assert decide(MENU, protected, exclusive_exit=True) is Refusal.EXCLUSIVE
    assert decide(protected, exclusive_exit=True) is Refusal.EXCLUSIVE
    assert decide(MENU, exclusive_exit=True) == Plan(frozenset(), False, Delta.REMOVE)


@pytest.mark.parametrize("earned", [XP, Source(Kind.TENURE, "9")])
def test_only_deliberate_earned_recalculation_retires_an_earned_source(earned):
    assert decide(earned, source=earned) is Refusal.PROTECTED
    result = decide(earned, STAFF, action=Action.RECALCULATE, source=earned)
    assert result == Plan(frozenset({STAFF}), False, Delta.KEEP)
    assert decide(MENU, action=Action.RECALCULATE) is Refusal.INVALID


def test_ending_timer_early_is_explicit_and_never_implicit_in_missing_pick():
    assert decide(TIMER) == Plan(frozenset({TIMER}), False, Delta.KEEP)
    assert decide(TIMER, source=TIMER) == Plan(frozenset(), False, Delta.REMOVE)


def test_revocation_fences_even_an_already_absent_member_role():
    assert decide(XP, MENU, action=Action.REVOKE) == Plan(frozenset(), True, Delta.REMOVE)
    state = Snapshot(TARGET, 8, frozenset(), revoked=True)
    evidence = dict(target=TARGET, expected_revision=8, held=False)
    assert plan(state, action=Action.REVOKE, **evidence) == Plan(frozenset(), True, Delta.KEEP)
    assert plan(state, action=Action.GRANT, source=XP, **evidence) is Refusal.REVOKED
    assert plan(state, action=Action.RESTORE, source=MENU, **evidence) is Refusal.INVALID
    assert plan(state, action=Action.RESTORE, source=STAFF, **evidence) == Plan(
        frozenset({STAFF}), False, Delta.ADD
    )


@pytest.mark.parametrize("target", [
    replace(TARGET, joined_at=JOIN + timedelta(microseconds=1)),
    replace(TARGET, role_id=31),
    replace(TARGET, guild_id=11),
    replace(TARGET, member_id=21),
])
def test_stale_identity_cannot_even_revoke(target):
    state = Snapshot(TARGET, 7, frozenset({MENU}))
    assert plan(state, target=target, expected_revision=7, held=True,
                action=Action.REVOKE) is Refusal.STALE


def test_pending_interrupted_write_and_stale_timer_cannot_be_replayed():
    state = Snapshot(TARGET, 8, frozenset({TIMER}))
    args = dict(target=TARGET, held=True, action=Action.RELEASE, source=TIMER)
    assert plan(state, expected_revision=7, **args) is Refusal.STALE
    interrupted = replace(state, pending=True)
    assert plan(interrupted, expected_revision=8, **args) is Refusal.PENDING


@pytest.mark.parametrize("held", [True, False])
def test_unexplained_discord_drift_requires_review(held):
    state = Snapshot(TARGET, 7, frozenset() if held else frozenset({XP}))
    for action in (Action.GRANT, Action.RELEASE, Action.RESTORE):
        assert plan(state, target=TARGET, expected_revision=7, held=held,
                    action=action, source=STAFF) is Refusal.REVIEW


def test_identity_must_be_explicit():
    with pytest.raises(ValueError):
        replace(TARGET, joined_at=JOIN.replace(tzinfo=None))
    with pytest.raises(ValueError):
        replace(TARGET, role_id=0)
    with pytest.raises(ValueError):
        Source(Kind.MENU, " ")


def test_repeated_local_clock_hour_cannot_alias_a_different_membership():
    class FallBack(tzinfo):
        def utcoffset(self, dt):
            return timedelta(hours=2 - dt.fold)

    first = datetime(2026, 10, 25, 2, 30, tzinfo=FallBack())
    second = first.replace(fold=1)
    assert first == second
    assert replace(TARGET, joined_at=first) != replace(TARGET, joined_at=second)
    assert replace(TARGET, joined_at=first).joined_at.tzinfo is timezone.utc


def test_generated_independent_ownership_sequences():
    """Compare real transitions with a bit per owner, retaining state across retries."""
    from random import Random

    rng = Random(293)
    owners = [Source(kind, key) for kind in Kind for key in ("17", "18")]
    mask = 0
    revoked = False
    state = Snapshot(TARGET, 0, frozenset())
    for _ in range(12000):
        index = rng.randrange(len(owners))
        source = owners[index]
        bit = 1 << index
        earned = source.kind in (Kind.XP, Kind.TENURE)
        action = rng.choice([Action.GRANT, Action.GRANT, Action.RELEASE,
                             Action.RECALCULATE if earned else Action.RELEASE])
        fault = rng.randrange(20)
        if fault == 0:
            action = Action.REVOKE
        elif revoked and fault >= 14:
            action, source, bit = Action.RESTORE, STAFF, 1 << owners.index(STAFF)
        exclusive = fault == 1
        target = TARGET
        if fault == 2:
            target = replace(TARGET, joined_at=JOIN + timedelta(microseconds=1))
        elif fault == 3:
            target = replace(TARGET, role_id=31)
        held = bool(mask) != (fault == 4)
        result = plan(
            replace(state, pending=fault == 5), target=target,
            expected_revision=state.revision - int(fault == 6),
            held=held, action=action, source=source, exclusive_exit=exclusive,
        )
        if fault in (2, 3, 6):
            assert result is Refusal.STALE
        elif fault == 4:
            assert result is Refusal.REVIEW
        elif fault == 5:
            assert result is Refusal.PENDING
        elif revoked and action not in (Action.REVOKE, Action.RESTORE):
            assert result is Refusal.REVOKED
        elif action is Action.RELEASE and earned:
            assert result is Refusal.PROTECTED
        else:
            if action is Action.REVOKE:
                after = 0
            elif action in (Action.GRANT, Action.RESTORE):
                after = mask | bit
            else:
                after = mask & ~bit
            if exclusive and after:
                assert result is Refusal.EXCLUSIVE
                continue
            delta = {(False, True): Delta.ADD, (True, False): Delta.REMOVE}
            revoked = action is Action.REVOKE
            sources = frozenset(o for i, o in enumerate(owners) if after & (1 << i))
            assert result == Plan(sources, revoked, delta.get((held, bool(after)), Delta.KEEP))
            mask = after
            state = Snapshot(TARGET, state.revision + 1, sources, revoked)


def test_storage_identity_limits():
    for key in ("x" * 161, "a\x00b"):
        with pytest.raises(ValueError):
            Source(Kind.MENU, key)
    for value in (True, 1.0, 2**63):
        with pytest.raises(ValueError):
            replace(TARGET, guild_id=value)


def test_manifest_captures_original_event_and_membership():
    from uuid import uuid4

    from services.role_grant_policy import GrantRequest, Intent

    event = uuid4()
    one = Intent(TARGET, uuid4(), 0, Action.GRANT, MENU)
    two = replace(one, target=replace(TARGET, role_id=31))
    request = GrantRequest(event, (two, one))
    assert request.role_ids == (30, 31)
    assert request == GrantRequest(event, (one, two))
    assert request != replace(request, event_id=uuid4())
    for bad in ((), (object(),), (one, one), (one, replace(two, enrollment=uuid4())), [one],
                tuple(replace(one, target=replace(TARGET, role_id=n)) for n in range(1, 27))):
        with pytest.raises(ValueError):
            GrantRequest(event, bad)
    for fields in (dict(action=Action.REVOKE), dict(action=Action.RESTORE),
                   dict(expected_revision=2**63 - 1), dict(exclusive_exit=True),
                   dict(source=TIMER), dict(deadline=JOIN),
                   dict(source=TIMER, deadline=JOIN.replace(tzinfo=None))):
        with pytest.raises(ValueError):
            replace(one, **fields)
