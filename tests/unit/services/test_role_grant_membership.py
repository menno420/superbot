"""A trusted source observation is insufficient without matching membership."""

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import discord
import pytest

from services.role_grant_membership import ActiveMembership, MembershipGateway
from services.role_grant_policy import (
    Action,
    Authority,
    Delta,
    Evidence,
    Intent,
    Kind,
    Source,
    Target,
)
from services.role_grants_service import Observation, coordinate_grants

JOIN = datetime(2026, 12, 31, tzinfo=timezone.utc)
LATER = JOIN + timedelta(microseconds=1)
ACTIVE = ActiveMembership(11, 12, JOIN, uuid4())
EVENT = Evidence(
    uuid4(),
    Intent(
        Target(11, 12, JOIN, 13),
        ACTIVE.enrollment,
        3,
        Action.GRANT,
        Source(Kind.XP, "5"),
    ),
    1,
    Authority.SYSTEM,
    77,
)


@pytest.fixture
def world():
    guild = NS(id=11, unavailable=False, owner_id=99)
    role = NS(
        id=13,
        guild=guild,
        position=2,
        managed=False,
        name="Crew",
        is_default=lambda: False,
    )
    guild.me = NS(
        id=77,
        guild=guild,
        guild_permissions=discord.Permissions(manage_roles=True),
        top_role=NS(id=88, position=4, guild=guild),
    )
    cached = NS(id=12, guild=guild, roles=[], joined_at=JOIN)
    fresh = NS(id=12, guild=guild, roles=[], joined_at=JOIN)
    guild.fetch_member = AsyncMock(return_value=fresh)
    guild.get_member = Mock(return_value=cached)
    guild.get_role = Mock(return_value=role)
    client = NS(get_guild=Mock(return_value=guild), user=NS(id=77))
    remote = NS(
        observe=AsyncMock(return_value=Observation(EVENT, True, False)),
        apply=AsyncMock(return_value=True),
    )
    read = AsyncMock(return_value=ACTIVE)
    return NS(
        gate=MembershipGateway(remote, client, read),
        remote=remote,
        guild=guild,
        cached=cached,
        fresh=fresh,
        role=role,
        client=client,
        read=read,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("adding", [True, False])
async def test_exact_generation_and_fresh_role_set_required_for_each_write(
    world, adding
):
    w = world
    event, delta = EVENT, Delta.ADD
    if not adding:
        event = replace(
            EVENT,
            intent=replace(
                EVENT.intent, action=Action.RELEASE, source=Source(Kind.RULE, "9")
            ),
        )
        w.fresh.roles = [w.role]
        delta = Delta.REMOVE
    w.remote.observe.return_value = Observation(event, True, not adding)
    w.fresh.joined_at = JOIN.astimezone(timezone(timedelta(hours=2)))
    assert await w.gate.observe(event) == Observation(event, True, not adding)
    assert not await w.gate.apply(event, Delta.KEEP)
    assert await w.gate.apply(event, delta)
    w.remote.apply.assert_awaited_once_with(event, delta)
    assert w.guild.fetch_member.await_count == 2
    w.guild.fetch_member.assert_awaited_with(12)
    w.read.assert_awaited_with(11, 12)
    assert w.read.await_count == 4


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "row",
    [
        None,
        (11, 12, JOIN, ACTIVE.enrollment),
        replace(ACTIVE, guild_id=14),
        replace(ACTIVE, member_id=13),
        replace(ACTIVE, joined_at=None),
        replace(ACTIVE, joined_at=JOIN.replace(tzinfo=None)),
        replace(ACTIVE, joined_at=LATER),
        replace(ACTIVE, enrollment=uuid4()),
        replace(ACTIVE, enrollment=None),
    ],
)
async def test_erasure_or_new_join_during_observation_cannot_dispatch(world, row):
    world.read.side_effect = [ACTIVE, row]
    assert not await world.gate.apply(EVENT, Delta.ADD)
    world.remote.apply.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "damage",
    [
        "guild",
        "cache",
        "role",
        "hierarchy",
        "managed",
        "bot",
        "permission",
        "availability",
        "fresh",
        "naive",
        "foreign",
        "other",
        "forbidden",
        "held",
        "authorization",
        "source",
    ],
)
async def test_drift_between_reservation_and_dispatch(world, damage):
    w = world
    assert await w.gate.observe(EVENT) is not None

    async def fetch(user_id):
        assert user_id == 12
        if damage == "fresh":
            w.fresh.joined_at = LATER
        elif damage == "naive":
            w.fresh.joined_at = JOIN.replace(tzinfo=None)
        elif damage == "foreign":
            w.fresh.guild = NS(id=11)
        elif damage == "other":
            w.fresh.id = 33
        elif damage == "forbidden":
            raise discord.Forbidden(Mock(status=403), "denied")
        elif damage == "held":
            w.fresh.roles = [w.role]
        return w.fresh

    async def observe(event):
        if damage == "guild":
            w.client.get_guild.return_value = NS(id=11)
        elif damage == "cache":
            w.cached.joined_at = LATER
        elif damage == "role":
            w.guild.get_role.return_value = NS(id=14, name="Crew", guild=w.guild)
        elif damage == "hierarchy":
            w.role.position = 5
        elif damage == "managed":
            w.role.managed = True
        elif damage == "bot":
            w.guild.me = None
        elif damage == "permission":
            w.guild.me.guild_permissions.manage_roles = False
        elif damage == "availability":
            w.guild.unavailable = True
        elif damage == "source":
            event = replace(event, config_revision=2)
        return Observation(event, damage != "authorization", False)

    w.guild.fetch_member.side_effect = fetch
    w.remote.observe.side_effect = observe
    assert not await w.gate.apply(EVENT, Delta.ADD)
    w.remote.apply.assert_not_awaited()


@pytest.mark.asyncio
async def test_same_join_reenrollment_at_pending_wait_blocks_coordinator(world):
    from services.role_grants_service import Reservation

    w = world
    ticket = Reservation((EVENT,), (Delta.ADD,))

    async def pending(reservation):
        assert reservation == ticket
        if ledger.pending.await_count == 2:
            w.read.return_value = replace(ACTIVE, enrollment=uuid4())
        return True

    ledger = NS(
        reserve=AsyncMock(return_value=ticket),
        pending=AsyncMock(side_effect=pending),
        confirm=AsyncMock(),
    )
    assert await coordinate_grants((EVENT,), ledger, w.gate) == "review"
    ledger.confirm.assert_not_awaited()
    w.remote.apply.assert_not_awaited()


@pytest.mark.asyncio
async def test_cancelled_member_read_never_reaches_mutation(world):
    world.guild.fetch_member.side_effect = asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        await world.gate.apply(EVENT, Delta.ADD)
    world.remote.apply.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("drift", ["none", "actor_position", "actor_permission"])
async def test_staff_hierarchy_is_checked_after_source_refresh(
    world, monkeypatch, drift
):
    w = world
    actor = NS(
        id=42,
        guild=w.guild,
        top_role=NS(id=55, guild=w.guild, position=5),
        guild_permissions=discord.Permissions(manage_roles=True),
    )
    monkeypatch.setattr(
        "core.runtime.permission_checks.is_platform_owner", lambda uid: False
    )
    w.guild.get_member.side_effect = {12: w.cached, 42: actor}.get
    event = replace(
        EVENT,
        authority=Authority.STAFF,
        actor_id=42,
        intent=replace(EVENT.intent, source=Source(Kind.STAFF, "manual")),
    )

    async def observe(original):
        if drift == "actor_position":
            actor.top_role.position = 1
        if drift == "actor_permission":
            actor.guild_permissions.manage_roles = False
        return Observation(original, True, False)

    w.remote.observe.side_effect = observe
    assert await w.gate.apply(event, Delta.ADD) is (drift == "none")
    assert w.remote.apply.await_count == int(drift == "none")


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["join", "permission", "hierarchy", "unchanged"])
async def test_terminal_receipt_wait_rechecks_local_authority(world, change):
    async def pending():
        if change == "join":
            world.cached.joined_at = LATER
        elif change == "permission":
            world.guild.me.guild_permissions.manage_roles = False
        elif change == "hierarchy":
            world.role.position = 9
        return True

    accepted = await world.gate.apply(EVENT, Delta.ADD, pending=pending)
    assert accepted is (change == "unchanged")
    assert world.remote.apply.await_count == int(accepted)
