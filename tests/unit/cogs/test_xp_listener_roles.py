"""XP level-role grants honour exemptions + the xp_roles_stack toggle."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cogs.xp import listener
from services.role_exemption_service import ExemptRoleIds


def _apply_result(succeeded: int = 1, failed: int = 0) -> SimpleNamespace:
    return SimpleNamespace(succeeded=succeeded, failed=failed, failures=())


_XP_ROWS = [
    {"role_id": 5, "role_name": "Lvl5", "level_required": 5},
    {"role_id": 10, "role_name": "Lvl10", "level_required": 10},
]


def _role(rid: int, name: str) -> SimpleNamespace:
    return SimpleNamespace(id=rid, name=name)


def _message(member_roles: list) -> tuple[MagicMock, MagicMock]:
    member = MagicMock(id=51)
    member.roles = list(member_roles)
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()
    member.display_name = "u"
    msg = MagicMock()
    msg.author = member
    msg.guild = MagicMock(id=1)
    msg.bot.get_guild.return_value = msg.guild
    member.guild = msg.guild
    member.joined_at = datetime(2026, 12, 31, tzinfo=timezone.utc)
    msg.guild.get_member.return_value = member
    msg.guild.get_role.side_effect = {5: _role(5, "Lvl5"), 10: _role(10, "Lvl10")}.get
    msg.guild.fetch_member = AsyncMock(return_value=member)
    return msg, member


@pytest.fixture(autouse=True)
def _timer_store(monkeypatch):
    monkeypatch.setattr("utils.db.role_grants.list_for_member", AsyncMock(return_value=[]))
    monkeypatch.setattr(listener.db, "get_xp", AsyncMock(return_value={"level": 10}))
    monkeypatch.setattr("utils.db.role_grants.timed_roles", AsyncMock(return_value=frozenset()))


@pytest.mark.asyncio
async def test_exempt_xp_member_gets_no_level_roles():
    admin = _role(99, "Admin")
    msg, member = _message([admin])
    with (
        patch(
            "services.role_exemption_service.get_exempt_role_ids",
            new=AsyncMock(
                return_value=ExemptRoleIds(xp=frozenset({99}), time=frozenset()),
            ),
        ),
        patch(
            "services.role_exemption_service.xp_roles_stack",
            new=AsyncMock(return_value=True),
        ),
        patch(
            "services.xp_role_sync.get_xp_threshold_roles",
            new=AsyncMock(return_value=_XP_ROWS),
        ),
        patch("services.xp_role_sync.resources") as res_mock,
        patch(
            "services.role_automation.apply",
            new=AsyncMock(return_value=_apply_result()),
        ) as apply_mock,
    ):
        res_mock.resolve_member.return_value = member
        res_mock.resolve_role.side_effect = lambda guild, *, role_id, **kw: guild.get_role(role_id)
        await listener._apply_xp_threshold_roles(msg, 10, msg.bot, member.joined_at)

    # Exempt member: nothing applied — not even through the audited seam.
    apply_mock.assert_not_awaited()
    member.add_roles.assert_not_awaited()
    member.remove_roles.assert_not_awaited()


@pytest.mark.asyncio
async def test_xp_roles_stack_adds_all_qualifying():
    lvl5, lvl10 = _role(5, "Lvl5"), _role(10, "Lvl10")
    roles_by_id = {5: lvl5, 10: lvl10}
    msg, member = _message([])  # holds nothing
    with (
        patch(
            "services.role_exemption_service.get_exempt_role_ids",
            new=AsyncMock(return_value=ExemptRoleIds(frozenset(), frozenset())),
        ),
        patch(
            "services.role_exemption_service.xp_roles_stack",
            new=AsyncMock(return_value=True),
        ),
        patch(
            "services.xp_role_sync.get_xp_threshold_roles",
            new=AsyncMock(return_value=_XP_ROWS),
        ),
        patch("services.xp_role_sync.resources") as res_mock,
        patch(
            "services.role_automation.apply",
            new=AsyncMock(return_value=_apply_result(succeeded=2)),
        ) as apply_mock,
    ):
        res_mock.resolve_member.return_value = member
        res_mock.resolve_role.side_effect = (
            lambda guild, *, role_id=None, name=None: roles_by_id.get(role_id)
        )
        await listener._apply_xp_threshold_roles(msg, 10, msg.bot, member.joined_at)

    # Routed through the audited seam, not a direct member.add_roles.
    member.add_roles.assert_not_awaited()
    apply_mock.assert_awaited_once()
    assignments = apply_mock.await_args.args[1]
    # Stacking mode: one promote assignment per newly-earned role, no removals.
    assert {a.add_role_id for a in assignments} == {5, 10}
    assert all(a.remove_role_ids == () for a in assignments)
    assert apply_mock.await_args.kwargs["actor_type"] == "system"


@pytest.mark.asyncio
async def test_live_single_mode_adds_highest_without_demoting_unknown_lower():
    lvl5, lvl10 = _role(5, "Lvl5"), _role(10, "Lvl10")
    roles_by_id = {5: lvl5, 10: lvl10}
    msg, member = _message([lvl5])  # already holds the lower role
    with (
        patch(
            "services.role_exemption_service.get_exempt_role_ids",
            new=AsyncMock(return_value=ExemptRoleIds(frozenset(), frozenset())),
        ),
        patch(
            "services.role_exemption_service.xp_roles_stack",
            new=AsyncMock(return_value=False),
        ),
        patch(
            "services.xp_role_sync.get_xp_threshold_roles",
            new=AsyncMock(return_value=_XP_ROWS),
        ),
        patch("services.xp_role_sync.resources") as res_mock,
        patch(
            "services.role_automation.apply",
            new=AsyncMock(return_value=_apply_result()),
        ) as apply_mock,
    ):
        res_mock.resolve_member.return_value = member
        res_mock.resolve_role.side_effect = (
            lambda guild, *, role_id=None, name=None: roles_by_id.get(role_id)
        )
        await listener._apply_xp_threshold_roles(msg, 10, msg.bot, member.joined_at)

    # The lower tier may also be staff-granted. Its presence is not ownership.
    member.add_roles.assert_not_awaited()
    member.remove_roles.assert_not_awaited()
    apply_mock.assert_awaited_once()
    assignments = apply_mock.await_args.args[1]
    assert len(assignments) == 1
    assert assignments[0].add_role_id == 10
    assert assignments[0].remove_role_ids == ()
    assert assignments[0].keep_role_id is None
    assert apply_mock.await_args.kwargs["actor_type"] == "system"


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["expired", "reset", "exempt", "unavailable"])
async def test_live_level_roles_recheck_after_waiting_for_expiry(monkeypatch, outcome):
    import asyncio

    from utils.member_turns import one_at_a_time

    tier = _role(5, "Lvl5")
    msg, member = _message([tier] if outcome == "expired" else [])
    member.id = 51
    current = SimpleNamespace(id=51, guild=msg.guild, joined_at=member.joined_at, roles=[_role(99, "Admin")] if outcome == "exempt" else [])
    msg.guild.roles = [tier]
    msg.guild.fetch_member = AsyncMock(return_value=current)
    if outcome == "unavailable":
        msg.guild.fetch_member.side_effect = TimeoutError
    level = {"level": 5}
    monkeypatch.setattr(listener.db, "get_xp", AsyncMock(return_value=level))
    monkeypatch.setattr("services.xp_role_sync.get_xp_threshold_roles", AsyncMock(return_value=_XP_ROWS[:1]))
    monkeypatch.setattr(
        "services.role_exemption_service.get_exempt_role_ids",
        AsyncMock(return_value=ExemptRoleIds(xp=frozenset({99}), time=frozenset())),
    )
    monkeypatch.setattr("services.role_exemption_service.xp_roles_stack", AsyncMock(return_value=True))
    monkeypatch.setattr("services.xp_role_sync.resources.resolve_role", lambda *_a, **_kw: tier)
    apply = AsyncMock(return_value=_apply_result())
    monkeypatch.setattr("services.role_automation.apply", apply)

    @one_at_a_time
    async def expire(guild_id, user_id):
        # The gateway still shows the pre-expiry role. Another task owns
        # the member turn until Discord removal and timer cleanup finish.
        task = asyncio.create_task(listener._apply_xp_threshold_roles(msg, 5, msg.bot, member.joined_at))
        await asyncio.sleep(0)
        msg.guild.fetch_member.assert_not_awaited()
        if outcome == "reset":
            level["level"] = 0
        return task

    task = await expire(1, 51)
    await asyncio.wait_for(task, timeout=3)
    msg.guild.fetch_member.assert_awaited_once_with(51)
    if outcome == "expired":
        apply.assert_awaited_once()
        assert [p.add_role_id for p in apply.await_args.args[1]] == [5]
    else:
        apply.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("case", [
    "grant", "already", "no_increase", "missing", "naive", "fresh_rejoin", "cache_rejoin",
    "reset", "deleted", "legacy", "exempt", "timed", "lower", "failed", "timeout",
    "no_prior", "same", "older", "stack", "edited", "reconnect", "staff_down",
])
async def test_work_checks_exact_level_role_once_after_receipts(monkeypatch, case):
    from services import xp_role_sync as sync
    from services.earning_service import WorkDone
    from views.economy import work_panel as panel

    joined = datetime(2026, 12, 31, tzinfo=timezone.utc)
    later = joined + timedelta(microseconds=1)
    tier, lower = _role(10, "Renamed"), _role(5, "Lower")
    guild = MagicMock(id=1)
    guild.roles = [tier, lower, _role(11, "Original")]
    guild.get_role.side_effect = {5: lower, 10: None if case == "deleted" else tier}.get
    author = MagicMock(id=51, guild=guild, joined_at=joined)
    current = MagicMock(id=51, guild=guild, joined_at=joined)
    current.roles = {"already": [tier], "lower": [lower], "exempt": [_role(99, "Admin")]}.get(case, [])
    guild.fetch_member = AsyncMock(return_value=current)
    guild.get_member.return_value = author
    press = MagicMock(user=author, guild=guild, guild_id=1)
    press.client.get_guild.return_value = guild
    if case == "missing":
        author.joined_at = None
    if case == "naive":
        author.joined_at = joined.replace(tzinfo=None)
    if case == "fresh_rejoin":
        current.joined_at = later

    done = WorkDone(pay=100, xp=10, times=1, level=10, leveled_up=case != "no_increase",
                    previous_level={"no_prior": None, "same": 10}.get(case, 9))

    async def commit(*args):
        if case == "cache_rejoin":
            author.joined_at = current.joined_at = later
        return done

    monkeypatch.setattr(panel.earning_service, "work", AsyncMock(side_effect=commit))
    monkeypatch.setattr(panel, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(panel, "safe_edit", AsyncMock(return_value=True))
    monkeypatch.setattr(panel, "safe_followup", AsyncMock())
    monkeypatch.setattr(panel, "post_log_embed", AsyncMock())
    rows = [
        {"role_id": 5, "role_name": "Lower", "level_required": 5},
        {"role_id": None if case == "legacy" else 10, "role_name": "Original", "level_required": 10},
    ]
    if case == "older":
        rows.pop()
    if case == "reconnect":
        press.client.get_guild.side_effect = [guild, MagicMock(id=1)]
    read = AsyncMock(return_value=rows)
    if case == "edited":
        read.side_effect = [rows, rows[:1]]
    monkeypatch.setattr(sync.db, "get_xp_threshold_roles", read)
    monkeypatch.setattr(sync.db, "get_xp", AsyncMock(return_value={"level": 0 if case == "reset" else 10}))
    timed = frozenset({(51, 10)}) if case == "timed" else frozenset()
    monkeypatch.setattr(sync.role_grants, "timed_roles", AsyncMock(return_value=timed))
    monkeypatch.setattr(
        "services.role_exemption_service.get_exempt_role_ids",
        AsyncMock(return_value=ExemptRoleIds(xp=frozenset({99}), time=frozenset())),
    )
    monkeypatch.setattr("services.role_exemption_service.xp_roles_stack", AsyncMock(return_value=case == "stack"))
    apply = AsyncMock(return_value=_apply_result())
    if case == "failed":
        apply.side_effect = RuntimeError("unavailable")
    monkeypatch.setattr("services.role_automation.apply", apply)
    if case == "staff_down":
        panel.post_log_embed.side_effect = OSError("staff offline")
    order = MagicMock()
    order.attach_mock(panel.safe_edit, "receipt")
    order.attach_mock(panel.post_log_embed, "staff")
    order.attach_mock(apply, "apply")
    if case == "timeout":
        monkeypatch.setattr(sync, "sync_level_roles", AsyncMock(side_effect=TimeoutError))

    view = panel._WorkSubView(author, guild_id=1, available=["janitor"])
    select = next(c for c in view.children if isinstance(c, panel._JobSelect))
    select._values = ["janitor"]
    await select.callback(press)
    panel.earning_service.work.assert_awaited_once_with(51, 1, "janitor")
    panel.safe_edit.assert_awaited_once()
    panel.post_log_embed.assert_awaited_once()
    panel.safe_followup.assert_not_awaited()
    if case in {"grant", "failed", "stack", "staff_down", "lower"}:
        apply.assert_awaited_once()
        assert [c[0] for c in order.mock_calls] == ["receipt", "staff", "apply"]
        assert [a.add_role_id for a in apply.await_args.args[1]] == [10]
        assert all(not a.remove_role_ids for a in apply.await_args.args[1])
    else:
        apply.assert_not_awaited()
    if case == "no_increase":
        sync.db.get_xp_threshold_roles.assert_not_awaited()
    if case == "timeout":
        sync.sync_level_roles.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["current", "subscriber", "announcement", "missing", "naive", "legacy"])
async def test_chat_carries_join_from_before_subscribers_and_announcement(monkeypatch, stage):
    msg, member = _message([])
    member.bot = False
    msg.channel.send = AsyncMock()
    joined = member.joined_at
    if stage == "missing":
        member.joined_at = None
    if stage == "naive":
        member.joined_at = joined.replace(tzinfo=None)

    async def publish(*args):
        if stage == "subscriber":
            member.joined_at = joined + timedelta(microseconds=1)

    async def announce(**kwargs):
        if stage == "announcement":
            member.joined_at = joined + timedelta(microseconds=1)

    msg.channel.send.side_effect = announce
    monkeypatch.setattr(listener, "chat_xp_decided", MagicMock())
    monkeypatch.setattr(listener, "get_xp_config", AsyncMock(return_value=SimpleNamespace(announce_channel="")))
    result = SimpleNamespace(leveled_up=True, new_level=10, new_xp=500)
    monkeypatch.setattr(listener, "_award_message", AsyncMock(return_value=result))
    monkeypatch.setattr(listener.xp_service, "emit_award_events", publish)
    monkeypatch.setattr(listener, "_level_up_channel", AsyncMock(return_value=msg.channel))
    monkeypatch.setattr("services.score_service.hidden_members", AsyncMock(return_value=set()))
    monkeypatch.setattr("services.member_menu.announces_levels", AsyncMock(return_value=True))
    row = dict(_XP_ROWS[1])
    if stage == "legacy":
        row["role_id"] = None
    monkeypatch.setattr("services.xp_role_sync.get_xp_threshold_roles", AsyncMock(return_value=[row]))
    monkeypatch.setattr(
        "services.role_exemption_service.get_exempt_role_ids",
        AsyncMock(return_value=ExemptRoleIds(xp=frozenset(), time=frozenset())),
    )
    monkeypatch.setattr("services.role_exemption_service.xp_roles_stack", AsyncMock(return_value=True))
    apply = AsyncMock(return_value=_apply_result())
    monkeypatch.setattr("services.role_automation.apply", apply)
    await listener.handle_message(msg.bot, msg)
    msg.channel.send.assert_awaited_once()
    assert apply.await_count == int(stage == "current")


@pytest.mark.parametrize("work", [False, True])
@pytest.mark.parametrize("stack", [False, True])
@pytest.mark.parametrize("bad_id", [None, 88, False, "99"])
async def test_unrelated_broken_rule_cannot_block_a_crossing(monkeypatch, work, stack, bad_id):
    """Regression from #2971. Never adopt the uniquely matching namesake."""
    from services import xp_role_sync as sync

    msg, member = _message([_role(5, "Lvl5")])
    msg.guild.roles = [_role(5, "Lvl5"), _role(10, "Renamed"), _role(77, "Old tier")]
    rows = [*_XP_ROWS, {"role_id": bad_id, "role_name": "Old tier", "level_required": 50}]
    monkeypatch.setattr(sync, "get_xp_threshold_roles", AsyncMock(return_value=rows))
    monkeypatch.setattr(sync.db, "get_xp_threshold_roles", AsyncMock(return_value=rows))
    monkeypatch.setattr(
        "services.role_exemption_service.get_exempt_role_ids",
        AsyncMock(return_value=ExemptRoleIds(frozenset(), frozenset())),
    )
    monkeypatch.setattr("services.role_exemption_service.xp_roles_stack", AsyncMock(return_value=stack))
    apply = AsyncMock(return_value=_apply_result())
    monkeypatch.setattr("services.role_automation.apply", apply)

    await sync.sync_level_roles(
        1, 51, msg.guild, 10, client=msg.bot, joined=member.joined_at,
        work=work, previous_level=9 if work else None,
    )
    apply.assert_awaited_once()
    plans = apply.await_args.args[1]
    assert [plan.add_role_id for plan in plans] == [10]
    assert all(not plan.remove_role_ids and not plan.remove_role_names for plan in plans)


@pytest.mark.parametrize("stack", [False, True])
@pytest.mark.parametrize("previous", [None, 9])
def test_bad_current_tier_never_substitutes_an_older_or_ambiguous_role(stack, previous):
    from services import xp_role_sync as sync

    msg, _ = _message([])
    msg.guild.roles = [_role(5, "Lvl5"), _role(77, "Lvl10")]
    for invalid in (
        [dict(_XP_ROWS[1], role_id=None)],
        [dict(_XP_ROWS[1], role_id=88)],
        [_XP_ROWS[1], _XP_ROWS[1]],
        [dict(_XP_ROWS[1], level_required="10")],
    ):
        assert sync._live_tiers(msg.guild, [_XP_ROWS[0], *invalid], 10, previous, stack=stack) == []


@pytest.mark.parametrize("work", [False, True])
@pytest.mark.parametrize("offset", [-1, 0, 1])
async def test_multiple_tiers_one_timer_does_not_lose_independent_add(monkeypatch, work, offset):
    from services import xp_role_sync as sync

    msg, member = _message([])
    monkeypatch.setattr(sync.db, "get_xp_threshold_roles", AsyncMock(return_value=_XP_ROWS))
    monkeypatch.setattr(sync, "get_xp_threshold_roles", AsyncMock(return_value=_XP_ROWS))
    monkeypatch.setattr(sync.role_grants, "timed_roles", AsyncMock(return_value={(51, 5)}))
    row = {
        "role_id": 5,
        "created_at": member.joined_at + timedelta(microseconds=offset),
        "expires_at": member.joined_at + timedelta(days=1),
    }
    monkeypatch.setattr(sync.role_grants, "list_for_member", AsyncMock(return_value=[row]))
    monkeypatch.setattr(
        "services.role_exemption_service.get_exempt_role_ids",
        AsyncMock(return_value=ExemptRoleIds(frozenset(), frozenset())),
    )
    monkeypatch.setattr("services.role_exemption_service.xp_roles_stack", AsyncMock(return_value=True))
    apply = AsyncMock(return_value=_apply_result())
    monkeypatch.setattr("services.role_automation.apply", apply)
    await sync.sync_level_roles(
        1, 51, msg.guild, 10, client=msg.bot, joined=member.joined_at,
        work=work, previous_level=4,
    )
    apply.assert_awaited_once()
    expected = [10] if offset < 0 else [5, 10]
    assert [p.add_role_id for p in apply.await_args.args[1]] == expected


@pytest.mark.parametrize("work", [False, True])
async def test_later_level_cannot_swallow_a_delayed_stack_crossing(monkeypatch, work):
    from services import xp_role_sync as sync

    msg, member = _message([])
    monkeypatch.setattr(sync, "get_xp_threshold_roles", AsyncMock(return_value=_XP_ROWS))
    monkeypatch.setattr(sync.db, "get_xp_threshold_roles", AsyncMock(return_value=_XP_ROWS))
    monkeypatch.setattr(
        "services.role_exemption_service.get_exempt_role_ids",
        AsyncMock(return_value=ExemptRoleIds(frozenset(), frozenset())),
    )
    monkeypatch.setattr("services.role_exemption_service.xp_roles_stack", AsyncMock(return_value=True))
    apply = AsyncMock(return_value=_apply_result())
    monkeypatch.setattr("services.role_automation.apply", apply)
    # Both awards already committed. Deliver the later crossing first.
    for before, after in ((5, 10), (4, 5)):
        await sync.sync_level_roles(
            1, 51, msg.guild, after, client=msg.bot, joined=member.joined_at,
            work=work, previous_level=before,
        )
    assert [[p.add_role_id for p in call.args[1]] for call in apply.await_args_list] == [[10], [5]]


def test_replace_mode_never_uses_row_order_to_break_a_tie():
    from services import xp_role_sync as sync

    msg, _ = _message([])
    rows = [dict(row, level_required=10) for row in _XP_ROWS]
    for rules in (rows, rows[::-1]):
        assert sync._live_tiers(msg.guild, rules, 10, 9, stack=False) == []


async def test_edit_while_checking_chat_exemptions_refuses_the_original_award(monkeypatch):
    from services import xp_role_sync as sync

    msg, member = _message([])
    rows = [dict(_XP_ROWS[1])]
    monkeypatch.setattr(sync, "get_xp_threshold_roles", AsyncMock(return_value=rows))

    async def change_rules(_guild_id):
        rows[0]["role_id"] = 5
        return ExemptRoleIds(frozenset(), frozenset())

    monkeypatch.setattr("services.role_exemption_service.get_exempt_role_ids", change_rules)
    monkeypatch.setattr("services.role_exemption_service.xp_roles_stack", AsyncMock(return_value=True))
    apply = AsyncMock(return_value=_apply_result())
    monkeypatch.setattr("services.role_automation.apply", apply)
    await sync.sync_level_roles(
        1, 51, msg.guild, 10, client=msg.bot, joined=member.joined_at, previous_level=9
    )
    apply.assert_not_awaited()


@pytest.mark.parametrize("work", [False, True])
@pytest.mark.parametrize("later_tier", [False, True])
async def test_delayed_single_crossing_only_yields_to_a_higher_tier(monkeypatch, work, later_tier):
    from services import xp_role_sync as sync

    msg, member = _message([])
    rows = _XP_ROWS if later_tier else _XP_ROWS[:1]
    monkeypatch.setattr(sync, "get_xp_threshold_roles", AsyncMock(return_value=rows))
    monkeypatch.setattr(sync.db, "get_xp_threshold_roles", AsyncMock(return_value=rows))
    monkeypatch.setattr(
        "services.role_exemption_service.get_exempt_role_ids",
        AsyncMock(return_value=ExemptRoleIds(frozenset(), frozenset())),
    )
    monkeypatch.setattr("services.role_exemption_service.xp_roles_stack", AsyncMock(return_value=False))
    apply = AsyncMock(return_value=_apply_result())
    monkeypatch.setattr("services.role_automation.apply", apply)
    for before, after in ((5, 10), (4, 5)):
        await sync.sync_level_roles(
            1, 51, msg.guild, after, client=msg.bot, joined=member.joined_at,
            work=work, previous_level=before,
        )
    apply.assert_awaited_once()
    assert [p.add_role_id for p in apply.await_args.args[1]] == [10 if later_tier else 5]
