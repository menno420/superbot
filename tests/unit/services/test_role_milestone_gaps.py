"""A skipped milestone is never evidence for a different reward."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import role_automation as time_roles, xp_role_sync as xp
from utils.db import roles as roles_db


def _case(days):
    now = datetime(2026, 12, 31, tzinfo=timezone.utc)
    guild = SimpleNamespace(
        id=987,
        unavailable=False,
        roles=[SimpleNamespace(id=i, name=str(i)) for i in (5, 10, 11, 20)],
    )
    member = SimpleNamespace(
        id=99,
        roles=[],
        guild=guild,
        display_name="Test",
        joined_at=now - timedelta(days=days),
    )
    guild.members = [member]
    guild.fetch_member = AsyncMock(return_value=member)
    guild.get_role = {r.id: r for r in guild.roles}.get
    return guild, member, now


@pytest.mark.parametrize("single", [True, False])
@pytest.mark.parametrize("ids", [(None,), (404,), (10, 10), (10, 11)])
@pytest.mark.parametrize("days,expected", [(5, 5), (10, None), (11, None), (20, 20)])
def test_time_gap_is_local(single, ids, days, expected):
    guild, member, now = _case(days)
    member.roles = [guild.get_role(5)]
    tier = time_roles.RoleThreshold
    tiers = (tier("5", 5, 5), *(tier("10", 10, i) for i in ids), tier("20", 20, 20))
    linked = time_roles.linked_time_tiers(tiers)
    kwargs = dict(time_schedule=tiers, now=now, timed=frozenset({(99, 5)}))
    if single:
        plan = time_roles.explain_assignment_for(guild, member, linked, **kwargs)
    else:
        plan = next(iter(time_roles.compute_assignments(guild, linked, **kwargs)), None)
    if expected is None:
        assert plan is None
    else:
        assert plan.add_role_id == expected
        assert not plan.remove_role_ids


@pytest.mark.asyncio
async def test_time_edit_during_discord_read_stops_dispatch(monkeypatch):
    guild, member, now = _case(10)
    tiers = (time_roles.RoleThreshold("10", 10, 10),)
    plan = time_roles.explain_assignment_for(
        guild, member, tiers, now=now, time_schedule=tiers
    )
    assert plan is not None
    monkeypatch.setattr(time_roles.resources, "resolve_member", lambda *_: member)
    monkeypatch.setattr(time_roles, "_blocking_verdict", lambda *_: None)
    rows = [dict(role_name="10", days_required=10, role_id=10)]
    monkeypatch.setattr(roles_db, "get_role_thresholds", AsyncMock(return_value=rows))

    async def edited(_uid):
        rows[0]["days_required"] = 20
        return member

    assert await time_roles._verified_member(guild, plan) is member
    guild.fetch_member.side_effect = edited
    refusal = await time_roles._verified_member(guild, plan)
    assert refusal.code == "rule_changed"


@pytest.mark.parametrize("ids", [(None,), (404,), (10, 10), (10, 11), (10, None)])
@pytest.mark.parametrize("reverse", [True, False])
def test_single_xp_multi_level_crossing_and_import_do_not_substitute(ids, reverse):
    guild, member, _ = _case(10)
    rows = [dict(role_id=5, level_required=5)]
    rows.extend(dict(role_id=i, level_required=10) for i in ids)
    if reverse:
        rows.reverse()
    assert xp._live_tiers(guild, rows, 10, 4, stack=False) == []
    assert (
        xp.plan_level_role_assignments(
            guild,
            member,
            10,
            stack=False,
            xp_roles=rows,
            exempt_xp_ids=frozenset(),
            reason="import",
        )
        == []
    )


@pytest.mark.parametrize("stack", [True, False])
def test_import_excludes_duplicate_ids_but_grants_valid_winner(stack):
    guild, member, _ = _case(10)
    rows = [dict(role_id=i, level_required=i) for i in (5, 5, 10)]
    plans = xp.plan_level_role_assignments(
        guild,
        member,
        10,
        stack=stack,
        xp_roles=rows,
        exempt_xp_ids=frozenset(),
        reason="import",
    )
    assert [p.add_role_id for p in plans] == [10]
    assert not plans[0].remove_role_ids
