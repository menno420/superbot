"""Phase 9h / Track 7 PR 20 — role_automation service tests.

Pins:

* ``compute_assignments`` produces no mutations (pure read).
* The decision logic respects the documented invariants:
  - Skip bots / skip members in skip-role list / skip joined_at=None.
  - Never demote: a member at a higher tier stays put.
  - Promote when days_in_guild crosses the next threshold.
* ``explain_assignment_for`` returns deterministic per-member
  reasoning.
* ``check_preflight`` flags missing manage_roles, missing roles,
  and hierarchy blockers (roles >= bot's top role position).
* ``apply`` calls ``member.add_roles`` / ``member.remove_roles``
  per assignment when not dry-run; emits one
  ``audit.action_recorded`` event per change.
* ``apply(dry_run=True)`` performs no Discord side effects and no
  audit emit.
* A raising ``add_roles`` is isolated — the rest of the batch
  continues, failure counter increments.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
import pytest

from services.role_automation import (
    FORBIDDEN,
    NOT_FOUND,
    UNKNOWN,
    ApplyError,
    ApplyResult,
    Assignment,
    PreflightResult,
    RoleThreshold,
    _classify_exception,
    apply,
    check_preflight,
    compute_assignments,
    explain_assignment_for,
    summarize_failures,
)
from utils.member_turns import one_at_a_time
from utils.role_feasibility import ABOVE_BOT, BOT_MISSING_MANAGE_ROLES


def _role(rid: int, name: str, position: int = 1):
    return SimpleNamespace(id=rid, name=name, position=position)


def _member(
    *,
    mid: int,
    display: str,
    roles=(),
    joined_days_ago: int | None = None,
    is_bot: bool = False,
):
    joined_at = (
        datetime.now(tz=timezone.utc) - timedelta(days=joined_days_ago)
        if joined_days_ago is not None
        else None
    )
    async def add(*new, **kwargs):
        for role in new:
            if role.id not in {r.id for r in member.roles}:
                member.roles.append(role)

    async def remove(*old, **kwargs):
        removed = {r.id for r in old}
        member.roles[:] = [r for r in member.roles if r.id not in removed]

    member = SimpleNamespace(
        id=mid,
        display_name=display,
        roles=list(roles),
        joined_at=joined_at,
        bot=is_bot,
        add_roles=AsyncMock(side_effect=add),
        remove_roles=AsyncMock(side_effect=remove),
    )
    return member


def _guild(
    *,
    roles=(),
    members=(),
    me=None,
    guild_id: int = 1,
):
    guild = SimpleNamespace(
        id=guild_id,
        roles=list(roles),
        members=list(members),
        unavailable=False,
        me=me,
    )
    guild.get_member = lambda uid: next((m for m in guild.members if m.id == uid), None)
    for member in members:
        member.guild = guild
    guild.fetch_member = AsyncMock(side_effect=lambda uid: guild.get_member(uid))
    return guild


def _me_member(*, manage_roles: bool = True, top_position: int = 10):
    return SimpleNamespace(
        guild_permissions=SimpleNamespace(manage_roles=manage_roles),
        top_role=SimpleNamespace(position=top_position),
    )


# ---------------------------------------------------------------------------
# compute_assignments
# ---------------------------------------------------------------------------


def test_compute_assignments_empty_thresholds_returns_empty():
    g = _guild(members=[_member(mid=1, display="a", joined_days_ago=100)])
    assert compute_assignments(g, []) == ()


def test_compute_assignments_skips_bots_and_missing_joined_at():
    threshold_role = _role(100, "Veteran")
    g = _guild(
        roles=[threshold_role],
        members=[
            _member(mid=1, display="bot", joined_days_ago=100, is_bot=True),
            _member(mid=2, display="ghost"),  # no joined_at
        ],
    )
    plans = compute_assignments(
        g,
        [RoleThreshold("Veteran", 30)],
    )
    assert plans == ()


def test_compute_assignments_skips_members_with_time_exempt_role():
    admin = _role(99, "Admin")
    threshold_role = _role(100, "Veteran")
    member = _member(
        mid=1,
        display="adminuser",
        roles=[admin],
        joined_days_ago=100,
    )
    g = _guild(roles=[admin, threshold_role], members=[member])
    plans = compute_assignments(
        g,
        [RoleThreshold("Veteran", 30)],
        exempt_role_ids=frozenset({99}),  # Admin role id is time-exempt
    )
    assert plans == ()


def test_compute_assignments_keeps_previous_tier_when_stacking():
    """With keep_previous_tier=True (time_roles_stack ON), promotion adds the
    new tier but does NOT remove the previous one.
    """
    veteran = _role(100, "Veteran", position=2)
    legendary = _role(101, "Legendary", position=3)
    member = _member(
        mid=1,
        display="u1",
        roles=[veteran],
        joined_days_ago=120,
    )
    g = _guild(roles=[veteran, legendary], members=[member])
    plans = compute_assignments(
        g,
        [
            RoleThreshold("Veteran", 30),
            RoleThreshold("Legendary", 90),
        ],
        keep_previous_tier=True,
    )
    assert len(plans) == 1
    assert plans[0].add_role_name == "Legendary"
    assert plans[0].remove_role_names == ()  # Veteran kept (stacking on)


def test_compute_assignments_promotes_member_who_crosses_threshold():
    veteran = _role(100, "Veteran")
    g = _guild(
        roles=[veteran],
        members=[_member(mid=1, display="u1", joined_days_ago=45)],
    )
    plans = compute_assignments(
        g,
        [RoleThreshold("Veteran", 30)],
    )
    assert len(plans) == 1
    assert plans[0].add_role_id == 100
    assert plans[0].add_role_name == "Veteran"
    assert plans[0].remove_role_ids == ()


def test_compute_assignments_never_demotes():
    veteran = _role(100, "Veteran", position=2)
    legendary = _role(101, "Legendary", position=3)
    member = _member(
        mid=1,
        display="u1",
        roles=[legendary],
        joined_days_ago=45,
    )
    g = _guild(roles=[veteran, legendary], members=[member])
    plans = compute_assignments(
        g,
        [
            RoleThreshold("Veteran", 30),
            RoleThreshold("Legendary", 90),
        ],
    )
    # 45 days isn't enough for Legendary, but member already has it
    # — never demote.
    assert plans == ()


def test_compute_assignments_emits_remove_when_promoting():
    veteran = _role(100, "Veteran", position=2)
    legendary = _role(101, "Legendary", position=3)
    member = _member(
        mid=1,
        display="u1",
        roles=[veteran],
        joined_days_ago=120,
    )
    g = _guild(roles=[veteran, legendary], members=[member])
    plans = compute_assignments(
        g,
        [
            RoleThreshold("Veteran", 30),
            RoleThreshold("Legendary", 90),
        ],
    )
    assert len(plans) == 1
    assert plans[0].add_role_name == "Legendary"
    assert plans[0].remove_role_names == ("Veteran",)


def test_compute_assignments_resolves_tier_by_role_id_after_rename():
    """PR6 id-first: a threshold keyed by role_id survives a role rename.

    The row still stores the old name, but the role (id 100) was renamed to
    "NewName"; resolution is id-first, so the tier resolves to the renamed role
    and assigns it under its current name.
    """
    renamed = _role(100, "NewName")
    member = _member(mid=1, display="u1", joined_days_ago=45)
    g = _guild(roles=[renamed], members=[member])
    plans = compute_assignments(g, [RoleThreshold("OldName", 30, role_id=100)])
    assert len(plans) == 1
    assert plans[0].add_role_id == 100
    assert plans[0].add_role_name == "NewName"


def test_compute_assignments_drops_tier_whose_role_is_gone():
    """A threshold whose role resolves by neither id nor name is dropped."""
    member = _member(mid=1, display="u1", joined_days_ago=45)
    g = _guild(roles=[], members=[member])
    plans = compute_assignments(g, [RoleThreshold("Ghost", 30, role_id=999)])
    assert plans == ()


def test_explain_assignment_for_returns_per_member_plan():
    veteran = _role(100, "Veteran")
    target = _member(mid=42, display="u42", joined_days_ago=60)
    g = _guild(
        roles=[veteran],
        members=[
            _member(mid=1, display="x", joined_days_ago=10),
            target,
        ],
    )
    plan = explain_assignment_for(g, target, [RoleThreshold("Veteran", 30)])
    assert plan is not None
    assert plan.member_id == 42
    assert "Veteran" in plan.reason


def test_explain_assignment_for_returns_none_when_no_change_needed():
    veteran = _role(100, "Veteran")
    target = _member(
        mid=42,
        display="u42",
        roles=[veteran],
        joined_days_ago=60,
    )
    g = _guild(roles=[veteran], members=[target])
    plan = explain_assignment_for(g, target, [RoleThreshold("Veteran", 30)])
    assert plan is None


# ---------------------------------------------------------------------------
# check_preflight
# ---------------------------------------------------------------------------


def test_preflight_flags_missing_manage_roles():
    veteran = _role(100, "Veteran", position=5)
    g = _guild(
        roles=[veteran],
        me=_me_member(manage_roles=False, top_position=10),
    )
    result = check_preflight(g, [RoleThreshold("Veteran", 30)])
    assert result.bot_has_manage_roles is False
    assert result.ok is False


def test_preflight_flags_missing_role():
    g = _guild(
        roles=[],  # progression role absent
        me=_me_member(),
    )
    result = check_preflight(g, [RoleThreshold("Veteran", 30)])
    assert "Veteran" in result.missing_roles
    assert result.ok is False


def test_preflight_flags_hierarchy_blocker():
    above_bot = _role(100, "Veteran", position=20)  # above bot's 10
    g = _guild(roles=[above_bot], me=_me_member(top_position=10))
    result = check_preflight(g, [RoleThreshold("Veteran", 30)])
    assert "Veteran" in result.hierarchy_blockers
    assert result.ok is False


def test_preflight_ok_when_all_clear():
    veteran = _role(100, "Veteran", position=5)
    g = _guild(roles=[veteran], me=_me_member(top_position=10))
    result = check_preflight(g, [RoleThreshold("Veteran", 30)])
    assert result.ok is True


# ---------------------------------------------------------------------------
# apply
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _timer_store(monkeypatch):
    now = datetime.now(timezone.utc)
    rows = [
        {"role_id": rid, "created_at": now - timedelta(days=1), "expires_at": now}
        for rid in (1, 2, 42)
    ]
    monkeypatch.setattr("utils.db.role_grants.list_for_member", AsyncMock(return_value=rows))
    monkeypatch.setattr("utils.db.role_grants.timed_roles", AsyncMock(return_value=frozenset()))
    monkeypatch.setattr("utils.db.role_grants.remove", AsyncMock(return_value=frozenset()))


@pytest.mark.asyncio
async def test_apply_dry_run_does_not_touch_members():
    veteran = _role(100, "Veteran")
    member = _member(mid=1, display="u1", joined_days_ago=60)
    g = _guild(roles=[veteran], members=[member])
    plans = compute_assignments(g, [RoleThreshold("Veteran", 30)])
    result = await apply(g, plans, dry_run=True)
    assert isinstance(result, ApplyResult)
    assert result.skipped == len(plans)
    member.add_roles.assert_not_awaited()
    member.remove_roles.assert_not_awaited()


@pytest.mark.asyncio
async def test_apply_calls_add_roles_for_promotions():
    veteran = _role(100, "Veteran")
    member = _member(mid=1, display="u1", joined_days_ago=60)
    g = _guild(roles=[veteran], members=[member])
    plans = compute_assignments(g, [RoleThreshold("Veteran", 30)])
    with patch(
        "services.role_automation.emit_audit_action",
        new_callable=AsyncMock,
    ) as emit_mock:
        result = await apply(g, plans)
    member.add_roles.assert_awaited_once()
    assert result.succeeded == 1
    g.fetch_member.assert_awaited_once_with(member.id)
    emit_mock.assert_awaited()


@pytest.mark.asyncio
async def test_apply_isolates_per_member_failures():
    veteran = _role(100, "Veteran")
    ok = _member(mid=1, display="ok", joined_days_ago=60)
    bad = _member(mid=2, display="bad", joined_days_ago=60)
    bad.add_roles = AsyncMock(side_effect=RuntimeError("hierarchy"))
    g = _guild(roles=[veteran], members=[ok, bad])
    plans = compute_assignments(g, [RoleThreshold("Veteran", 30)])
    with patch(
        "services.role_automation.emit_audit_action",
        new_callable=AsyncMock,
    ):
        result = await apply(g, plans)
    ok.add_roles.assert_awaited_once()
    assert result.succeeded == 1
    assert result.failed == 1
    assert any("hierarchy" in e for e in result.errors)


@pytest.mark.asyncio
async def test_apply_emits_one_audit_event_per_change():
    veteran = _role(100, "Veteran", position=2)
    legendary = _role(101, "Legendary", position=3)
    member = _member(
        mid=1,
        display="u1",
        roles=[veteran],
        joined_days_ago=120,
    )
    g = _guild(roles=[veteran, legendary], members=[member])
    plans = compute_assignments(
        g,
        [
            RoleThreshold("Veteran", 30),
            RoleThreshold("Legendary", 90),
        ],
    )
    assert len(plans) == 1
    with patch(
        "services.role_automation.emit_audit_action",
        new_callable=AsyncMock,
    ) as emit_mock:
        await apply(g, plans)
    # Promote = 1 remove + 1 add = 2 audit events
    assert emit_mock.await_count == 2


# ---------------------------------------------------------------------------
# check_preflight — id-first parity (must match compute_assignments / apply)
# ---------------------------------------------------------------------------


def test_preflight_resolves_role_by_id_after_rename():
    """A threshold carrying a persisted role_id must NOT report 'missing' when
    the role was renamed — preflight has to resolve id-first like the assignment
    path, or it diverges from what apply() can actually do.
    """
    renamed = _role(100, "NewName", position=5)
    g = _guild(roles=[renamed], me=_me_member(top_position=10))
    result = check_preflight(g, [RoleThreshold("OldName", 30, role_id=100)])
    assert result.missing_roles == ()  # resolved by id, not flagged missing
    assert result.ok is True


def test_preflight_tied_position_role_after_bot_is_not_blocked():
    """A threshold role sharing the bot's top-role position but created later
    (larger id) is BELOW the bot per Discord's (position, id) ordering — it must
    not be reported as a hierarchy blocker. Raw `position >=` wrongly flagged it
    (every role at position 1 — the live test-guild state).
    """
    me = SimpleNamespace(
        guild_permissions=SimpleNamespace(manage_roles=True),
        top_role=SimpleNamespace(position=1, id=100),
    )
    role = _role(200, "testrole2", position=1)  # same pos, newer id → below bot
    g = _guild(roles=[role], me=me)
    result = check_preflight(g, [RoleThreshold("testrole2", 30, role_id=200)])
    assert result.hierarchy_blockers == ()
    assert result.ok is True


# ---------------------------------------------------------------------------
# apply — preflight guard + failure classification (the 26-errors fix)
# ---------------------------------------------------------------------------


def _forbidden() -> discord.Forbidden:
    resp = SimpleNamespace(status=403, reason="Forbidden")
    return discord.Forbidden(resp, "Missing Permissions")


@pytest.mark.asyncio
async def test_apply_blocks_entire_batch_when_bot_lacks_manage_roles():
    """No Manage Roles ⇒ every member would 403. apply() must detect it ONCE,
    skip the batch, and classify each failure — never call Discord, never emit
    one ERROR traceback per member (the health-flooding shape).
    """
    veteran = _role(100, "Veteran", position=5)
    members = [
        _member(mid=i, display=f"u{i}", joined_days_ago=60) for i in (1, 2, 3)
    ]
    g = _guild(
        roles=[veteran],
        members=members,
        me=_me_member(manage_roles=False, top_position=10),
    )
    plans = compute_assignments(g, [RoleThreshold("Veteran", 30)])
    assert len(plans) == 3
    with patch(
        "services.role_automation.emit_audit_action",
        new_callable=AsyncMock,
    ):
        result = await apply(g, plans)
    assert result.succeeded == 0
    assert result.failed == 3
    assert result.failure_counts() == {BOT_MISSING_MANAGE_ROLES: 3}
    for m in members:
        m.add_roles.assert_not_awaited()
        m.remove_roles.assert_not_awaited()


@pytest.mark.asyncio
async def test_apply_does_not_preempt_tied_position_manageable_role():
    """Regression: a role at the bot's top-role position but created later (larger
    id) is manageable, so apply() must NOT pre-empt it. Before the (position, id)
    tiebreak fix the raw `position >=` check skipped it as ABOVE_BOT — silently
    dropping a legitimate assignment.
    """
    role = _role(200, "testrole2", position=1)
    member = _member(mid=1, display="u1", joined_days_ago=60)
    me = SimpleNamespace(
        guild_permissions=SimpleNamespace(manage_roles=True),
        top_role=SimpleNamespace(position=1, id=100),
    )
    g = _guild(roles=[role], members=[member], me=me)
    plans = compute_assignments(g, [RoleThreshold("testrole2", 30, role_id=200)])
    assert len(plans) == 1
    with patch(
        "services.role_automation.emit_audit_action",
        new_callable=AsyncMock,
    ):
        result = await apply(g, plans)
    member.add_roles.assert_awaited_once()  # actually assigned, not pre-empted
    assert result.succeeded == 1
    assert result.failed == 0


@pytest.mark.asyncio
async def test_apply_skips_role_above_bot_without_calling_discord():
    """A progression role at/above the bot's top role is pre-empted per-member
    with an ABOVE_BOT failure instead of a raised 403.
    """
    above = _role(100, "Veteran", position=20)  # above the bot's top (10)
    member = _member(mid=1, display="u1", joined_days_ago=60)
    g = _guild(roles=[above], members=[member], me=_me_member(top_position=10))
    plans = compute_assignments(g, [RoleThreshold("Veteran", 30)])
    assert len(plans) == 1
    with patch(
        "services.role_automation.emit_audit_action",
        new_callable=AsyncMock,
    ):
        result = await apply(g, plans)
    assert result.succeeded == 0
    assert result.failed == 1
    assert result.failures[0].code == ABOVE_BOT
    assert result.failures[0].phase == "preflight"
    member.add_roles.assert_not_awaited()


@pytest.mark.asyncio
async def test_apply_classifies_forbidden_raised_during_mutation():
    """A Forbidden that slips past the precheck (e.g. integration-managed
    target) is classified FORBIDDEN, not the catch-all UNKNOWN.
    """
    veteran = _role(100, "Veteran", position=5)
    member = _member(mid=1, display="u1", joined_days_ago=60)
    member.add_roles = AsyncMock(side_effect=_forbidden())
    g = _guild(roles=[veteran], members=[member], me=_me_member(top_position=10))
    plans = compute_assignments(g, [RoleThreshold("Veteran", 30)])
    with patch(
        "services.role_automation.emit_audit_action",
        new_callable=AsyncMock,
    ):
        result = await apply(g, plans)
    assert result.failed == 1
    assert result.failures[0].code == FORBIDDEN
    assert result.failures[0].phase == "mutate"


def test_classify_exception_maps_discord_errors():
    """Predictable Discord errors are 'expected' (warn, stay out of ERROR
    health); anything else is unexpected (ERROR + traceback).
    """
    assert _classify_exception(_forbidden()) == (FORBIDDEN, False)
    assert _classify_exception(RuntimeError("boom")) == (UNKNOWN, True)


def test_apply_result_errors_property_and_failure_counts():
    """The structured ``failures`` drives both the back-compat ``errors`` strings
    and the grouped ``failure_counts`` / ``summarize_failures`` operator surface.
    """
    failures = (
        ApplyError(1, "preflight", BOT_MISSING_MANAGE_ROLES, "no perms"),
        ApplyError(2, "preflight", BOT_MISSING_MANAGE_ROLES, "no perms"),
        ApplyError(3, "mutate", UNKNOWN, "boom"),
    )
    r = ApplyResult(attempted=3, failed=3, failures=failures)
    assert r.failure_counts() == {BOT_MISSING_MANAGE_ROLES: 2, UNKNOWN: 1}
    assert "member 3: boom" in r.errors
    # Busiest cause first, human-labelled.
    assert summarize_failures(r) == "missing Manage Roles: 2, unexpected error: 1"
    assert summarize_failures(ApplyResult()) == ""


def test_time_tier_never_retargets_a_recreated_or_ambiguous_role():
    member = _member(mid=1, display="u", joined_days_ago=60)
    guild = _guild(roles=[_role(101, "Crew")], members=[member], me=_me_member())
    deleted = RoleThreshold("Crew", 30, role_id=100)
    assert compute_assignments(guild, [deleted]) == ()
    assert check_preflight(guild, [deleted]).missing_roles == ("Crew",)

    guild.roles.append(_role(102, "crew "))
    legacy = RoleThreshold("Crew", 30)
    assert compute_assignments(guild, [legacy]) == ()
    assert check_preflight(guild, [legacy]).missing_roles == ("Crew",)


def test_promotion_preserves_unrelated_same_name_menu_role():
    menu, early, late = (_role(n, "Crew") for n in (100, 101, 102))
    member = _member(mid=1, display="u", roles=[menu], joined_days_ago=60)
    guild = _guild(roles=[menu, early, late], members=[member])
    tiers = [RoleThreshold("Crew", 30, 101), RoleThreshold("Crew", 90, 102)]
    (plan,) = compute_assignments(guild, tiers)
    assert plan.add_role_id == early.id
    assert plan.remove_role_ids == ()


@pytest.mark.asyncio
async def test_failed_or_deleted_promotion_preserves_old_tier():
    old, new = _role(100, "Crew"), _role(101, "Veteran")
    member = _member(mid=1, display="u", roles=[old], joined_days_ago=60)
    guild = _guild(roles=[old, new], members=[member])
    tiers = [RoleThreshold("Crew", 1), RoleThreshold("Veteran", 30)]
    plans = compute_assignments(guild, tiers)
    member.add_roles.side_effect = _forbidden()
    with patch(
        "services.role_automation.emit_audit_action", new_callable=AsyncMock
    ) as emit:
        assert (await apply(guild, plans)).failure_counts() == {FORBIDDEN: 1}
        guild.roles.remove(new)
        assert (await apply(guild, plans)).failure_counts() == {NOT_FOUND: 1}
    member.remove_roles.assert_not_awaited()
    emit.assert_not_awaited()


@pytest.mark.asyncio
async def test_automation_waits_for_member_turn_and_rechecks_permissions():
    role = _role(100, "Crew")
    member = _member(mid=107, display="u", joined_days_ago=60)
    guild = _guild(roles=[role], members=[member], me=_me_member(), guild_id=8091)
    plans = compute_assignments(guild, [RoleThreshold("Crew", 1)])
    started = asyncio.Event()

    async def automate():
        started.set()
        return await apply(guild, plans)

    @one_at_a_time
    async def menu_pick(guild_id, user_id):
        pending = asyncio.create_task(automate())
        await started.wait()
        guild.me = _me_member(manage_roles=False)
        return pending

    with patch("services.role_automation.emit_audit_action", new_callable=AsyncMock):
        task = await menu_pick(guild.id, member.id)
        result = await asyncio.wait_for(task, timeout=2)
    assert result.failure_counts() == {BOT_MISSING_MANAGE_ROLES: 1}
    member.add_roles.assert_not_awaited()


@pytest.mark.parametrize("engine", ["xp", "time"])
@pytest.mark.parametrize("stack", [False, True])
async def test_timed_role_becoming_earned_survives_expiry(monkeypatch, engine, stack):
    from services import role_grants_service as grants
    from services.xp_role_sync import plan_level_role_assignments

    role = _role(42, "Veteran")
    member = _member(mid=5, display="A", roles=[role], joined_days_ago=7)
    guild = _guild(roles=[role], members=[member])
    guild.get_role = lambda rid: role
    guild.get_member = lambda uid: member
    guild.unavailable = False
    timers = {(5, 42)}
    inside = asyncio.Event()
    release = asyncio.Event()

    async def assign(*args, **kwargs):
        inside.set()
        await release.wait()

    async def retire(gid, uid, rid):
        assert (gid, uid, rid) == (1, 5, 42)
        timers.remove((uid, rid))

    reads = []
    started = asyncio.Event()
    cutoff = grants._utcnow()

    async def expired(*args):
        reads.append(bool(timers))
        return (member.joined_at, cutoff) if timers else None

    async def sweep_once():
        started.set()
        return await grants._expire(1, 5, guild, 42, 3, cutoff)

    member.add_roles.side_effect = assign
    monkeypatch.setattr(grants.grants_db, "timed_roles", AsyncMock(return_value=timers))
    monkeypatch.setattr(grants.grants_db, "remove", retire)
    monkeypatch.setattr(grants.grants_db, "still_expired", expired)
    monkeypatch.setattr("services.role_automation.emit_audit_action", AsyncMock(return_value=False))
    if engine == "xp":
        _xp_dispatch_inputs(monkeypatch, stack, 7, 42, "Old")
        plans = plan_level_role_assignments(
            guild, member, 7, stack=stack, exempt_xp_ids=frozenset(),
            xp_roles=[dict(role_name="Old", role_id=42, level_required=7)],
            reason="Level up", timed=frozenset(timers),
        )
    else:
        plans = compute_assignments(
            guild, [RoleThreshold("Old", 7, role_id=42)],
            keep_previous_tier=stack, timed=frozenset(timers),
        )
    assert [plan.add_role_id for plan in plans] == [42]
    promote = asyncio.create_task(apply(guild, plans))
    await asyncio.wait_for(inside.wait(), timeout=3)
    sweep = asyncio.create_task(sweep_once())
    await asyncio.wait_for(started.wait(), timeout=3)
    assert not reads
    assert not sweep.done()
    release.set()
    assert (await promote).succeeded == 1
    assert not await asyncio.wait_for(sweep, timeout=3)
    assert reads == [False]
    assert not timers
    member.remove_roles.assert_not_awaited()


def test_time_reconciliation_does_not_strip_unearned_timed_role():
    role = _role(42, "Veteran")
    member = _member(mid=5, display="A", roles=[role], joined_days_ago=2)
    guild = _guild(roles=[role], members=[member])
    assert not compute_assignments(
        guild, [RoleThreshold("Veteran", 7)], timed=frozenset({(5, 42)})
    )


@pytest.mark.parametrize("failure", ["retire", "late_timer"])
async def test_tier_cleanup_does_not_remove_needed_access(monkeypatch, failure):
    old, new = _role(1, "Starter"), _role(2, "Regular")
    member = _member(mid=5, display="A", roles=[old], joined_days_ago=7)
    guild = _guild(roles=[old, new], members=[member])
    plans = compute_assignments(guild, [RoleThreshold("Starter", 1), RoleThreshold("Regular", 7)])
    if failure == "retire":
        monkeypatch.setattr("utils.db.role_grants.timed_roles", AsyncMock(return_value={(5, 2)}))
        monkeypatch.setattr("utils.db.role_grants.remove", AsyncMock(side_effect=ConnectionError))
    else:
        monkeypatch.setattr("utils.db.role_grants.timed_roles", AsyncMock(return_value={(5, 1)}))
    audit = AsyncMock()
    monkeypatch.setattr("services.role_automation.emit_audit_action", audit)
    result = await apply(guild, plans)
    assert result.failed == int(failure == "retire")
    member.add_roles.assert_awaited_once()
    member.remove_roles.assert_not_awaited()
    audit.assert_awaited_once()


@pytest.mark.parametrize("committed", [True, False])
async def test_timer_retirement_retries_only_the_delete(monkeypatch, committed):
    role = _role(42, "Veteran")
    member = _member(mid=5, display="A", roles=[role], joined_days_ago=7)
    guild = _guild(roles=[role], members=[member])
    timers = {(5, 42)}
    plans = compute_assignments(guild, [RoleThreshold("Veteran", 7)], timed=frozenset(timers))
    attempts = []

    async def remove(gid, uid, rid):
        attempts.append((gid, uid, rid))
        if committed or len(attempts) > 1:
            timers.discard((uid, rid))
        if len(attempts) == 1:
            raise ConnectionError

    audit = AsyncMock()
    monkeypatch.setattr("utils.db.role_grants.timed_roles", AsyncMock(return_value=timers))
    monkeypatch.setattr("utils.db.role_grants.remove", remove)
    monkeypatch.setattr("services.role_automation.emit_audit_action", audit)
    result = await apply(guild, plans)
    assert result.succeeded == 1 and not timers
    assert attempts == [(1, 5, 42)] * 2
    member.add_roles.assert_awaited_once()
    audit.assert_awaited_once()


@pytest.mark.parametrize("stage", ["leave", "rejoin", "cleanup", "refresh"])
async def test_tenure_plan_is_bound_to_the_same_membership(monkeypatch, stage):
    lower, upper = _role(1, "Crew"), _role(2, "Veteran", 2)
    original = _member(mid=5, display="A", roles=[lower], joined_days_ago=90)
    guild = _guild(roles=[lower, upper], members=[original])
    plans = compute_assignments(guild, [RoleThreshold("Crew", 1), RoleThreshold("Veteran", 60)])
    current = _member(mid=5, display="A", roles=[lower], joined_days_ago=0)
    current.guild = guild
    if stage == "refresh":
        current.joined_at = original.joined_at

    async def timers(*args):
        if stage == "cleanup":
            guild.members[:] = [current]
        return frozenset()

    retire = AsyncMock()
    monkeypatch.setattr("utils.db.role_grants.remove", retire)
    monkeypatch.setattr("utils.db.role_grants.timed_roles", timers)
    monkeypatch.setattr("services.role_automation.emit_audit_action", AsyncMock())
    started = asyncio.Event()

    async def automate():
        started.set()
        return await apply(guild, plans)

    @one_at_a_time
    async def hold_turn(guild_id, user_id):
        pending = asyncio.create_task(automate())
        await started.wait()
        if stage != "cleanup":
            guild.members[:] = [] if stage == "leave" else [current]
        return pending

    pending = await hold_turn(guild.id, original.id)
    result = await asyncio.wait_for(pending, timeout=2)
    if stage == "refresh":
        assert result.succeeded == 1
        current.add_roles.assert_awaited_once()
        current.remove_roles.assert_awaited_once()
        original.add_roles.assert_not_awaited()
        return
    assert result.failed == 1
    original.remove_roles.assert_not_awaited()
    current.add_roles.assert_not_awaited()
    current.remove_roles.assert_not_awaited()
    if stage == "cleanup":
        original.add_roles.assert_awaited_once()
    else:
        original.add_roles.assert_not_awaited()
        retire.assert_not_awaited()


@pytest.mark.parametrize("planner", ["xp_stack", "xp_single", "grant"])
async def test_old_membership_plan_refused_before_batch(monkeypatch, planner):
    from services.role_automation import MEMBERSHIP_CHANGED, plan_role
    from services.xp_role_sync import plan_level_role_assignments

    role = _role(1, "Crew")
    member = _member(mid=5, display="A", joined_days_ago=90)
    guild = _guild(roles=[role], members=[member], guild_id=999)
    guild.get_role = lambda rid: role
    if planner == "grant":
        plans = [plan_role(member, role, "Welcome")]
    else:
        plans = plan_level_role_assignments(
            guild, member, 7, stack=planner == "xp_stack", exempt_xp_ids=frozenset(),
            xp_roles=[dict(role_name="Crew", role_id=1, level_required=7)],
            reason="Level up", timed=frozenset(),
        )
    member.joined_at = datetime.now(tz=timezone.utc)
    retire = AsyncMock()
    monkeypatch.setattr("utils.db.role_grants.remove", retire)
    result = await apply(guild, plans)
    assert result.failure_counts() == {MEMBERSHIP_CHANGED: 1}
    member.add_roles.assert_not_awaited()
    retire.assert_not_awaited()


@pytest.mark.parametrize("joined", [None, datetime(2026, 12, 31)])
async def test_uncertain_join_is_never_an_assignment(monkeypatch, joined):
    from services.role_automation import MEMBERSHIP_CHANGED, plan_role

    role = _role(1, "Crew")
    member = _member(mid=5, display="A")
    member.joined_at = joined
    guild = _guild(roles=[role], members=[member])
    assert not compute_assignments(guild, [RoleThreshold("Crew", 1)])
    audit = AsyncMock()
    monkeypatch.setattr("services.role_automation.emit_audit_action", audit)
    plan = plan_role(member, role, "Welcome")
    result = await apply(guild, [plan])
    assert result.failure_counts() == {MEMBERSHIP_CHANGED: 1}
    guild.fetch_member.assert_not_awaited()
    member.add_roles.assert_not_awaited()
    audit.assert_not_awaited()


@pytest.mark.parametrize("fault", [
    "missing", "naive", "stale", "cache", "unavailable", "namesake",
    "wrong_user", "wrong_guild", "during_add", "cleanup", "forbidden",
])
async def test_refresh_fences_each_promotion_step(monkeypatch, fault):
    from services.role_automation import MEMBERSHIP_CHANGED

    lower, upper = _role(1, "Crew"), _role(2, "Veteran")
    cached = _member(mid=5, display="A", roles=[lower], joined_days_ago=90)
    guild = _guild(roles=[lower, upper], members=[cached])
    plans = compute_assignments(guild, [RoleThreshold("Crew", 1), RoleThreshold("Veteran", 60)])
    fresh = _member(mid=5, display="A", roles=[lower])
    fresh.guild = guild
    fresh.joined_at = cached.joined_at
    later = cached.joined_at + timedelta(microseconds=1)

    async def fetch(uid):
        assert uid == 5
        if fault == "missing":
            fresh.joined_at = None
        elif fault == "naive":
            fresh.joined_at = cached.joined_at.replace(tzinfo=None)
        elif fault == "stale" or (fault == "cleanup" and fresh.add_roles.await_count):
            fresh.joined_at = later
        elif fault == "cache":
            cached.joined_at = later
        elif fault == "unavailable":
            guild.unavailable = True
        elif fault == "namesake":
            guild.roles[:] = [lower, _role(3, upper.name)]
        elif fault == "wrong_user":
            fresh.id += 1
        elif fault == "wrong_guild":
            fresh.guild = _guild(guild_id=2)
        elif fault == "forbidden":
            raise _forbidden()
        return fresh

    async def add(role, **kwargs):
        assert role is upper
        if fault == "during_add":
            cached.joined_at = later

    fresh.add_roles.side_effect = add
    guild.fetch_member.side_effect = fetch
    audit, retire = AsyncMock(), AsyncMock()
    monkeypatch.setattr("services.role_automation.emit_audit_action", audit)
    monkeypatch.setattr("services.role_grants_service.retire_timer", retire)
    result = await apply(guild, plans)
    code = {"namesake": NOT_FOUND, "forbidden": FORBIDDEN}.get(fault, MEMBERSHIP_CHANGED)
    assert result.failure_counts() == {code: 1}
    assert fresh.add_roles.await_count == audit.await_count == int(fault in {"during_add", "cleanup"})
    retire.assert_not_awaited()
    cached.add_roles.assert_not_awaited()
    cached.remove_roles.assert_not_awaited()
    fresh.remove_roles.assert_not_awaited()


@pytest.mark.parametrize("stage", ["timer", "cleanup", "already_held", "after_retirement"])
async def test_same_join_lost_promotion_preserves_lower_tier(monkeypatch, stage):
    from services.role_automation import PROMOTION_LOST

    lower, upper, namesake = _role(1, "Crew"), _role(2, "Veteran"), _role(3, "Veteran")
    cached = _member(mid=5, display="A", roles=[lower], joined_days_ago=90)
    if stage == "already_held":
        cached.roles.append(upper)
    guild = _guild(roles=[lower, upper, namesake], members=[cached])
    plans = compute_assignments(guild, [RoleThreshold("Crew", 1, 1), RoleThreshold("Veteran", 60, 2)])
    assert plans[0].keep_role_id == upper.id
    fresh = _member(mid=5, display="A", roles=[lower, namesake])
    fresh.guild = guild
    fresh.joined_at = cached.joined_at

    async def fetch(uid):
        assert uid == 5
        # The gateway cache still shows the accepted promotion. Only the
        # REST lookup can see that staff removed it from this same join.
        if stage == "already_held" or (cached.add_roles.await_count and (
            stage != "after_retirement" or retire.await_count
        )):
            return fresh
        return cached

    guild.fetch_member.side_effect = fetch
    audit, retire = AsyncMock(), AsyncMock()
    timers = {(5, 2)} if stage in ("timer", "after_retirement") else set()
    monkeypatch.setattr("utils.db.role_grants.timed_roles", AsyncMock(return_value=timers))
    monkeypatch.setattr("services.role_automation.emit_audit_action", audit)
    monkeypatch.setattr("services.role_grants_service.retire_timer", retire)
    result = await apply(guild, plans)
    assert result.failure_counts() == {PROMOTION_LOST: 1}
    assert retire.await_count == int(stage == "after_retirement")
    assert cached.add_roles.await_count == audit.await_count == int(stage != "already_held")
    assert lower in fresh.roles and lower in cached.roles
    fresh.remove_roles.assert_not_awaited()
    cached.remove_roles.assert_not_awaited()


@pytest.mark.asyncio
async def test_new_timer_on_retained_tier_blocks_queued_cleanup(monkeypatch):
    from services.role_automation import PROMOTION_LOST

    lower, upper = _role(1, "Crew"), _role(2, "Veteran")
    cached = _member(mid=5, display="A", roles=[lower, upper], joined_days_ago=90)
    guild = _guild(roles=[lower, upper], members=[cached])
    plans = compute_assignments(guild, [RoleThreshold("Crew", 1, 1), RoleThreshold("Veteran", 60, 2)])
    assert plans[0].add_role_id is None and plans[0].keep_role_id == upper.id
    monkeypatch.setattr("utils.db.role_grants.timed_roles", AsyncMock(return_value={(5, 2)}))
    result = await apply(guild, plans)
    assert result.failure_counts() == {PROMOTION_LOST: 1}
    cached.remove_roles.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("stack", [True, False])
@pytest.mark.parametrize("cache_only", [True, False])
async def test_xp_exemption_gained_after_planning_prevents_dispatch(monkeypatch, stack, cache_only):
    from services.xp_role_sync import plan_level_role_assignments

    tier, exempt = _role(1, "Crew"), _role(2, "Exempt")
    cached = _member(mid=5, display="A", roles=[], joined_days_ago=90)
    guild = _guild(roles=[tier, exempt], members=[cached], guild_id=999)
    guild.get_role = {1: tier, 2: exempt}.get
    _xp_dispatch_inputs(monkeypatch, stack, 5, 1, "Crew", frozenset({2}))
    plans = plan_level_role_assignments(
        guild, cached, 5, stack=stack, exempt_xp_ids=frozenset({2}),
        xp_roles=[{"role_id": 1, "role_name": "Crew", "level_required": 5}],
        reason="level up",
    )
    if cache_only:
        cached.roles.append(exempt)
    fresh = _member(mid=5, display="A", roles=[] if cache_only else [exempt])
    fresh.guild = guild
    fresh.joined_at = cached.joined_at
    guild.fetch_member = AsyncMock(return_value=fresh)
    audit = AsyncMock()
    monkeypatch.setattr("services.role_automation.emit_audit_action", audit)
    result = await apply(guild, plans)
    assert result.failure_counts() == {"role_exempt": 1}
    fresh.add_roles.assert_not_awaited()
    audit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("late", [False, True])
@pytest.mark.parametrize("damage", ["rejoin", "inverted", "undated", "future", "marked"])
async def test_tenure_never_retires_an_uncertain_timer(monkeypatch, late, damage):
    lower, upper = _role(1, "Crew"), _role(2, "Veteran")
    member = _member(mid=5, display="A", roles=[lower], joined_days_ago=90)
    guild = _guild(roles=[lower, upper], members=[member])
    timers = frozenset({(5, 2)})
    plans = compute_assignments(
        guild, [RoleThreshold("Crew", 1, 1), RoleThreshold("Veteran", 60, 2)],
        timed=frozenset() if late else timers,
    )
    row = {
        "role_id": 2, "created_at": member.joined_at - timedelta(microseconds=1),
        "expires_at": member.joined_at + timedelta(days=100),
    }
    if damage == "marked":
        row["created_at"] = member.joined_at + timedelta(days=1)
        row["expiry_started_at"] = datetime.now(timezone.utc)
    if damage == "future":
        row["created_at"] = row["expires_at"] - timedelta(seconds=1)
    if damage == "inverted":
        row["created_at"] = row["expires_at"] + timedelta(seconds=1)
    if damage == "undated":
        row.pop("created_at")
    retire, audit = AsyncMock(), AsyncMock()
    monkeypatch.setattr("utils.db.role_grants.list_for_member", AsyncMock(return_value=[row]))
    monkeypatch.setattr("utils.db.role_grants.timed_roles", AsyncMock(return_value=timers))
    monkeypatch.setattr("services.role_grants_service.retire_timer", retire)
    monkeypatch.setattr("services.role_automation.emit_audit_action", audit)
    result = await apply(guild, plans)
    assert result.failure_counts() == {"timer_uncertain": 1}
    assert member.add_roles.await_count == audit.await_count == int(late)
    member.remove_roles.assert_not_awaited()
    retire.assert_not_awaited()


def _xp_dispatch_inputs(monkeypatch, stack, level, rid, name, exempt=frozenset()):
    from services import role_exemption_service as settings
    from services import xp_role_sync as sync

    rule = dict(role_id=rid, role_name=name, level_required=level)
    monkeypatch.setattr(settings, "xp_roles_stack", AsyncMock(return_value=stack))
    monkeypatch.setattr(
        settings, "get_exempt_role_ids",
        AsyncMock(return_value=settings.ExemptRoleIds(exempt, frozenset())),
    )
    monkeypatch.setattr(sync.db, "get_xp", AsyncMock(return_value={"level": level}))
    monkeypatch.setattr(sync.db, "get_xp_threshold_roles", AsyncMock(return_value=[rule]))


@pytest.mark.asyncio
@pytest.mark.parametrize("stack", [False, True])
@pytest.mark.parametrize("change", ["order", "removed", "sibling", "duplicate", "level", "mode", "exempt"])
async def test_imported_xp_rechecks_full_schedule_after_member_fetch(monkeypatch, stack, change):
    from services import role_exemption_service as settings
    from services import xp_role_sync as sync

    role = _role(42, "Veteran")
    member = _member(mid=5, display="A", roles=[], joined_days_ago=7)
    guild = _guild(roles=[role], members=[member])
    guild.get_role = {42: role}.get
    _xp_dispatch_inputs(monkeypatch, stack, 7, 42, "Old")
    rows = [dict(role_name="Old", role_id=42, level_required=7),
            dict(role_name="Next", role_id=87, level_required=8)]
    sync.db.get_xp_threshold_roles.return_value = rows
    plans = sync.plan_level_role_assignments(
        guild, member, 7, stack=stack, exempt_xp_ids=frozenset(),
        xp_roles=rows, reason="import",
    )
    assert len(plans) == 1

    async def fetch(uid):
        assert uid == member.id
        if change == "order":
            rows.reverse()
        elif change == "removed":
            rows.clear()
        elif change == "sibling":
            rows[1]["level_required"] = 6
        elif change == "duplicate":
            rows.append(rows[0].copy())
        elif change == "level":
            sync.db.get_xp.return_value = {"level": 6}
        elif change == "mode":
            settings.xp_roles_stack.return_value = not stack
        elif change == "exempt":
            settings.get_exempt_role_ids.return_value = settings.ExemptRoleIds(frozenset({3}), frozenset())
        return member

    guild.fetch_member = fetch
    monkeypatch.setattr("services.role_automation.emit_audit_action", AsyncMock())
    monkeypatch.setattr(sync.role_grants, "timed_roles", AsyncMock(return_value=set()))
    result = await apply(guild, plans)
    assert member.add_roles.await_count == int(change == "order")
    assert result.failure_counts() == ({} if change == "order" else {"rule_changed": 1})
    member.remove_roles.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("work", [True, False])
async def test_live_timer_wait_cannot_replay_deleted_xp_rule(monkeypatch, work):
    from services import role_automation, xp_role_sync as sync

    role = _role(42, "Veteran")
    member = _member(mid=5, display="A", roles=[role], joined_days_ago=7)
    guild = _guild(roles=[role], members=[member])
    guild.get_role = {42: role}.get
    _xp_dispatch_inputs(monkeypatch, False, 7, 42, "Old")
    rows = sync.db.get_xp_threshold_roles.return_value
    monkeypatch.setattr(sync, "get_xp_threshold_roles", AsyncMock(return_value=rows))
    monkeypatch.setattr(sync.role_grants, "timed_roles", AsyncMock(return_value={(5, 42)}))

    async def removed(*args):
        rows.clear()
        return {42}

    monkeypatch.setattr(role_automation, "current_timer_ids", removed)
    dispatch = AsyncMock()
    monkeypatch.setattr(role_automation, "apply", dispatch)
    await sync.sync_level_roles(
        guild.id, member.id, guild, 7, client=SimpleNamespace(get_guild=lambda _: guild),
        joined=member.joined_at, work=work, previous_level=6,
    )
    assert rows == []
    dispatch.assert_not_awaited()

@pytest.mark.asyncio
@pytest.mark.parametrize("work", [False, True])
@pytest.mark.parametrize("stack", [False, True])
@pytest.mark.parametrize("late", ["superseded", "unchanged", "deleted", "error"])
async def test_live_dispatch_checks_siblings_and_current_level(monkeypatch, work, stack, late):
    from services import xp_role_sync as sync

    role = _role(42, "Veteran")
    member = _member(mid=5, display="A", roles=[], joined_days_ago=7)
    guild = _guild(roles=[role], members=[member])
    guild.get_role = {42: role}.get
    _xp_dispatch_inputs(monkeypatch, stack, 7, 42, "Old")
    rows = sync.db.get_xp_threshold_roles.return_value
    rows.append(dict(role_name="Future", role_id=91, level_required=9))
    monkeypatch.setattr(sync, "get_xp_threshold_roles", AsyncMock(return_value=list(rows)))
    monkeypatch.setattr(sync.role_grants, "timed_roles", AsyncMock(return_value=set()))
    monkeypatch.setattr("services.role_automation.emit_audit_action", AsyncMock())
    reads = []

    async def fetch(uid):
        reads.append(uid)
        if len(reads) == 2:
            if late == "deleted":
                sync.db.get_xp_threshold_roles.return_value = rows[1:]
            elif late == "error":
                sync.db.get_xp_threshold_roles.side_effect = OSError("no database")
            else:
                sync.db.get_xp.return_value = {"level": 9 if late == "superseded" else 8}
        return member

    guild.fetch_member = fetch
    await sync.sync_level_roles(
        guild.id, member.id, guild, 7, client=SimpleNamespace(get_guild=lambda _: guild),
        joined=member.joined_at, work=work, previous_level=6,
    )
    assert reads == [5, 5]
    accepted = late == "unchanged" or (late == "superseded" and stack)
    assert member.add_roles.await_count == int(accepted)
    if accepted:
        assert member.add_roles.await_args.args == (role,)
    member.remove_roles.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("held_level", [2, 12])
@pytest.mark.parametrize("winner_held", [True, False])
@pytest.mark.parametrize("timed", [True, False])
@pytest.mark.parametrize("stack", [True, False])
async def test_import_never_removes_an_independent_tier(monkeypatch, held_level, winner_held, timed, stack):
    from services import xp_role_sync as sync
    held = _role(42, "Permanent")
    target = _role(87, "Target")
    member = _member(
        mid=5, display="A", roles=[held, target] if winner_held else [held], joined_days_ago=7,
    )
    guild = _guild(roles=[held, target], members=[member])
    guild.get_role = {42: held, 87: target}.get
    _xp_dispatch_inputs(monkeypatch, stack, 7, 87, "Target")
    rows = [dict(role_name="Permanent", role_id=42, level_required=held_level),
            dict(role_name="Target", role_id=87, level_required=7)]
    sync.db.get_xp_threshold_roles.return_value = rows
    timers = frozenset({(5, 42)}) if timed else frozenset()
    plans = sync.plan_level_role_assignments(
        guild, member, 7, stack=stack, exempt_xp_ids=frozenset(),
        xp_roles=rows, reason="import", timed=timers,
    )
    monkeypatch.setattr("services.role_automation.emit_audit_action", AsyncMock())
    monkeypatch.setattr(sync.role_grants, "timed_roles", AsyncMock(return_value=timers))
    await apply(guild, plans)
    assert held in member.roles
    member.remove_roles.assert_not_awaited()
    assert target in member.roles


@pytest.mark.asyncio
@pytest.mark.parametrize("age", [2, 8, 15])
@pytest.mark.parametrize("already_top", [False, True])
@pytest.mark.parametrize("linked", [False, True])
async def test_time_repair_never_retires_unproven_roles(monkeypatch, age, already_top, linked):
    from services import role_automation
    from utils.db import roles

    held = _role(42, "Permanent")
    target = _role(87, "Target")
    member = _member(
        mid=5, display="A", roles=[held, target] if already_top else [held], joined_days_ago=age,
    )
    guild = _guild(roles=[held, target], members=[member])
    rows = [
        dict(role_name="Permanent", role_id=42, days_required=5),
        dict(role_name="Target", role_id=87 if linked else None, days_required=10),
    ]
    tiers = role_automation.time_thresholds_from_rows(rows)
    resolved = role_automation.linked_time_tiers(tiers)
    plans = compute_assignments(
        guild, resolved, time_schedule=tiers, keep_previous_tier=len(tiers) != len(resolved),
    )
    single = explain_assignment_for(
        guild, member, resolved, time_schedule=tiers, keep_previous_tier=len(tiers) != len(resolved),
    )
    assert plans == (() if single is None else (single,))
    monkeypatch.setattr(roles, "get_role_thresholds", AsyncMock(return_value=rows))
    monkeypatch.setattr("services.role_automation.emit_audit_action", AsyncMock())
    monkeypatch.setattr("utils.db.role_grants.timed_roles", AsyncMock(return_value=set()))
    await apply(guild, plans)
    member.remove_roles.assert_not_awaited()
    assert held in member.roles
    assert (target in member.roles) == (already_top or (linked and age >= 10))
