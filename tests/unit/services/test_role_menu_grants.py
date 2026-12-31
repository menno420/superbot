"""Full menu producer against synthetic, independently mutable evidence."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest

from services.role_grant_policy import Action, Delta, Kind, Snapshot, Source, Target
from services.role_grant_recovery import DeliveryProof
from services.role_grants_service import Reservation
from services.role_menu_grants import MenuRead, MenuSelection, recover_menu, submit_menu

JOIN = datetime(2026, 12, 31, tzinfo=timezone.utc)
MENU = Source(Kind.MENU, "17")
OTHER = Source(Kind.MENU, "18")
OLD, NEW, SIBLING = 10, 20, 30


def _option(role, *sources):
    return Snapshot(Target(11, 12, JOIN, role), 3, frozenset(sources))


def _read():
    selection = MenuSelection(
        UUID(int=1),
        UUID(int=2),
        12,
        MENU,
        7,
        101,
        102,
        True,
        (_option(OLD, MENU), _option(NEW), _option(SIBLING)),
        frozenset({NEW}),
        style="dropdown",
    )
    return MenuRead(selection, frozenset({OLD}), True)


class Menu:
    def __init__(self, original):
        self.current = original
        self.writes = []
        self.bound = Mock()
        self.bound.pending = AsyncMock(return_value=True)
        self.bound.confirm = AsyncMock(return_value=True)
        self.bound.reserve = AsyncMock(side_effect=self.reserve)
        self.bind = Mock(return_value=self.bound)
        self.close = AsyncMock(side_effect=lambda original, outcome: outcome)

    async def read(self, event):
        return self.current

    async def reserve(self, producers, held, now):
        if held is None:
            return "blocked"
        deltas = tuple(
            Delta.REMOVE
            if p.intent.action is Action.RELEASE
            else Delta.KEEP
            if present
            else Delta.ADD
            for p, present in zip(producers, held, strict=True)
        )
        return Reservation(producers, deltas)

    async def apply(self, original, delta):
        role = original.intent.target.role_id
        self.writes.append((role, delta))
        held = self.current.held
        self.current = replace(
            self.current, held=held | {role} if delta is Delta.ADD else held - {role}
        )
        return True


async def test_switch_then_durable_replay_does_not_dispatch_again():
    original = _read()
    menu = Menu(original)
    assert await submit_menu(original, menu) == "confirmed"
    menu.bind.assert_called_once_with(original)
    reservation = menu.bound.confirm.await_args.args[0]
    outgoing, incoming = reservation.producers
    assert outgoing.intent.exclusive_exit and not incoming.intent.exclusive_exit
    assert [p.intent.target.role_id for p in reservation.producers] == [OLD, NEW]
    menu.bound.reserve = AsyncMock(return_value="confirmed")
    assert await submit_menu(original, menu) == "confirmed"
    assert menu.writes == [(NEW, Delta.ADD), (OLD, Delta.REMOVE)]


async def test_add_second_source_without_discord_write():
    original = _read()
    original = replace(
        original,
        selection=replace(
            original.selection, source=OTHER, chosen=frozenset({OLD}), exclusive=False
        ),
    )
    menu = Menu(original)
    assert await submit_menu(original, menu) == "confirmed"
    reservation = menu.bound.confirm.await_args.args[0]
    assert reservation.deltas == (Delta.KEEP,)
    assert reservation.producers[0].intent.source == OTHER
    assert not menu.writes


@pytest.mark.parametrize("stage", ["initial", "pending", "after_add", "after_remove"])
async def test_unchanged_sibling_drift_stops_dispatch_and_confirmation(stage):
    original = _read()
    menu = Menu(original)

    async def read(event):
        if stage == "initial" or (
            stage == "pending" and menu.bound.pending.await_count
        ):
            return replace(menu.current, held=menu.current.held | {SIBLING})
        if (stage == "after_add" and len(menu.writes) == 1) or len(menu.writes) == 2:
            return replace(menu.current, held=menu.current.held | {SIBLING})
        return menu.current

    menu.read = read
    outcome = await submit_menu(original, menu)
    assert outcome == ("blocked" if stage == "initial" else "review")
    assert (
        len(menu.writes)
        == {"initial": 0, "pending": 0, "after_add": 1, "after_remove": 2}[stage]
    )
    menu.bound.confirm.assert_not_awaited()


async def test_changed_authority_generation_or_unchanged_source_blocks_every_write():
    original = _read()
    selection = original.selection
    a, b, c = selection.options
    for changes in (
        dict(actor_id=9),
        dict(enrollment=UUID(int=3)),
        dict(message_id=108),
        dict(channel_id=200),
        dict(revision=8),
        dict(exclusive=False),
        dict(source=OTHER),
        dict(chosen=frozenset()),
        dict(options=(a, b)),
        dict(options=(a, b, replace(c, target=None))),
        dict(options=(a, c, b)),
        dict(options=(a, b, _option(31))),
        dict(options=(a, b, replace(c, revision=4))),
        dict(
            options=(
                a,
                b,
                replace(
                    c,
                    target=replace(
                        c.target, joined_at=JOIN + timedelta(microseconds=1)
                    ),
                ),
            )
        ),
    ):
        menu = Menu(replace(original, selection=replace(selection, **changes)))
        assert await submit_menu(original, menu) == "blocked"
        assert not menu.writes
    for denied in (False, None, 1):
        menu = Menu(replace(original, authorized=denied))
        assert await submit_menu(original, menu) == "blocked"
        assert not menu.writes


@pytest.mark.parametrize("case", ["unchanged", "exclusive", "review"])
async def test_unchanged_and_refused_inputs_still_seal_the_full_selection(case):
    original = _read()
    if case == "unchanged":
        original = replace(
            original, selection=replace(original.selection, chosen=frozenset({OLD}))
        )
    elif case == "exclusive":
        _, b, c = original.selection.options
        original = replace(
            original,
            selection=replace(
                original.selection, options=(_option(OLD, MENU, OTHER), b, c)
            ),
        )
    else:
        original = replace(original, held=frozenset({OLD, SIBLING}))
    menu = Menu(original)
    assert await submit_menu(original, menu) == case
    menu.close.assert_awaited_once_with(original, case)
    menu.bind.assert_not_called()
    assert not menu.writes


@pytest.mark.parametrize(
    "change",
    [
        "none",
        "moved",
        "held",
        "revision",
        "ticket",
        "missing",
        "swapped",
        "denied",
        "partial",
    ],
)
async def test_recover_menu_seals_both_sides_of_the_switch(change):
    original = _read()
    # Publication order is independent of the canonical receipt order.
    selected = original.selection
    a, b, c = selected.options
    original = replace(original, selection=replace(selected, options=(b, a, c)))
    menu = Menu(original)
    menu.bound.confirm.return_value = False
    assert await submit_menu(original, menu) == "review"
    ticket = menu.bound.confirm.await_args.args[0]
    assert ticket.deltas == (Delta.REMOVE, Delta.ADD)
    menu.bound.confirm.reset_mock()
    menu.bound.confirm.return_value = True
    menu.bind = Mock(return_value=menu.bound)
    if change == "moved":
        menu.current = replace(
            menu.current, selection=replace(original.selection, message_id=999)
        )
    if change == "held":
        menu.current = replace(menu.current, held=frozenset({NEW, SIBLING}))
    if change == "revision":
        menu.current = replace(
            menu.current,
            selection=replace(
                original.selection, options=(b, a, replace(c, revision=4))
            ),
        )
    if change == "denied":
        menu.current = replace(menu.current, authorized=False)
    if change == "ticket":
        ticket = replace(
            ticket,
            producers=tuple(replace(p, config_revision=8) for p in ticket.producers),
        )
    if change == "missing":
        ticket = Reservation(ticket.producers[1:], ticket.deltas[1:])
    if change == "swapped":
        ticket = replace(ticket, deltas=ticket.deltas[::-1])
    proofs = tuple(
        DeliveryProof(p, d)
        for p, d in zip(ticket.producers, ticket.deltas, strict=True)
    )
    verify = AsyncMock(return_value=proofs[:1] if change == "partial" else proofs)
    result = await recover_menu(original, ticket, menu, verify)
    assert result == ("confirmed" if change == "none" else "review")
    if change in {"ticket", "missing", "swapped"}:
        menu.bind.assert_not_called()
        verify.assert_not_awaited()
    else:
        menu.bind.assert_called_once_with(original)
    assert menu.bound.confirm.await_count == int(change == "none")
    menu.bound.reserve.assert_awaited_once()
    menu.close.assert_not_awaited()
    assert menu.writes == [(NEW, Delta.ADD), (OLD, Delta.REMOVE)]


async def test_shared_source_cannot_be_substituted_with_a_delivery_receipt():
    original = _read()
    original = replace(
        original,
        selection=replace(
            original.selection, source=OTHER, chosen=frozenset({OLD}), exclusive=False
        ),
    )
    menu = Menu(original)
    menu.bound.confirm.return_value = False
    assert await submit_menu(original, menu) == "review"
    reservation = menu.bound.confirm.await_args.args[0]
    assert reservation.deltas == (Delta.KEEP,)
    forged = replace(reservation, deltas=(Delta.ADD,))
    verify = AsyncMock(return_value=(DeliveryProof(forged.producers[0], Delta.ADD),))
    assert await recover_menu(original, forged, menu, verify) == "review"
    verify.assert_not_awaited()
    menu.bound.confirm.assert_awaited_once()
    assert not menu.writes


@pytest.mark.parametrize("damage", ["permission", "sibling", "post"])
async def test_sibling_or_authority_changes_during_last_pending_wait(damage):
    original = _read()
    menu = Menu(original)

    async def pending(ticket):
        if menu.bound.pending.await_count == 2:
            if damage == "permission":
                menu.current = replace(original, authorized=False)
            elif damage == "sibling":
                menu.current = replace(original, held=original.held | {SIBLING})
            else:
                menu.current = replace(original, selection=replace(original.selection, message_id=999))
        return True

    menu.bound.pending.side_effect = pending
    assert await submit_menu(original, menu) == "review"
    assert not menu.writes
    menu.bound.confirm.assert_not_awaited()
