"""Exercise source identity through the dormant coordinator without live writes."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from services.role_grant_events import (
    EventRead,
    GrantEvent,
    recover_event,
    submit_event,
)
from services.role_grant_policy import (
    HOLDER,
    STAFF,
    SYSTEM,
    Action,
    Delta,
    Kind,
    Target,
)
from services.role_grant_recovery import DeliveryProof
from services.role_grants_service import Reservation

JOIN = datetime(2026, 12, 31, tzinfo=timezone.utc)
TARGET = Target(10, 20, JOIN, 30)
REACTION = GrantEvent(
    UUID(int=1),
    TARGET,
    UUID(int=2),
    3,
    Kind.REACTION,
    Action.GRANT,
    4,
    5,
    20,
    message_id=42,
    emoji="⚓",
)
STAFF_EVENT = replace(
    REACTION, kind=Kind.STAFF, actor_id=70, message_id=None, emoji=None
)
RULE = replace(STAFF_EVENT, kind=Kind.RULE, action_id=11)


def ports(original, authority, delta):
    producer = original.evidence()
    ticket = Reservation((producer,), (delta,))
    sent = AsyncMock(return_value=True)
    reading = EventRead(
        original,
        authority,
        True,
        True,
        delta is Delta.REMOVE,
        original.action is Action.GRANT if original.kind is Kind.REACTION else None,
    )

    async def read(event):
        assert event == original.event
        return replace(reading, held=not reading.held) if sent.await_count else reading

    async def reserve(batch, held, now):
        assert batch == (producer,)
        if held is None:
            return "blocked"
        assert held == (reading.held,)
        return ticket

    port = SimpleNamespace(read=AsyncMock(side_effect=read), apply=sent)
    ledger = SimpleNamespace(
        reserve=AsyncMock(side_effect=reserve),
        pending=AsyncMock(return_value=True),
        confirm=AsyncMock(return_value=True),
    )
    return port, ledger, reading, ticket


@pytest.mark.parametrize(
    "event,authority,delta,key",
    [
        (REACTION, HOLDER, Delta.ADD, "4:42:⚓"),
        (replace(REACTION, action=Action.RELEASE), HOLDER, Delta.REMOVE, "4:42:⚓"),
        (replace(REACTION, emoji="custom/7"), HOLDER, Delta.ADD, "4:42:custom/7"),
        (replace(REACTION, emoji="🇳🇱"), HOLDER, Delta.ADD, "4:42:🇳🇱"),
        (replace(REACTION, emoji="1️⃣"), HOLDER, Delta.ADD, "4:42:1️⃣"),
        (RULE, SYSTEM, Delta.ADD, "4:11"),
        (replace(RULE, action=Action.RELEASE), SYSTEM, Delta.REMOVE, "4:11"),
        (STAFF_EVENT, STAFF, Delta.ADD, "4"),
        (replace(STAFF_EVENT, action=Action.REVOKE), STAFF, Delta.REMOVE, "4"),
        (replace(STAFF_EVENT, action=Action.RESTORE), STAFF, Delta.ADD, "4"),
        (replace(STAFF_EVENT, kind=Kind.WELCOME), SYSTEM, Delta.ADD, "4"),
        (replace(STAFF_EVENT, kind=Kind.ADVENTURE), SYSTEM, Delta.ADD, "4"),
    ],
)
async def test_exact_writer_and_receipt_replay(event, authority, delta, key):
    port, ledger, _, ticket = ports(event, authority, delta)
    assert event.evidence().intent.source.key == key
    assert await submit_event(event, ledger, port) == "confirmed"
    ledger.reserve.side_effect = None
    ledger.reserve.return_value = "confirmed"
    assert await submit_event(event, ledger, port) == "confirmed"
    ledger.confirm.assert_awaited_once_with(ticket)
    port.apply.assert_awaited_once_with(event.evidence(), delta)


@pytest.mark.parametrize(
    "bad",
    [
        replace(REACTION, actor_id=21),
        replace(REACTION, event=UUID(int=0)),
        replace(REACTION, enrollment=None),
        replace(REACTION, message_id=True),
        replace(REACTION, emoji="custom/07"),
        replace(REACTION, emoji=":anchor:"),
        replace(REACTION, emoji="café"),
        replace(REACTION, emoji="⚓⚓"),
        replace(REACTION, emoji="⚓abc"),
        replace(REACTION, emoji="<:renamed:123>"),
        replace(REACTION, action_id=5),
        replace(RULE, action_id=None),
        replace(RULE, source_id=True),
        replace(RULE, action=Action.REVOKE),
        replace(STAFF_EVENT, action=Action.RELEASE),
        replace(STAFF_EVENT, kind=Kind.WELCOME, action=Action.RELEASE),
        replace(STAFF_EVENT, kind=Kind.ADVENTURE, action=Action.RESTORE),
        replace(STAFF_EVENT, kind=Kind.MENU),
        replace(STAFF_EVENT, kind=Kind.TIMER),
    ],
)
async def test_no_implicit_authority_or_fallback_binding(bad):
    port, ledger, _, _ = ports(REACTION, HOLDER, Delta.ADD)
    assert await submit_event(bad, ledger, port) == "blocked"
    ledger.reserve.assert_not_awaited()
    port.read.assert_not_awaited()
    port.apply.assert_not_awaited()


@pytest.mark.parametrize(
    "changed",
    [
        replace(REACTION, event=UUID(int=7)),
        replace(REACTION, enrollment=UUID(int=8)),
        replace(
            REACTION, target=replace(TARGET, joined_at=JOIN + timedelta(microseconds=1))
        ),
        replace(REACTION, target=replace(TARGET, guild_id=11)),
        replace(REACTION, target=replace(TARGET, role_id=31)),
        replace(REACTION, message_id=43),
        replace(REACTION, source_id=5),
        replace(REACTION, emoji="custom/7"),
        replace(REACTION, revision=4),
        replace(REACTION, config_revision=6),
        replace(REACTION, action=Action.RELEASE),
    ],
)
async def test_rebind_or_rejoin_during_reservation_never_dispatches(changed):
    port, ledger, reading, _ = ports(REACTION, HOLDER, Delta.ADD)
    port.read.side_effect = [reading, replace(reading, original=changed)]
    assert await submit_event(REACTION, ledger, port) == "review"
    port.apply.assert_not_awaited()
    ledger.confirm.assert_not_awaited()


@pytest.mark.parametrize(
    "fields",
    [
        dict(authority=STAFF),
        dict(eligible=False),
        dict(authorized=1),
        dict(held=None),
        dict(reaction_present=None),
        dict(reaction_present=0),
        dict(reaction_present=True),
    ],
)
async def test_delayed_removal_requires_confirmed_absence(fields):
    event = replace(REACTION, action=Action.RELEASE)
    port, ledger, reading, _ = ports(event, HOLDER, Delta.REMOVE)
    port.read.side_effect = [replace(reading, **fields)]
    assert await submit_event(event, ledger, port) == "blocked"
    assert ledger.reserve.await_args.args[1] is None
    port.apply.assert_not_awaited()


@pytest.mark.parametrize(
    "changed",
    [
        replace(RULE, action_id=12),
        replace(RULE, source_id=41),
        replace(RULE, actor_id=77),
        replace(RULE, config_revision=12),
        None,
    ],
)
async def test_recovery_requires_original_eligibility_and_independent_delivery(changed):
    port, ledger, reading, ticket = ports(RULE, SYSTEM, Delta.ADD)
    port.apply.return_value = False
    assert await submit_event(RULE, ledger, port) == "review"
    verify = AsyncMock(return_value=(DeliveryProof(RULE.evidence(), Delta.ADD),))
    port.read.side_effect = [replace(reading, original=changed or RULE, held=True)]
    assert await recover_event(RULE, ticket, ledger, port, verify) == (
        "confirmed" if changed is None else "review"
    )
    assert ledger.confirm.await_count == int(changed is None)
    ledger.reserve.assert_awaited_once()
    port.apply.assert_awaited_once()


@pytest.mark.parametrize(
    "fields",
    [
        dict(authority=STAFF),
        dict(authorized=False),
        dict(eligible=False),
        dict(held=False),
        dict(reaction_present=True),
        dict(original=replace(REACTION, enrollment=UUID(int=42))),
    ],
)
async def test_release_rechecks_source_after_last_pending_wait(fields):
    event = replace(REACTION, action=Action.RELEASE)
    port, ledger, reading, ticket = ports(event, HOLDER, Delta.REMOVE)

    async def pending(reservation):
        assert reservation == ticket
        if ledger.pending.await_count == 2:
            port.read.side_effect = None
            port.read.return_value = replace(reading, **fields)
        return True

    ledger.pending.side_effect = pending
    assert await submit_event(event, ledger, port) == "review"
    assert ledger.pending.await_count == 2
    port.apply.assert_not_awaited()
    ledger.confirm.assert_not_awaited()
