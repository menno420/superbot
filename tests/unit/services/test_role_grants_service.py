"""Tests for services.role_grants_service — the temp-role grant + expiry sweep."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services import role_grants_service as svc

_JOIN = datetime(2026, 1, 1, tzinfo=timezone.utc)
_DUE = datetime(2026, 2, 1, tzinfo=timezone.utc)


@pytest.fixture
def dispatch_db(monkeypatch):
    monkeypatch.setattr(svc.grants_db, "begin_expiry", AsyncMock(return_value=True))


def _guild(member, role, guild_id=1):
    permissions = SimpleNamespace(manage_roles=True)
    actor = SimpleNamespace(id=2, guild_permissions=permissions, top_role=SimpleNamespace(position=5))
    bot = SimpleNamespace(guild_permissions=permissions, top_role=SimpleNamespace(position=7))
    return SimpleNamespace(
        id=guild_id, me=bot, unavailable=False, chunked=True,
        get_member=lambda uid: member if uid == member.id else actor,
        fetch_member=AsyncMock(return_value=member),
        get_role=lambda rid: role if rid == role.id else None,
    )


def _forbidden() -> discord.Forbidden:
    resp = MagicMock()
    resp.status = 403
    resp.reason = "Forbidden"
    return discord.Forbidden(resp, "nope")


@pytest.mark.asyncio
async def test_grant_temp_role_adds_persists_and_audits():
    role = SimpleNamespace(id=42, name="VIP")
    member = SimpleNamespace(id=5, joined_at=_JOIN, roles=[], add_roles=AsyncMock())
    guild = _guild(member, role)
    with (
        patch.object(svc.grants_db, "list_for_member", AsyncMock(return_value=[])),
        patch.object(svc.grants_db, "grant", new=AsyncMock()) as grant_mock,
        patch(
            "services.audit_events.emit_audit_action",
            new=AsyncMock(return_value=True),
        ) as audit_mock,
    ):
        expires = await svc.grant_temp_role(
            guild,
            member,
            role,
            seconds=3600,
            actor_id=99,
        )

    member.add_roles.assert_awaited_once()
    args = grant_mock.await_args
    assert args.args[:3] == (1, 5, 42)
    assert args.args[3] == expires
    assert args.kwargs["granted_by"] == 99
    assert audit_mock.await_args.kwargs["mutation_type"] == "grant_temp_role"
    assert audit_mock.await_args.kwargs["actor_type"] == "admin"


@pytest.mark.asyncio
@pytest.mark.parametrize("joined", [None, _JOIN.replace(tzinfo=None)])
async def test_unheld_role_requires_exact_membership_before_timer_write(joined):
    role = SimpleNamespace(id=42, name="VIP")
    member = SimpleNamespace(id=5, roles=[], joined_at=joined, add_roles=AsyncMock())
    guild = _guild(member, role)
    with (
        patch.object(svc.grants_db, "list_for_member", AsyncMock(return_value=[])),
        patch.object(svc.grants_db, "grant", AsyncMock()) as write,
        patch.object(svc, "_emit", AsyncMock()) as audit,
        pytest.raises(svc.GrantUnavailableError, match="membership"),
    ):
        await svc.grant_temp_role(guild, member, role, seconds=90, actor_id=2)
    write.assert_not_awaited()
    member.add_roles.assert_not_awaited()
    audit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["queued", "fetch", "persist", "same_join"])
async def test_temporary_grant_checks_membership_across_waits(monkeypatch, stage):
    from datetime import timedelta

    role = SimpleNamespace(id=42, name="VIP")
    joined = svc._utcnow()
    original = SimpleNamespace(id=5, roles=[], joined_at=joined)
    current = SimpleNamespace(id=5, roles=[], joined_at=joined, add_roles=AsyncMock())
    guild = _guild(current, role)
    later = joined + timedelta(days=1)
    if stage == "queued":
        current.joined_at = later
    if stage == "fetch":
        guild.fetch_member.return_value = SimpleNamespace(id=5, roles=[], joined_at=later)

    async def persist(*args, **kwargs):
        if stage == "persist":
            current.joined_at = later

    save = AsyncMock(side_effect=persist)
    remove = AsyncMock()
    monkeypatch.setattr(svc.grants_db, "list_for_member", AsyncMock(return_value=[]))
    monkeypatch.setattr(svc.grants_db, "grant", save)
    monkeypatch.setattr(svc.grants_db, "remove", remove)
    monkeypatch.setattr(svc, "_emit", AsyncMock())
    action = svc.grant_temp_role(guild, original, role, seconds=60, actor_id=2)
    if stage == "same_join":
        await action
        current.add_roles.assert_awaited_once()
        remove.assert_not_awaited()
        return
    with pytest.raises(svc.GrantUnavailableError, match="Membership changed"):
        await action
    current.add_roles.assert_not_awaited()
    if stage == "persist":
        remove.assert_awaited_once_with(guild.id, original.id, role.id)
    else:
        save.assert_not_awaited()
        remove.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.usefixtures("dispatch_db")
async def test_sweep_removes_expired_role_and_deletes_row():
    role = SimpleNamespace(id=42, name="VIP")
    member = SimpleNamespace(id=5, joined_at=_JOIN, roles=[role], remove_roles=AsyncMock())
    guild = SimpleNamespace(
        id=1, me=SimpleNamespace(guild_permissions=SimpleNamespace(manage_roles=True)),
        unavailable=False, chunked=True,
        get_member=MagicMock(return_value=member),
        fetch_member=AsyncMock(return_value=member),
        get_role=MagicMock(return_value=role),
    )
    expired = [{"grant_id": 7, "member_id": 5, "role_id": 42}]
    with (
        patch.object(svc.grants_db, "still_expired", new=AsyncMock(return_value=(_JOIN, _DUE))),
        patch.object(svc.grants_db, "list_expired", new=AsyncMock(return_value=expired)),
        patch.object(svc.grants_db, "delete_grant", new=AsyncMock(return_value=True)) as del_mock,
        patch(
            "services.audit_events.emit_audit_action",
            new=AsyncMock(return_value=True),
        ) as audit_mock,
    ):
        resolved = await svc.sweep_expired(guild)

    assert resolved == 1
    member.remove_roles.assert_awaited_once()
    del_mock.assert_awaited_once_with(7, _DUE)
    assert audit_mock.await_args.kwargs["mutation_type"] == "expire_temp_role"
    assert audit_mock.await_args.kwargs["actor_type"] == "system"


@pytest.mark.asyncio
@pytest.mark.usefixtures("dispatch_db")
async def test_sweep_keeps_row_when_role_unmanageable(monkeypatch):
    monkeypatch.setattr(svc, "_report_denied", AsyncMock())
    role = SimpleNamespace(id=42, name="VIP")
    member = SimpleNamespace(
        id=5,
        roles=[role],
        joined_at=_JOIN, remove_roles=AsyncMock(side_effect=_forbidden()),
    )
    guild = SimpleNamespace(
        id=1, me=SimpleNamespace(guild_permissions=SimpleNamespace(manage_roles=True)),
        unavailable=False, chunked=True,
        get_member=MagicMock(return_value=member),
        fetch_member=AsyncMock(return_value=member),
        get_role=MagicMock(return_value=role),
    )
    expired = [{"grant_id": 7, "member_id": 5, "role_id": 42}]
    with (
        patch.object(svc.grants_db, "still_expired", new=AsyncMock(return_value=(_JOIN, _DUE))),
        patch.object(svc.grants_db, "list_expired", new=AsyncMock(return_value=expired)),
        patch.object(svc.grants_db, "delete_grant", new=AsyncMock(return_value=True)) as del_mock,
        patch("services.audit_events.emit_audit_action", new=AsyncMock()),
    ):
        resolved = await svc.sweep_expired(guild)

    # The grant is kept for review. A final refusal can follow a lost reply.
    assert resolved == 0
    del_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_sweep_cleans_up_when_member_gone():
    guild = SimpleNamespace(
        id=1, me=SimpleNamespace(guild_permissions=SimpleNamespace(manage_roles=True)),
        unavailable=False, chunked=True,
        get_member=MagicMock(return_value=None),
        fetch_member=AsyncMock(side_effect=discord.NotFound(
            SimpleNamespace(status=404, reason="Gone"), {"code": 10007, "message": "Unknown Member"}
        )),
        get_role=MagicMock(return_value=SimpleNamespace(id=42)),
    )
    expired = [{"grant_id": 7, "member_id": 5, "role_id": 42}]
    with (
        patch.object(svc.grants_db, "still_expired", new=AsyncMock(return_value=(_JOIN, _DUE))),
        patch.object(svc.grants_db, "list_expired", new=AsyncMock(return_value=expired)),
        patch.object(svc.grants_db, "delete_grant", new=AsyncMock(return_value=True)) as del_mock,
        patch("services.audit_events.emit_audit_action", new=AsyncMock()) as audit_mock,
    ):
        resolved = await svc.sweep_expired(guild)

    assert resolved == 1
    del_mock.assert_awaited_once_with(7, _DUE)
    audit_mock.assert_not_awaited()  # no role mutation happened


@pytest.mark.asyncio
async def test_list_active_grants_filters_lapsed_and_vanished_roles():
    from datetime import datetime, timedelta, timezone

    now = datetime(2026, 6, 21, 12, 0, tzinfo=timezone.utc)
    role_live = SimpleNamespace(id=42, name="VIP")
    # role 99 is still active by expiry but has vanished from the guild;
    # role 7 has already lapsed (sweep has not run yet) — both must be dropped.
    rows = [
        {"role_id": 7, "expires_at": now - timedelta(minutes=1)},
        {"role_id": 42, "expires_at": now + timedelta(hours=2)},
        {"role_id": 99, "expires_at": now + timedelta(hours=5)},
    ]

    def _get_role(rid: int):
        return role_live if rid == 42 else None

    guild = SimpleNamespace(id=1, get_role=MagicMock(side_effect=_get_role),
                            get_member=lambda uid: SimpleNamespace(roles=[role_live]))
    with (
        patch.object(svc.grants_db, "list_for_member", new=AsyncMock(return_value=rows)),
        patch.object(svc, "_utcnow", return_value=now),
    ):
        active = await svc.list_active_grants(guild, member_id=5)

    assert active == [(role_live, now + timedelta(hours=2))]


@pytest.mark.asyncio
async def test_list_active_grants_empty_when_no_rows():
    guild = SimpleNamespace(id=1, get_role=MagicMock(return_value=None))
    with patch.object(
        svc.grants_db, "list_for_member", new=AsyncMock(return_value=[])
    ):
        active = await svc.list_active_grants(guild, member_id=5)
    assert active == []


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["renewed", "superseded", "incomplete", "unavailable"])
async def test_stale_or_unverifiable_expiry_never_removes_a_role(reason):
    role = SimpleNamespace(id=42)
    member = SimpleNamespace(roles=[role], remove_roles=AsyncMock())
    guild = SimpleNamespace(
        id=1, unavailable=reason == "unavailable", chunked=False,
        get_member=lambda _: None if reason == "incomplete" else member,
        fetch_member=AsyncMock(side_effect=TimeoutError),
        get_role=lambda _: role,
    )
    scan = AsyncMock(return_value=[{"grant_id": 7, "member_id": 5, "role_id": 42}])
    with (
        patch.object(svc.grants_db, "list_expired", scan),
        patch.object(svc.grants_db.pool, "fetchall", AsyncMock(
            return_value=[] if reason in ("renewed", "superseded") else [{"grant_id": 7, "created_at": _JOIN, "expires_at": _DUE}]
        )) as check,
        patch.object(svc.grants_db, "delete_grant", AsyncMock()) as drop,
        patch.object(svc, "_emit", AsyncMock()) as audit,
    ):
        assert await svc.sweep_expired(guild) == 0
    sql, params = check.await_args.args
    assert "expires_at <= $3" in sql and params == (1, 7, scan.await_args.args[1], 5, 42)
    member.remove_roles.assert_not_awaited()
    audit.assert_not_awaited()
    drop.assert_not_awaited()


@pytest.mark.asyncio
async def test_renewal_started_first_is_visible_before_expiry_can_remove():
    import asyncio

    entered, finish = asyncio.Event(), asyncio.Event()
    role = SimpleNamespace(id=42)
    member = SimpleNamespace(id=5, joined_at=_JOIN, roles=[role], add_roles=AsyncMock(), remove_roles=AsyncMock())
    guild = _guild(member, role)
    renewed = False

    async def write(*args, **kwargs):
        nonlocal renewed
        entered.set()
        await finish.wait()
        renewed = True

    scanned = asyncio.Event()
    reads = []

    async def scan(*args):
        scanned.set()
        return [{"grant_id": 7, "member_id": 5, "role_id": 42}]

    async def current(*args):
        reads.append(renewed)
        return None if renewed else (_JOIN, _DUE)

    with (
        patch.object(svc.grants_db, "list_for_member", AsyncMock(return_value=[{"role_id": 42, "created_at": _JOIN, "expires_at": _DUE}])),
        patch.object(svc.grants_db, "grant", write),
        patch.object(svc.grants_db, "still_expired", current),
        patch.object(svc.grants_db, "list_expired", scan),
        patch.object(svc, "_utcnow", return_value=_DUE),
        patch.object(svc.grants_db, "delete_grant", AsyncMock()) as drop,
        patch.object(svc, "_emit", AsyncMock()),
    ):
        renewal = asyncio.create_task(svc.grant_temp_role(guild, member, role, seconds=90, actor_id=2))
        await asyncio.wait_for(entered.wait(), timeout=3)
        sweep = asyncio.create_task(svc.sweep_expired(guild))
        await asyncio.wait_for(scanned.wait(), timeout=3)
        assert not reads
        finish.set()
        await renewal
        assert await asyncio.wait_for(sweep, timeout=3) == 0
        assert reads == [True]
        member.remove_roles.assert_not_awaited()
        drop.assert_not_awaited()


@pytest.mark.asyncio
async def test_self_pick_holds_member_turn_through_grant_retirement():
    import asyncio

    from services import reaction_role_service

    entered, finish = asyncio.Event(), asyncio.Event()
    role = SimpleNamespace(id=42)
    member = SimpleNamespace(
        id=5, joined_at=_JOIN, roles=[role], add_roles=AsyncMock(), remove_roles=AsyncMock()
    )
    guild = SimpleNamespace(
        # Keep this contested member turn independent of the preceding
        # renewal race, which runs on a different pytest event loop.
        id=251, unavailable=False, get_member=lambda _: member, get_role=lambda _: role,
        fetch_member=AsyncMock(return_value=member),
    )
    superseded = False

    async def add(*args, **kwargs):
        entered.set()
        await finish.wait()

    member.add_roles.side_effect = add

    async def retire(*args):
        nonlocal superseded
        superseded = True

    scanned = asyncio.Event()
    reads = []

    async def scan(*args):
        scanned.set()
        return [{"grant_id": 7, "member_id": 5, "role_id": 42}]

    async def current(*args):
        reads.append(superseded)
        return None if superseded else (_JOIN, _DUE)

    with (
        patch.object(reaction_role_service, "_resolve_manageable",
                     side_effect=[([role], []), ([], [])]),
        patch.object(reaction_role_service, "_record_pickups", AsyncMock()),
        patch.object(svc.grants_db, "remove", retire),
        patch.object(svc.grants_db, "still_expired", current),
        patch.object(svc.grants_db, "list_expired", scan),
        patch.object(svc, "_utcnow", return_value=_DUE),
        patch.object(svc.grants_db, "delete_grant", AsyncMock()) as drop,
        patch.object(svc, "_emit", AsyncMock()),
    ):
        pick = asyncio.create_task(reaction_role_service._apply(
            member, to_add=(42,), to_remove=(), guild=guild
        ))
        await asyncio.wait_for(entered.wait(), timeout=3)
        sweep = asyncio.create_task(svc.sweep_expired(guild))
        await asyncio.wait_for(scanned.wait(), timeout=3)
        assert not reads
        assert not sweep.done()
        finish.set()
        assert (await pick).added == (42,)
        assert await asyncio.wait_for(sweep, timeout=3) == 0
        assert reads == [True]
        member.remove_roles.assert_not_awaited()
        drop.assert_not_awaited()


@pytest.mark.parametrize("reason", ["permanent", "revoked", "hierarchy", "left", "write", "denied", "timeout"])
async def test_grant_cannot_convert_permanent_access_or_leave_an_untracked_add(monkeypatch, reason):
    role = SimpleNamespace(id=42, name="VIP", position=1)
    member = SimpleNamespace(
        id=5, joined_at=_JOIN, roles=[role] if reason == "permanent" else [], add_roles=AsyncMock()
    )
    guild = _guild(member, role)
    writes = []

    async def persist(*args, **kwargs):
        if reason == "write":
            raise ConnectionError
        writes.append("expiry")
        if reason == "revoked":
            guild.get_member(2).guild_permissions = SimpleNamespace(manage_roles=False)
        elif reason == "hierarchy":
            role.position = 6
        elif reason == "left":
            guild.get_member = lambda uid: None

    async def assign(*args, **kwargs):
        assert writes == ["expiry"]
        if reason == "denied":
            raise _forbidden()
        raise TimeoutError

    member.add_roles.side_effect = assign
    remove, audit = AsyncMock(), AsyncMock()
    monkeypatch.setattr(svc.grants_db, "list_for_member", AsyncMock(return_value=[]))
    monkeypatch.setattr(svc.grants_db, "grant", persist)
    monkeypatch.setattr(svc.grants_db, "remove", remove)
    monkeypatch.setattr(svc, "_emit", audit)
    with pytest.raises(discord.Forbidden if reason == "denied" else svc.GrantUnavailableError):
        await svc.grant_temp_role(guild, member, role, seconds=30, actor_id=2)
    assert member.add_roles.await_count == int(reason in {"denied", "timeout"})
    assert writes == ([] if reason in {"permanent", "write"} else ["expiry"])
    assert remove.await_count == int(reason in {"revoked", "hierarchy", "left", "denied"})
    audit.assert_not_awaited()


async def test_removed_role_is_not_listed_while_timer_remains(monkeypatch):
    from datetime import timedelta

    role = SimpleNamespace(id=42)
    member = SimpleNamespace(id=5, roles=[])
    guild = _guild(member, role)
    rows = [{"role_id": 42, "expires_at": svc._utcnow() + timedelta(hours=1)}]
    monkeypatch.setattr(svc.grants_db, "list_for_member", AsyncMock(return_value=rows))
    assert await svc.list_active_grants(guild, member.id) == []
    guild.get_member = lambda _: None
    with pytest.raises(svc.GrantUnavailableError):
        await svc.list_active_grants(guild, member.id)


@pytest.mark.skipif(
    not (os.getenv("GITHUB_ACTIONS") and os.getenv("DATABASE_URL")),
    reason="disposable PostgreSQL role job only",
)
async def test_temporary_role_renewal_and_expiry_on_postgres(monkeypatch):
    from datetime import timedelta
    from uuid import uuid4

    from utils import db

    await db.init()
    role = SimpleNamespace(id=42, name="VIP", position=1)
    member = SimpleNamespace(id=5, joined_at=_JOIN, roles=[], add_roles=AsyncMock(), remove_roles=AsyncMock())
    guild = _guild(member, role, guild_id=uuid4().int >> 67)
    now = svc._utcnow()
    monkeypatch.setattr(svc, "_utcnow", lambda: now)
    monkeypatch.setattr(svc, "_emit", AsyncMock())
    try:
        await svc.grant_temp_role(guild, member, role, seconds=20, actor_id=2)
        member.roles.append(role)
        renewed = await svc.grant_temp_role(guild, member, role, seconds=90, actor_id=2)
        member.add_roles.assert_awaited_once()
        old_id = (await svc.grants_db.list_expired(guild.id, renewed))[0]["grant_id"]
        assert not await svc.grants_db.delete_grant(old_id, now + timedelta(seconds=20))
        now += timedelta(seconds=30)
        assert await svc.sweep_expired(guild) == 0
        assert await svc.list_active_grants(guild, member.id) == [(role, renewed)]
        now = renewed
        assert await svc.sweep_expired(guild) == 1
        assert await svc.sweep_expired(guild) == 0
        member.remove_roles.assert_awaited_once()
        assert await svc.grants_db.list_for_member(guild.id, member.id) == []
    finally:
        await svc.grants_db.remove(guild.id, member.id, role.id)


async def test_pending_timer_only_appears_while_role_is_still_held(monkeypatch):
    role = SimpleNamespace(id=42, name="VIP")
    member = SimpleNamespace(id=5, roles=[role])
    guild = _guild(member, role)
    expired = svc._utcnow()
    read = AsyncMock(return_value=[{"role_id": 42, "expires_at": expired}])
    monkeypatch.setattr(svc.grants_db, "list_for_member", read)
    assert await svc.list_active_grants(guild, member.id, include_pending=True) == [(role, expired)]
    read.assert_awaited_once_with(guild.id, member.id)
    assert await svc.list_active_grants(guild, member.id) == []
    member.roles.clear()
    assert await svc.list_active_grants(guild, member.id, include_pending=True) == []


async def test_permanent_pick_before_gateway_event_cannot_acquire_a_timer(monkeypatch):
    from services import reaction_role_service

    role = SimpleNamespace(id=42, name="VIP")
    member = SimpleNamespace(id=5, joined_at=_JOIN, roles=[], add_roles=AsyncMock())
    guild = _guild(member, role)
    live = SimpleNamespace(id=5, joined_at=_JOIN, roles=[role])
    guild.fetch_member.return_value = live
    write = AsyncMock()
    monkeypatch.setattr(svc.grants_db, "grant", write)
    monkeypatch.setattr(svc.grants_db, "list_for_member", AsyncMock(return_value=[]))
    monkeypatch.setattr(svc.grants_db, "remove", AsyncMock())
    with (
        patch.object(reaction_role_service, "_resolve_manageable",
                     side_effect=[([role], []), ([], [])]),
        patch.object(reaction_role_service, "_record_pickups", AsyncMock()),
    ):
        pick = await reaction_role_service._apply(
            member, to_add=(42,), to_remove=(), guild=guild
        )
    assert pick.added == (42,)
    assert not member.roles
    with pytest.raises(svc.GrantUnavailableError, match="without a timer"):
        await svc.grant_temp_role(guild, member, role, seconds=30, actor_id=2)
    write.assert_not_awaited()
    member.add_roles.assert_awaited_once()


@pytest.mark.parametrize("outcome", ["present", "missing", "timeout", "forbidden"])
@pytest.mark.usefixtures("dispatch_db")
async def test_expiry_verifies_cached_absence(monkeypatch, outcome):
    role = SimpleNamespace(id=42)
    guild = _guild(SimpleNamespace(id=5, roles=[], joined_at=_JOIN), role)
    live = SimpleNamespace(id=5, joined_at=_JOIN, roles=[role] if outcome == "present" else [], remove_roles=AsyncMock())
    guild.fetch_member.return_value = live
    if outcome in ("timeout", "forbidden"):
        guild.fetch_member.side_effect = TimeoutError if outcome == "timeout" else _forbidden()
    drop = AsyncMock(return_value=True)
    monkeypatch.setattr(svc.grants_db, "still_expired", AsyncMock(return_value=(_JOIN, _DUE)))
    monkeypatch.setattr(svc.grants_db, "delete_grant", drop)
    monkeypatch.setattr(svc, "_emit", AsyncMock())
    resolved = await svc._expire(1, 5, guild, 42, 7, svc._utcnow())
    guild.fetch_member.assert_awaited_once_with(5)
    assert resolved == (outcome in ("present", "missing"))
    assert drop.await_count == int(resolved)
    assert live.remove_roles.await_count == int(outcome == "present")


@pytest.mark.skipif(
    not (os.getenv("GITHUB_ACTIONS") and os.getenv("DATABASE_URL")),
    reason="disposable PostgreSQL role job only",
)
async def test_earned_tier_retires_only_its_own_pending_timer(monkeypatch):
    from datetime import timedelta
    from uuid import uuid4

    from services import role_automation as automation
    from utils import db

    await db.init()
    role = SimpleNamespace(id=42, name="VIP", position=1)
    member = SimpleNamespace(
        id=5, roles=[role], joined_at=svc._utcnow() - timedelta(days=8),
        display_name="A", add_roles=AsyncMock(), remove_roles=AsyncMock()
    )
    guild = _guild(member, role, guild_id=uuid4().int >> 67)
    guild.roles, guild.members = [role], [member]
    member.guild = guild
    monkeypatch.setattr(automation, "emit_audit_action", AsyncMock())
    expired = svc._utcnow() - timedelta(seconds=1)
    try:
        await svc.grants_db.grant(
            guild.id, 5, 42, expired, observed_at=expired - timedelta(minutes=5)
        )
        await svc.grants_db.grant(guild.id, 6, 42, expired + timedelta(days=1))
        timers = await svc.grants_db.timed_roles(guild.id)
        assert timers == {(5, 42), (6, 42)}
        assert await svc.grants_db.timed_roles(guild.id, 5) == {(5, 42)}
        plans = automation.compute_assignments(
            guild, [automation.RoleThreshold("VIP", 7)], timed=timers
        )
        assert (await automation.apply(guild, plans)).succeeded == 1
        assert await svc.sweep_expired(guild) == 0
        assert await svc.grants_db.timed_roles(guild.id) == {(6, 42)}
        member.remove_roles.assert_not_awaited()
    finally:
        await svc.grants_db.delete_for_guild(guild.id)


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["fetch", "remove"])
@pytest.mark.usefixtures("dispatch_db")
async def test_transport_loss_keeps_one_timer_and_sweeps_the_next(monkeypatch, stage):
    import asyncio

    from aiohttp import ClientPayloadError

    role = SimpleNamespace(id=42)
    first = SimpleNamespace(id=5, joined_at=_JOIN, roles=[role], remove_roles=AsyncMock(side_effect=asyncio.TimeoutError))
    second = SimpleNamespace(id=6, joined_at=_JOIN, roles=[role], remove_roles=AsyncMock())
    guild = _guild(first, role)
    guild.get_member = {5: None if stage == "fetch" else first, 6: second}.get
    guild.fetch_member.side_effect = [ClientPayloadError if stage == "fetch" else first, second]
    rows = [
        {"grant_id": 7, "member_id": 5, "role_id": 42},
        {"grant_id": 8, "member_id": 6, "role_id": 42},
    ]
    drop = AsyncMock(return_value=True)
    audit = AsyncMock()
    monkeypatch.setattr(svc.grants_db, "list_expired", AsyncMock(return_value=rows))
    monkeypatch.setattr(svc.grants_db, "still_expired", AsyncMock(return_value=(_JOIN, _DUE)))
    monkeypatch.setattr(svc.grants_db, "delete_grant", drop)
    monkeypatch.setattr(svc, "_emit", audit)
    assert await svc.sweep_expired(guild) == 1
    drop.assert_awaited_once_with(8, _DUE)
    second.remove_roles.assert_awaited_once()
    audit.assert_awaited_once()
    assert audit.await_args.kwargs["member_id"] == 6


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["present", "deleted", "timeout", "forbidden"])
@pytest.mark.usefixtures("dispatch_db")
async def test_missing_role_cache_checks_once_per_sweep(monkeypatch, outcome):
    role = SimpleNamespace(id=42)
    member = SimpleNamespace(id=5, roles=[], remove_roles=AsyncMock())
    guild = _guild(member, role)
    guild.get_role = lambda _: None
    guild.fetch_roles = AsyncMock(return_value=[role] if outcome == "present" else [])
    if outcome in ("timeout", "forbidden"):
        guild.fetch_roles.side_effect = TimeoutError if outcome == "timeout" else _forbidden()
    rows = [
        {"grant_id": 7, "member_id": 5, "role_id": 42},
        {"grant_id": 8, "member_id": 6, "role_id": 42},
    ]
    drop = AsyncMock(return_value=True)
    monkeypatch.setattr(svc.grants_db, "list_expired", AsyncMock(return_value=rows))
    monkeypatch.setattr(svc.grants_db, "still_expired", AsyncMock(return_value=(_JOIN, _DUE)))
    monkeypatch.setattr(svc.grants_db, "delete_grant", drop)
    monkeypatch.setattr(svc, "_emit", AsyncMock())
    resolved = await svc.sweep_expired(guild)
    guild.fetch_roles.assert_awaited_once_with()
    assert resolved == (2 if outcome == "deleted" else 0)
    assert drop.await_count == resolved
    member.remove_roles.assert_not_awaited()
    guild.fetch_member.assert_not_awaited()

    if outcome == "present":
        guild.get_role = lambda _: role
        member.roles = [role]
        member.joined_at = _JOIN
        rows.pop()
        assert await svc.sweep_expired(guild) == 1
        member.remove_roles.assert_awaited_once()
        drop.assert_awaited_once_with(7, _DUE)
        guild.fetch_roles.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_role_cache_lost_during_member_fetch_retains_timer(monkeypatch):
    role = SimpleNamespace(id=42)
    member = SimpleNamespace(id=5, roles=[], remove_roles=AsyncMock())
    guild = _guild(member, role)

    async def lose_cache(_):
        guild.get_role = lambda _: None
        return member

    guild.fetch_member.side_effect = lose_cache
    drop = AsyncMock(return_value=True)
    monkeypatch.setattr(svc.grants_db, "still_expired", AsyncMock(return_value=(_JOIN, _DUE)))
    monkeypatch.setattr(svc.grants_db, "delete_grant", drop)
    assert not await svc._expire(1, 5, guild, 42, 7, svc._utcnow())
    drop.assert_not_awaited()
    member.remove_roles.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["marked", "changed", "lost reply"])
async def test_rejoin_routes_expired_timer_to_review_without_dispatch(monkeypatch, outcome):
    role = SimpleNamespace(id=42)
    member = SimpleNamespace(
        id=5, joined_at=_JOIN.replace(day=2), roles=[role], remove_roles=AsyncMock()
    )
    guild = _guild(member, role)
    hold = AsyncMock(return_value=outcome == "marked")
    if outcome == "lost reply":
        hold.side_effect = OSError("commit acknowledgement lost")
    drop = AsyncMock()
    monkeypatch.setattr(svc.grants_db, "still_expired", AsyncMock(return_value=(_JOIN, _DUE)))
    monkeypatch.setattr(svc.grants_db, "begin_expiry", hold)
    monkeypatch.setattr(svc.grants_db, "delete_grant", drop)
    if outcome == "lost reply":
        with pytest.raises(OSError):
            await svc._expire(1, 5, guild, 42, 7, _DUE)
    else:
        assert not await svc._expire(1, 5, guild, 42, 7, _DUE)
    assert not await svc._expire(1, 5, guild, 42, 7, _DUE, review_required=True)
    hold.assert_awaited_once_with(1, 7, 5, 42, _JOIN, _DUE)
    drop.assert_not_awaited()
    member.remove_roles.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("cached", [True, False])
@pytest.mark.parametrize("join", [_DUE, None, _DUE.replace(month=3)])
async def test_expired_before_rejoin_never_removes_current_access(monkeypatch, cached, join):
    role = SimpleNamespace(id=42)
    previous = SimpleNamespace(id=5, joined_at=_JOIN, roles=[role], remove_roles=AsyncMock())
    guild = _guild(previous, role)
    if not cached:
        guild.get_member = lambda _: None
    live = SimpleNamespace(id=5, joined_at=join, roles=[role], remove_roles=AsyncMock())
    guild.fetch_member.return_value = live
    drop = AsyncMock(return_value=True)
    monkeypatch.setattr(svc.grants_db, "still_expired", AsyncMock(return_value=(_JOIN, _DUE)))
    monkeypatch.setattr(svc.grants_db, "delete_grant", drop)
    monkeypatch.setattr(svc, "_emit", AsyncMock())
    result = await svc._expire(1, 5, guild, 42, 7, _DUE.replace(month=4))
    previous.remove_roles.assert_not_awaited()
    live.remove_roles.assert_not_awaited()
    svc._emit.assert_not_awaited()
    if join is None:
        assert not result
        drop.assert_not_awaited()
    else:
        assert result
        drop.assert_awaited_once_with(7, _DUE)


@pytest.mark.asyncio
@pytest.mark.parametrize("changed", [None, (_JOIN, _DUE.replace(day=2)), (_JOIN.replace(day=2), _DUE)])
async def test_renewal_during_fetch_prevents_removal(monkeypatch, changed):
    role = SimpleNamespace(id=42)
    member = SimpleNamespace(id=5, joined_at=_JOIN, roles=[role], remove_roles=AsyncMock())
    guild = _guild(member, role)
    monkeypatch.setattr(svc.grants_db, "still_expired", AsyncMock(side_effect=[(_JOIN, _DUE), changed]))
    monkeypatch.setattr(svc.grants_db, "delete_grant", AsyncMock())
    assert not await svc._expire(1, 5, guild, 42, 7, _DUE.replace(month=4))
    member.remove_roles.assert_not_awaited()
    svc.grants_db.delete_grant.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [0, 10004])
async def test_unknown_guild_or_generic_not_found_is_not_departure(monkeypatch, code):
    role = SimpleNamespace(id=42)
    member = SimpleNamespace(id=5, joined_at=_JOIN, roles=[role], remove_roles=AsyncMock())
    guild = _guild(member, role)
    guild.fetch_member.side_effect = discord.NotFound(
        SimpleNamespace(status=404, reason="Gone"), {"code": code, "message": "Unavailable"}
    )
    monkeypatch.setattr(svc.grants_db, "still_expired", AsyncMock(return_value=(_JOIN, _DUE)))
    monkeypatch.setattr(svc.grants_db, "delete_grant", AsyncMock())
    assert not await svc._expire(1, 5, guild, 42, 7, _DUE)
    member.remove_roles.assert_not_awaited()
    svc.grants_db.delete_grant.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.usefixtures("dispatch_db")
async def test_removal_racing_a_renewal_reports_divergence(monkeypatch, caplog):
    role = SimpleNamespace(id=42)
    member = SimpleNamespace(id=5, joined_at=_JOIN, roles=[role], remove_roles=AsyncMock())
    guild = _guild(member, role)
    monkeypatch.setattr(svc.grants_db, "still_expired", AsyncMock(return_value=(_JOIN, _DUE)))
    monkeypatch.setattr(svc.grants_db, "delete_grant", AsyncMock(return_value=False))
    monkeypatch.setattr(svc, "_emit", AsyncMock())
    assert not await svc._expire(1, 5, guild, 42, 7, _DUE)
    member.remove_roles.assert_awaited_once()
    svc._emit.assert_awaited_once()
    svc.grants_db.delete_grant.assert_awaited_once_with(7, _DUE)
    assert "timer changed during Discord removal" in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("joined", [None, _DUE, datetime(2026, 3, 1, tzinfo=timezone.utc)])
async def test_cannot_retime_a_held_role_without_a_matching_membership(joined):
    role = SimpleNamespace(id=42, name="VIP")
    member = SimpleNamespace(id=5, roles=[role], joined_at=joined, add_roles=AsyncMock())
    guild = _guild(member, role)
    rows = [{"role_id": 42, "created_at": _JOIN, "expires_at": _DUE}]
    with (
        patch.object(svc.grants_db, "list_for_member", AsyncMock(return_value=rows)),
        patch.object(svc.grants_db, "grant", AsyncMock()) as write,
        patch.object(svc, "_emit", AsyncMock()) as audit,
        pytest.raises(svc.GrantUnavailableError, match="membership"),
    ):
        await svc.grant_temp_role(guild, member, role, seconds=90, actor_id=2)
    write.assert_not_awaited()
    audit.assert_not_awaited()
    member.add_roles.assert_not_awaited()


@pytest.mark.parametrize("origin", [None, _JOIN.replace(tzinfo=None), _JOIN])
async def test_old_membership_timer_never_retimes_or_removes_manual_access(monkeypatch, origin):
    joined = _JOIN.replace(day=10)
    role = SimpleNamespace(id=42, name="VIP")
    member = SimpleNamespace(id=5, joined_at=joined, roles=[role], remove_roles=AsyncMock())
    guild = _guild(member, role)
    timer = {"role_id": 42, "created_at": origin, "expires_at": _DUE}
    monkeypatch.setattr(svc.grants_db, "list_for_member", AsyncMock(return_value=[timer]))
    monkeypatch.setattr(svc.grants_db, "grant", AsyncMock())
    monkeypatch.setattr(svc.grants_db, "still_expired", AsyncMock(return_value=(origin, _DUE)))
    monkeypatch.setattr(svc.grants_db, "delete_grant", AsyncMock(return_value=True))
    monkeypatch.setattr(svc.grants_db, "begin_expiry", AsyncMock(return_value=True))
    monkeypatch.setattr(svc, "_emit", AsyncMock())
    with pytest.raises(svc.GrantUnavailableError, match="membership"):
        await svc.grant_temp_role(guild, member, role, seconds=60, actor_id=2)
    svc.grants_db.grant.assert_not_awaited()
    assert not await svc._expire(1, 5, guild, 42, 7, _DUE)
    if origin is _JOIN:
        svc.grants_db.begin_expiry.assert_awaited_once_with(1, 7, 5, 42, origin, _DUE)
    else:
        svc.grants_db.begin_expiry.assert_not_awaited()
    svc.grants_db.delete_grant.assert_not_awaited()
    member.remove_roles.assert_not_awaited()
    svc._emit.assert_not_awaited()


@pytest.mark.skipif(
    not (os.getenv("GITHUB_ACTIONS") and os.getenv("DATABASE_URL")),
    reason="disposable PostgreSQL role job only",
)
@pytest.mark.parametrize("manually_held", [True, False])
async def test_timer_spanning_rejoin_on_postgres(monkeypatch, manually_held, caplog):
    from datetime import timedelta
    from uuid import uuid4

    from utils import db

    await db.init()
    role = SimpleNamespace(id=42, name="VIP", position=1)
    member = SimpleNamespace(
        id=5, joined_at=_JOIN, roles=[], add_roles=AsyncMock(), remove_roles=AsyncMock()
    )
    guild = _guild(member, role, guild_id=uuid4().int >> 67)
    now = _JOIN + timedelta(days=1)
    monkeypatch.setattr(svc, "_utcnow", lambda: now)
    monkeypatch.setattr(svc, "_emit", AsyncMock())
    try:
        deadline = await svc.grant_temp_role(guild, member, role, seconds=120, actor_id=2)
        old_id = (await svc.grants_db.list_expired(guild.id, deadline))[0]["grant_id"]
        member.joined_at = now + timedelta(seconds=30)
        now += timedelta(seconds=60)
        if manually_held:
            member.roles.append(role)
            assert not await svc.list_active_grants(guild, member.id)
            with pytest.raises(svc.GrantUnavailableError, match="membership"):
                await svc.grant_temp_role(guild, member, role, seconds=60, actor_id=2)
        else:
            # Even the same exact deadline must not let an old callback
            # retire the timer created for the new membership.
            assert await svc.grant_temp_role(guild, member, role, seconds=60, actor_id=2) == deadline
            member.roles.append(role)
            current = (await svc.grants_db.list_expired(guild.id, deadline))[0]["grant_id"]
            assert current != old_id
            assert not await svc.grants_db.delete_grant(old_id, deadline)
            assert not await svc._expire(guild.id, 5, guild, 42, old_id, deadline)
            assert not await svc._expire(guild.id, 6, guild, 42, current, deadline)
            assert not await svc._expire(guild.id, 5, guild, 43, current, deadline)
            assert await svc.grants_db.still_expired(
                guild.id, current, deadline, 5, 42
            ) == (now, deadline)
            now += timedelta(seconds=30)
            assert await svc.grant_temp_role(guild, member, role, seconds=90, actor_id=2) > deadline
            assert not await svc._expire(guild.id, 5, guild, 42, current, deadline)
            assert await svc.grants_db.still_expired(
                guild.id, current, now + timedelta(seconds=90), 5, 42
            ) == (now - timedelta(seconds=30), now + timedelta(seconds=90))
        now += timedelta(hours=1)
        assert await svc.sweep_expired(guild) == int(not manually_held)
        if manually_held:
            assert await svc.sweep_expired(guild) == 0
            warning = f"Temporary grant {old_id} spans a rejoin"
            assert caplog.text.count(warning) == 1
            now += timedelta(hours=1)
            assert await svc.sweep_expired(guild) == 0
            assert caplog.text.count(warning) == 1
            review = await svc.grants_db.list_interrupted(guild.id, 0, 25)
            assert [r["grant_id"] for r in review] == [old_id]
            assert await svc.grants_db.still_expired(
                guild.id, old_id, now, member.id, role.id
            ) == (_JOIN + timedelta(days=1), deadline)
            svc._emit.assert_awaited_once()  # Original grant only.
        else:
            assert not await svc.grants_db.list_for_member(guild.id, member.id)
        assert member.remove_roles.await_count == int(not manually_held)
    finally:
        await svc.grants_db.delete_for_guild(guild.id)


@pytest.mark.parametrize("lost", [False, True])
async def test_rejoin_during_last_timer_read_stops_removal(monkeypatch, lost):
    role = SimpleNamespace(id=42)
    previous = SimpleNamespace(id=5, joined_at=_JOIN, roles=[role], remove_roles=AsyncMock())
    guild = _guild(previous, role)
    current = SimpleNamespace(id=5, joined_at=_DUE, roles=[role], remove_roles=AsyncMock())

    async def lookup(*args):
        if guild.fetch_member.await_count:
            guild.get_member = lambda uid: None if lost else current
        return _JOIN, _DUE

    monkeypatch.setattr(svc.grants_db, "still_expired", lookup)
    monkeypatch.setattr(svc.grants_db, "delete_grant", AsyncMock())
    assert not await svc._expire(1, 5, guild, 42, 7, _DUE)
    previous.remove_roles.assert_not_awaited()
    current.remove_roles.assert_not_awaited()
    svc.grants_db.delete_grant.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("retry", [True, False, OSError("still offline")])
@pytest.mark.usefixtures("dispatch_db")
async def test_cleanup_failure_does_not_repeat_removal_or_skip_next_member(monkeypatch, retry):
    role = SimpleNamespace(id=42)
    members = {
        uid: SimpleNamespace(id=uid, joined_at=_JOIN, roles=[role], remove_roles=AsyncMock())
        for uid in (5, 6)
    }
    guild = _guild(members[5], role)
    guild.get_member = members.get
    guild.fetch_member = AsyncMock(side_effect=members.get)
    rows = [{"grant_id": uid + 2, "member_id": uid, "role_id": 42} for uid in members]
    monkeypatch.setattr(svc.grants_db, "list_expired", AsyncMock(return_value=rows))
    monkeypatch.setattr(svc.grants_db, "still_expired", AsyncMock(return_value=(_JOIN, _DUE)))
    drop = AsyncMock(side_effect=[OSError("cleanup"), retry, True])
    monkeypatch.setattr(svc.grants_db, "delete_grant", drop)
    monkeypatch.setattr(svc, "_emit", AsyncMock())
    assert await svc.sweep_expired(guild) == (2 if retry is True else 1)
    assert [attempt.args for attempt in drop.await_args_list] == [(7, _DUE), (7, _DUE), (8, _DUE)]
    for member in members.values():
        member.remove_roles.assert_awaited_once()
    assert svc._emit.await_count == 2
    warning = svc._emit.await_args_list[0].kwargs["new_value"]
    assert (warning is None) == (retry is True)


@pytest.mark.asyncio
@pytest.mark.usefixtures("dispatch_db")
async def test_confirmed_expiry_audited_even_if_timer_cleanup_raises(monkeypatch):
    role = SimpleNamespace(id=42)
    member = SimpleNamespace(id=5, joined_at=_JOIN, roles=[role], remove_roles=AsyncMock())
    guild = _guild(member, role)
    monkeypatch.setattr(svc.grants_db, "still_expired", AsyncMock(return_value=(_JOIN, _DUE)))
    drop = AsyncMock(side_effect=[OSError("cleanup"), OSError("cleanup"), True])
    monkeypatch.setattr(svc.grants_db, "delete_grant", drop)
    monkeypatch.setattr(svc, "_emit", AsyncMock())
    with pytest.raises(OSError, match="cleanup"):
        await svc._expire(1, 5, guild, 42, 7, _DUE)
    member.roles.clear()
    assert await svc._expire(1, 5, guild, 42, 7, _DUE)
    member.remove_roles.assert_awaited_once()
    svc._emit.assert_awaited_once()
    assert svc._emit.await_args.kwargs["mutation_type"] == "expire_temp_role"
    assert "cleanup" in svc._emit.await_args.kwargs["new_value"]


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["ready", "undelivered", "failure"])
@pytest.mark.usefixtures("dispatch_db")
async def test_blocked_expiry_staff_notice_bounded_and_separate_from_mutations(monkeypatch, route):
    from services import server_logging
    from datetime import timedelta

    role = SimpleNamespace(id=42)
    member = SimpleNamespace(id=1234567, joined_at=_JOIN, roles=[role], remove_roles=AsyncMock(side_effect=_forbidden()))
    from collections import OrderedDict
    monkeypatch.setattr(svc, "_last_denial", OrderedDict())
    guild = _guild(member, role, guild_id=8661)
    guild.me.guild_permissions.manage_roles = False
    expired = [{"grant_id": 7, "member_id": member.id, "role_id": 42}]
    clock = _DUE
    monkeypatch.setattr(svc, "_utcnow", lambda: clock)
    monkeypatch.setattr(svc.grants_db, "list_expired", AsyncMock(return_value=expired))
    monkeypatch.setattr(svc.grants_db, "still_expired", AsyncMock(return_value=(_JOIN, _DUE)))
    monkeypatch.setattr(svc.grants_db, "delete_grant", AsyncMock(return_value=True))
    monkeypatch.setattr(svc, "_emit", AsyncMock())
    notice = AsyncMock(side_effect=OSError("offline") if route == "failure" else None, return_value=route == "ready")
    monkeypatch.setattr(server_logging, "log_audit_event", notice)
    for _ in range(2):
        assert await svc.sweep_expired(guild) == 0
    notice.assert_awaited_once()
    assert "Manage Roles" in notice.await_args.kwargs["new_value"]
    assert notice.await_args.kwargs["allow_create"] is False
    assert str(member.id) not in str(notice.await_args.kwargs)
    clock += timedelta(hours=1)
    assert await svc.sweep_expired(guild) == 0
    assert notice.await_count == 2
    svc._emit.assert_not_awaited()
    svc.grants_db.delete_grant.assert_not_awaited()
    member.remove_roles.assert_not_awaited()
    svc.grants_db.begin_expiry.assert_not_awaited()
    guild.me.guild_permissions.manage_roles = True
    member.remove_roles.side_effect = None
    assert await svc.sweep_expired(guild) == 1
    svc._emit.assert_awaited_once()


@pytest.mark.asyncio
async def test_denial_warning_cannot_create_a_missing_audit_channel(monkeypatch):
    from services import server_logging

    monkeypatch.setattr(server_logging, "is_enabled", AsyncMock(return_value=True))
    monkeypatch.setattr(server_logging, "resolve_log_channel", AsyncMock(return_value=None))
    monkeypatch.setattr(server_logging, "auto_create_enabled", AsyncMock(return_value=True))
    monkeypatch.setattr(server_logging, "ensure_log_channel", AsyncMock(return_value=None))
    guild = SimpleNamespace(id=7777)
    from collections import OrderedDict
    monkeypatch.setattr(svc, "_last_denial", OrderedDict())
    await svc._report_denied(guild, 2, _DUE)
    server_logging.resolve_log_channel.assert_awaited_once_with(guild, "audit")
    server_logging.ensure_log_channel.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["cleanup", "crash", "timeout", "lost_begin", "forbidden"])
async def test_moderator_regrant_survives_interrupted_expiry(monkeypatch, failure):
    import asyncio

    role = SimpleNamespace(id=42)
    member = SimpleNamespace(id=5, joined_at=_JOIN, roles=[role])
    guild = _guild(member, role)
    dispatched = False

    async def begin(*args):
        nonlocal dispatched
        if dispatched:
            return False
        dispatched = True
        if failure == "lost_begin":
            raise OSError("lost write receipt")
        return True

    async def remove(*args, **kwargs):
        member.roles.clear()
        if failure == "crash":
            raise asyncio.CancelledError
        if failure == "forbidden":
            raise _forbidden()
        if failure == "timeout":
            raise OSError("lost Discord receipt")

    member.remove_roles = AsyncMock(side_effect=remove)
    monkeypatch.setattr(svc.grants_db, "begin_expiry", begin)
    monkeypatch.setattr(svc.grants_db, "still_expired", AsyncMock(return_value=(_JOIN, _DUE)))
    monkeypatch.setattr(svc.grants_db, "delete_grant", AsyncMock(side_effect=OSError("cleanup")))
    monkeypatch.setattr(svc, "_emit", AsyncMock())

    if failure in ("timeout", "forbidden"):
        assert not await svc._expire(1, 5, guild, 42, 7, _DUE)
    else:
        with pytest.raises(asyncio.CancelledError if failure == "crash" else OSError):
            await svc._expire(1, 5, guild, 42, 7, _DUE)
    # A moderator restored the role. The next worker has only durable state.
    member.roles[:] = [role]
    monkeypatch.setattr(svc.grants_db, "delete_grant", AsyncMock(return_value=True))
    assert not await svc._expire(1, 5, guild, 42, 7, _DUE)
    assert member.roles == [role]
    assert member.remove_roles.await_count == int(failure != "lost_begin")
    svc.grants_db.delete_grant.assert_not_awaited()


@pytest.mark.skipif(
    not (os.getenv("GITHUB_ACTIONS") and os.getenv("DATABASE_URL")),
    reason="disposable PostgreSQL role job only",
)
async def test_expiry_dispatch_replay_on_postgres(monkeypatch):
    import asyncio
    from uuid import uuid4

    from utils import db

    await db.init()
    role = SimpleNamespace(id=42, name="VIP", position=1)
    member = SimpleNamespace(id=5, joined_at=_JOIN, roles=[role], remove_roles=AsyncMock())
    guild = _guild(member, role, guild_id=uuid4().int >> 67)
    monkeypatch.setattr(svc, "_emit", AsyncMock())
    try:
        await svc.grants_db.grant(guild.id, 5, 42, _DUE, observed_at=_JOIN)
        grant_id = (await svc.grants_db.list_expired(guild.id, _DUE))[0]["grant_id"]
        args = guild.id, grant_id, 5, 42, _JOIN, _DUE
        assert not await svc.grants_db.begin_expiry(*args[:-1], _DUE.replace(day=2))
        assert not await svc.grants_db.begin_expiry(guild.id, grant_id, 5, 43, _JOIN, _DUE)
        wins = await asyncio.gather(*(svc.grants_db.begin_expiry(*args) for _ in range(2)))
        assert sorted(wins) == [False, True]
        with pytest.raises(RuntimeError, match="requires review"):
            await svc.grants_db.grant(guild.id, 5, 42, _DUE.replace(day=2))
        with pytest.raises(svc.GrantUnavailableError, match="previous removal"):
            await svc.grant_temp_role(guild, member, role, seconds=60, actor_id=2)
        assert not await svc._expire(guild.id, 5, guild, 42, grant_id, _DUE)
        member.remove_roles.assert_not_awaited()
        member.roles.clear()
        assert await svc._expire(guild.id, 5, guild, 42, grant_id, _DUE)
        await svc.grants_db.grant(guild.id, 5, 42, _DUE, observed_at=_JOIN)
        member.roles.append(role)
        grant_id = (await svc.grants_db.list_expired(guild.id, _DUE))[0]["grant_id"]
        with monkeypatch.context() as m:
            m.setattr(svc.grants_db, "delete_grant", AsyncMock(side_effect=OSError))
            with pytest.raises(OSError):
                await svc._expire(guild.id, 5, guild, 42, grant_id, _DUE)
        # Simulate a moderator regrant after cleanup failed twice.
        assert not await svc._expire(guild.id, 5, guild, 42, grant_id, _DUE)
        member.remove_roles.assert_awaited_once()
        member.roles.clear()
        assert await svc._expire(guild.id, 5, guild, 42, grant_id, _DUE)
        assert not await svc.grants_db.list_for_member(guild.id, 5)
    finally:
        await svc.grants_db.remove(guild.id, member.id, role.id)


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["membership", "permission", "removed", "added"])
async def test_member_changes_during_dispatch_claim(monkeypatch, change):
    role = SimpleNamespace(id=42)
    member = SimpleNamespace(id=5, joined_at=_JOIN, roles=[role], remove_roles=AsyncMock())
    guild = _guild(member, role)

    cached = SimpleNamespace(id=5, joined_at=_JOIN, roles=[] if change == "added" else [role])
    guild.get_member = lambda uid: cached

    async def begin(*args):
        assert args == (1, 7, 5, 42, _JOIN, _DUE)
        if change == "membership":
            member.joined_at = _DUE
        elif change == "permission":
            guild.me.guild_permissions.manage_roles = False
        elif change == "removed":
            cached.roles.clear()
        else:
            cached.roles.append(role)
        return True

    monkeypatch.setattr(svc.grants_db, "still_expired", AsyncMock(return_value=(_JOIN, _DUE)))
    monkeypatch.setattr(svc.grants_db, "begin_expiry", begin)
    assert not await svc._expire(1, 5, guild, 42, 7, _DUE)
    member.remove_roles.assert_not_awaited()


@pytest.mark.asyncio
async def test_interrupted_removal_warns_staff_without_replay(monkeypatch):
    from collections import OrderedDict

    from services import server_logging

    role = SimpleNamespace(id=42)
    member = SimpleNamespace(id=1234567, joined_at=_JOIN, roles=[role], remove_roles=AsyncMock())
    guild = _guild(member, role)
    rows = [{"grant_id": 7, "member_id": member.id, "role_id": 42, "expiry_started_at": _DUE}]
    monkeypatch.setattr(svc, "_last_denial", OrderedDict())
    monkeypatch.setattr(svc.grants_db, "list_expired", AsyncMock(return_value=rows))
    monkeypatch.setattr(svc.grants_db, "still_expired", AsyncMock(return_value=(_JOIN, _DUE)))
    monkeypatch.setattr(svc.grants_db, "begin_expiry", AsyncMock(return_value=False))
    notice = AsyncMock(return_value=True)
    monkeypatch.setattr(server_logging, "log_audit_event", notice)
    for _ in range(2):
        assert await svc.sweep_expired(guild) == 0
    member.remove_roles.assert_not_awaited()
    notice.assert_awaited_once()
    assert "paused retries" in notice.await_args.kwargs["new_value"]
    assert str(member.id) not in str(notice.await_args.kwargs)
    assert notice.await_args.kwargs["allow_create"] is False
