"""Tests for services.reaction_role_service — the audited reaction-role seam.

Pins the finding this module closes: reaction-role config writes now emit
``audit.action_recorded`` (subsystem ``role``) like every other role mutation,
instead of going straight to the DB layer from the cog.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from services import reaction_role_service as rrs


@pytest.mark.asyncio
async def test_bind_emoji_persists_and_audits():
    with (
        patch.object(rrs.db, "add_reaction_role", new=AsyncMock()) as add_mock,
        patch(
            "services.audit_events.emit_audit_action",
            new=AsyncMock(return_value=True),
        ) as audit_mock,
    ):
        await rrs.bind_emoji(1, 555, "🎮", 42, actor_id=99)

    add_mock.assert_awaited_once_with(1, 555, "🎮", 42)
    audit_mock.assert_awaited_once()
    kwargs = audit_mock.await_args.kwargs
    assert kwargs["subsystem"] == "role"
    assert kwargs["mutation_type"] == "set_reaction_role"
    assert kwargs["target"] == "role:42"
    assert kwargs["guild_id"] == 1
    assert kwargs["actor_id"] == 99
    assert "message=555" in kwargs["new_value"]
    assert "emoji=🎮" in kwargs["new_value"]


@pytest.mark.asyncio
async def test_unbind_emoji_reads_prev_role_then_removes_and_audits():
    with (
        patch.object(
            rrs.db,
            "get_reaction_role",
            new=AsyncMock(return_value=42),
        ) as get_mock,
        patch.object(rrs.db, "remove_reaction_role", new=AsyncMock()) as rm_mock,
        patch(
            "services.audit_events.emit_audit_action",
            new=AsyncMock(return_value=True),
        ) as audit_mock,
    ):
        assert await rrs.unbind_emoji(1, 555, "🎮", actor_id=99)

    get_mock.assert_awaited_once_with(1, 555, "🎮")
    rm_mock.assert_awaited_once_with(1, 555, "🎮", 42)
    kwargs = audit_mock.await_args.kwargs
    assert kwargs["mutation_type"] == "remove_reaction_role"
    # The audit row names the role that *was* bound (resolved before removal).
    assert kwargs["target"] == "role:42"
    assert kwargs["new_value"] is None


@pytest.mark.asyncio
async def test_unbind_unknown_binding_audits_without_a_role():
    with (
        patch.object(rrs.db, "get_reaction_role", new=AsyncMock(return_value=None)),
        patch.object(rrs.db, "remove_reaction_role", new=AsyncMock()) as delete,
        patch(
            "services.audit_events.emit_audit_action",
            new=AsyncMock(return_value=True),
        ) as audit_mock,
    ):
        assert not await rrs.unbind_emoji(1, 555, "❓", actor_id=99)
    delete.assert_not_awaited()
    assert audit_mock.await_args.kwargs["mutation_type"] == "reaction_role_not_found"

    # No role resolved → the audit target falls back, never raises.
    assert audit_mock.await_args.kwargs["target"] == "role:unknown"


@pytest.mark.asyncio
async def test_reads_pass_through_to_db():
    with (
        patch.object(
            rrs.db,
            "get_reaction_role",
            new=AsyncMock(return_value=7),
        ) as get_mock,
        patch.object(
            rrs.db,
            "get_all_reaction_roles",
            new=AsyncMock(return_value=[{"x": 1}]),
        ) as list_mock,
    ):
        assert await rrs.get_binding(1, 555, "🎮") == 7
        assert await rrs.list_bindings(1) == [{"x": 1}]

    get_mock.assert_awaited_once_with(1, 555, "🎮")
    list_mock.assert_awaited_once_with(1)


# ---------------------------------------------------------------------------
# PR 3 — per-message modes + the mode-aware emoji-surface handlers
# ---------------------------------------------------------------------------


class _Role:
    def __init__(self, rid: int) -> None:
        self.id = rid


_JOIN = datetime(2026, 12, 30, tzinfo=timezone.utc)


class _Member:
    def __init__(self, role_ids: list[int]) -> None:
        self.id = 5
        self.joined_at = _JOIN
        self.roles = [_Role(r) for r in role_ids]


class _Guild:
    def __init__(self, gid: int = 1, *, live_roles: set[int] | None = None) -> None:
        self.id = gid
        self.cached = _Member([])
        self.fetch_member = AsyncMock(return_value=self.cached)
        # ``None`` → every role resolves (the default for the assignment tests, so
        # the dead-binding self-heal never fires); a set → only those ids resolve.
        self._live_roles = live_roles

    def get_member(self, uid: int) -> _Member | None:
        return self.cached

    def get_role(self, rid: int) -> _Role | None:
        if self._live_roles is None or rid in self._live_roles:
            return _Role(rid)
        return None


def _enabled(value: bool = True) -> AsyncMock:
    return AsyncMock(return_value=value)


@pytest.mark.asyncio
async def test_reaction_roles_enabled_defaults_true():
    with patch(
        "services.settings_resolution.resolve_value",
        new=AsyncMock(return_value=True),
    ) as resolve_mock:
        assert await rrs.reaction_roles_enabled(1) is True
    # The literal call the settings-parity invariant scans for.
    resolve_mock.assert_awaited_once_with(1, "role", "reaction_roles_enabled", True)


@pytest.mark.asyncio
async def test_handle_reaction_add_normal_adds_role():
    guild = _Guild(1)
    member = _Member([])
    with (
        patch.object(rrs.db, "get_reaction_role", new=AsyncMock(return_value=42)),
        patch.object(rrs, "reaction_roles_enabled", new=_enabled(True)),
        patch.object(
            rrs.db,
            "get_reaction_message_mode",
            new=AsyncMock(return_value="normal"),
        ),
        patch.object(
            rrs,
            "_apply",
            new=AsyncMock(return_value=rrs.RoleMenuOutcome(added=(42,))),
        ) as apply_mock,
    ):
        outcome, strip = await rrs.handle_reaction_add(guild, member, 555, "🎮")

    assert strip is False
    assert outcome is not None and outcome.added == (42,)
    assert apply_mock.await_args.kwargs["to_add"] == (42,)
    assert apply_mock.await_args.kwargs["to_remove"] == ()


@pytest.mark.asyncio
async def test_handle_reaction_add_unique_swaps_siblings():
    guild = _Guild(1)
    member = _Member([10, 42])  # holds a sibling (10) + the clicked role (42)
    guild.fetch_member = AsyncMock(return_value=member)
    with (
        patch.object(rrs.db, "get_reaction_role", new=AsyncMock(return_value=42)),
        patch.object(rrs, "reaction_roles_enabled", new=_enabled(True)),
        patch.object(
            rrs.db,
            "get_reaction_message_mode",
            new=AsyncMock(return_value="unique"),
        ),
        patch.object(
            rrs.db,
            "get_reaction_roles_for_message",
            new=AsyncMock(
                return_value=[{"role_id": 42}, {"role_id": 10}, {"role_id": 7}],
            ),
        ),
        patch.object(
            rrs,
            "_apply",
            new=AsyncMock(return_value=rrs.RoleMenuOutcome(added=(42,), removed=(10,))),
        ) as apply_mock,
    ):
        outcome, strip = await rrs.handle_reaction_add(guild, member, 555, "🎮")

    assert strip is False
    assert outcome is not None
    # Adds the clicked role, removes only the *held* sibling (10), not 7.
    assert apply_mock.await_args.kwargs["to_add"] == (42,)
    assert apply_mock.await_args.kwargs["to_remove"] == (10,)


@pytest.mark.asyncio
async def test_handle_reaction_add_verify_is_add_only_and_strips_reaction():
    guild = _Guild(1)
    member = _Member([])
    with (
        patch.object(rrs.db, "get_reaction_role", new=AsyncMock(return_value=42)),
        patch.object(rrs, "reaction_roles_enabled", new=_enabled(True)),
        patch.object(
            rrs.db,
            "get_reaction_message_mode",
            new=AsyncMock(return_value="verify"),
        ),
        patch.object(
            rrs,
            "_apply",
            new=AsyncMock(return_value=rrs.RoleMenuOutcome(added=(42,))),
        ) as apply_mock,
    ):
        outcome, strip = await rrs.handle_reaction_add(guild, member, 555, "🎮")

    assert strip is True  # caller removes the member's reaction
    assert outcome is not None
    assert apply_mock.await_args.kwargs["to_remove"] == ()


@pytest.mark.asyncio
async def test_handle_reaction_add_skips_when_disabled():
    member = _Member([])
    with (
        patch.object(rrs.db, "get_reaction_role", new=AsyncMock(return_value=42)),
        patch.object(rrs, "reaction_roles_enabled", new=_enabled(False)),
        patch.object(rrs, "_apply", new=AsyncMock()) as apply_mock,
    ):
        outcome, strip = await rrs.handle_reaction_add(_Guild(1), member, 555, "🎮")

    assert (outcome, strip) == (None, False)
    apply_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_reaction_add_unbound_emoji_is_noop():
    with (
        patch.object(rrs.db, "get_reaction_role", new=AsyncMock(return_value=None)),
        patch.object(rrs, "_apply", new=AsyncMock()) as apply_mock,
    ):
        assert await rrs.handle_reaction_add(_Guild(1), _Member([]), 555, "❓") == (
            None,
            False,
        )
    apply_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_reaction_remove_normal_removes_but_verify_does_not():
    member = _Member([42])
    common = {
        "get_reaction_role": AsyncMock(return_value=42),
    }
    with (
        patch.object(rrs.db, "get_reaction_role", new=common["get_reaction_role"]),
        patch.object(rrs, "reaction_roles_enabled", new=_enabled(True)),
        patch.object(
            rrs.db,
            "get_reaction_message_mode",
            new=AsyncMock(return_value="normal"),
        ),
        patch.object(
            rrs,
            "_apply",
            new=AsyncMock(return_value=rrs.RoleMenuOutcome(removed=(42,))),
        ) as apply_mock,
    ):
        out = await rrs.handle_reaction_remove(_Guild(1), member, 555, "🎮")
    assert out is not None and out.removed == (42,)
    assert apply_mock.await_args.kwargs["to_remove"] == (42,)

    with (
        patch.object(rrs.db, "get_reaction_role", new=AsyncMock(return_value=42)),
        patch.object(rrs, "reaction_roles_enabled", new=_enabled(True)),
        patch.object(
            rrs.db,
            "get_reaction_message_mode",
            new=AsyncMock(return_value="verify"),
        ),
        patch.object(rrs, "_apply", new=AsyncMock()) as verify_apply,
    ):
        assert await rrs.handle_reaction_remove(_Guild(1), member, 555, "🎮") is None
    verify_apply.assert_not_awaited()


@pytest.mark.asyncio
async def test_set_message_mode_validates_and_audits():
    with (
        patch.object(rrs.db, "set_reaction_message_mode", new=AsyncMock()) as set_mock,
        patch(
            "services.audit_events.emit_audit_action",
            new=AsyncMock(return_value=True),
        ) as audit_mock,
    ):
        stored = await rrs.set_message_mode(
            guild_id=1,
            message_id=555,
            mode="bogus",  # invalid → coerced to 'normal'
            actor_id=99,
        )

    assert stored == "normal"
    set_mock.assert_awaited_once_with(1, 555, "normal")
    kwargs = audit_mock.await_args.kwargs
    assert kwargs["subsystem"] == "role"
    assert kwargs["mutation_type"] == "set_reaction_mode"
    assert kwargs["target"] == "reaction_message:555"


# ---------------------------------------------------------------------------
# PR 5 — pickup analytics recorded through the central _apply seam
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_record_pickups_increments_both_counters():
    with (
        patch.object(rrs.menus_db, "record_pickup", new=AsyncMock()) as pick_mock,
        patch.object(rrs.menus_db, "record_removal", new=AsyncMock()) as rm_mock,
    ):
        await rrs._record_pickups(1, (10, 20), (30,))

    assert pick_mock.await_count == 2
    rm_mock.assert_awaited_once_with(1, 30)


@pytest.mark.asyncio
async def test_record_pickups_swallows_errors():
    # Analytics is non-critical: a stats-write failure must never propagate (it
    # would otherwise abort the role assignment in _apply).
    with patch.object(
        rrs.menus_db,
        "record_pickup",
        new=AsyncMock(side_effect=RuntimeError("db down")),
    ):
        await rrs._record_pickups(1, (10,), ())  # must not raise


# ---------------------------------------------------------------------------
# Dead-binding cleanup (owner-directed, 2026-06-21) — remove bindings whose role
# was deleted; live bindings untouched.
# ---------------------------------------------------------------------------


def _resolve_only(*live_ids: int):
    def _fake(_guild, *, role_id):
        return object() if role_id in live_ids else None

    return _fake


@pytest.mark.asyncio
async def test_prune_dead_bindings_removes_only_deleted_role_bindings():
    rows = [
        {"message_id": 1, "emoji": "💀", "role_id": 10},  # live
        {"message_id": 1, "emoji": "❤️", "role_id": 20},  # dead
        {"message_id": 2, "emoji": "🔥", "role_id": 30},  # dead
    ]
    with (
        patch.object(rrs, "list_bindings", new=AsyncMock(return_value=rows)),
        patch("core.runtime.resources.resolve_role", side_effect=_resolve_only(10)),
        patch.object(rrs, "unbind_emoji", new=AsyncMock()) as unbind,
    ):
        removed = await rrs.prune_dead_bindings(_Guild(1), actor_id=99)

    assert [r["emoji"] for r in removed] == ["❤️", "🔥"]
    assert unbind.await_count == 2
    unbind.assert_any_await(1, 1, "❤️", actor_id=99, expected_role_id=20)
    unbind.assert_any_await(1, 2, "🔥", actor_id=99, expected_role_id=30)


@pytest.mark.asyncio
async def test_prune_dead_bindings_noop_when_all_live():
    rows = [{"message_id": 1, "emoji": "💀", "role_id": 10}]
    with (
        patch.object(rrs, "list_bindings", new=AsyncMock(return_value=rows)),
        patch("core.runtime.resources.resolve_role", side_effect=_resolve_only(10)),
        patch.object(rrs, "unbind_emoji", new=AsyncMock()) as unbind,
    ):
        removed = await rrs.prune_dead_bindings(_Guild(1), actor_id=99)

    assert removed == []
    unbind.assert_not_awaited()


@pytest.mark.asyncio
async def test_count_dead_bindings():
    rows = [
        {"message_id": 1, "emoji": "💀", "role_id": 10},
        {"message_id": 1, "emoji": "❤️", "role_id": 20},
    ]
    with (
        patch.object(rrs, "list_bindings", new=AsyncMock(return_value=rows)),
        patch("core.runtime.resources.resolve_role", side_effect=_resolve_only(10)),
    ):
        assert await rrs.count_dead_bindings(_Guild(1)) == 1


# ---------------------------------------------------------------------------
# Listener self-heal — a reaction on a binding whose role was deleted drops it
# automatically (owner idea, 2026-06-21).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_self_heal_removes_binding_when_role_deleted():
    guild = _Guild(1, live_roles=set())  # role 42 no longer exists
    with patch.object(rrs, "unbind_emoji", new=AsyncMock()) as unbind:
        healed = await rrs._self_heal_dead_binding(guild, 555, "💀", 42)
    assert healed is True
    unbind.assert_awaited_once_with(
        1, 555, "💀", actor_id=None, actor_type="system", expected_role_id=42
    )


@pytest.mark.asyncio
async def test_self_heal_keeps_binding_when_role_live():
    guild = _Guild(1, live_roles={42})
    with patch.object(rrs, "unbind_emoji", new=AsyncMock()) as unbind:
        healed = await rrs._self_heal_dead_binding(guild, 555, "💀", 42)
    assert healed is False
    unbind.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_reaction_add_self_heals_dead_binding():
    guild = _Guild(1, live_roles=set())  # the bound role 42 was deleted
    with (
        patch.object(rrs.db, "get_reaction_role", new=AsyncMock(return_value=42)),
        patch.object(rrs, "reaction_roles_enabled", new=_enabled(True)),
        patch.object(rrs, "unbind_emoji", new=AsyncMock()) as unbind,
        patch.object(rrs, "_apply", new=AsyncMock()) as apply_mock,
    ):
        outcome, strip = await rrs.handle_reaction_add(guild, _Member([]), 555, "💀")
    assert (outcome, strip) == (None, False)
    apply_mock.assert_not_awaited()  # dead binding → no assignment attempted
    unbind.assert_awaited_once_with(
        1, 555, "💀", actor_id=None, actor_type="system", expected_role_id=42
    )


@pytest.mark.asyncio
async def test_handle_reaction_remove_self_heals_dead_binding():
    guild = _Guild(1, live_roles=set())
    with (
        patch.object(rrs.db, "get_reaction_role", new=AsyncMock(return_value=42)),
        patch.object(rrs, "reaction_roles_enabled", new=_enabled(True)),
        patch.object(rrs, "unbind_emoji", new=AsyncMock()) as unbind,
        patch.object(rrs, "_apply", new=AsyncMock()) as apply_mock,
    ):
        outcome = await rrs.handle_reaction_remove(guild, _Member([42]), 555, "💀")
    assert outcome is None
    apply_mock.assert_not_awaited()
    unbind.assert_awaited_once_with(
        1, 555, "💀", actor_id=None, actor_type="system", expected_role_id=42
    )


@pytest.mark.asyncio
async def test_changed_binding_during_unique_pick_cannot_grant_old_role():
    guild = _Guild(1)
    member = _Member([])
    guild.fetch_member = AsyncMock(return_value=member)
    with (
        patch.object(rrs.db, "get_reaction_role", new=AsyncMock(side_effect=[42, 43])),
        patch.object(rrs, "reaction_roles_enabled", new=_enabled(True)),
        patch.object(
            rrs.db, "get_reaction_message_mode", new=AsyncMock(return_value="unique")
        ),
        patch.object(
            rrs.db, "get_reaction_roles_for_message", new=AsyncMock(return_value=[])
        ),
        patch.object(rrs, "_apply", new=AsyncMock()) as apply_mock,
    ):
        assert await rrs.handle_reaction_add(guild, member, 555, "🎮") == (None, False)
    apply_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_stale_cleanup_and_picker_do_not_claim_success_or_audit_a_removal():
    rows = [{"message_id": 555, "emoji": "💀", "role_id": 42}]
    guild = _Guild(1, live_roles=set())
    with (
        patch.object(rrs, "list_bindings", new=AsyncMock(return_value=rows)),
        patch.object(rrs.db, "get_reaction_role", new=AsyncMock()) as read,
        patch.object(
            rrs.db, "remove_reaction_role", new=AsyncMock(return_value=False)
        ) as delete,
        patch.object(rrs, "_emit", new=AsyncMock()) as audit,
    ):
        assert not await rrs.unbind_emoji(
            1, 555, "💀", actor_id=99, expected_role_id=42
        )
        assert await rrs.prune_dead_bindings(guild, actor_id=99) == []
        assert await rrs._self_heal_dead_binding(guild, 555, "💀", 42)
    assert delete.await_count == 3
    for call in delete.await_args_list:
        assert call.args == (1, 555, "💀", 42)
    read.assert_not_awaited()
    audit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("adding,mode", [
    (True, "normal"), (True, "verify"), (True, "unique"),
    (False, "normal"), (False, "unique"),
])
@pytest.mark.parametrize("case", [
    "missing", "naive", "rejoin", "queued", "denied", "left", "missing_live", "ok",
])
async def test_bound_reaction_requires_same_membership(monkeypatch, adding, mode, case):
    import discord

    guild = _Guild()
    member = guild.cached
    live = _Member([10, 42])
    guild.fetch_member.return_value = live
    if case == "missing":
        member.joined_at = live.joined_at = None
    if case == "naive":
        member.joined_at = live.joined_at = _JOIN.replace(tzinfo=None)
    if case == "rejoin":
        live.joined_at += timedelta(seconds=1)
    if case == "missing_live":
        live.joined_at = None
    if case == "denied":
        guild.fetch_member.side_effect = discord.Forbidden(Mock(status=403), "denied")

    async def lookup(*args):
        if case == "queued":
            member.joined_at = live.joined_at = _JOIN + timedelta(seconds=1)
        if case == "left":
            guild.cached = None
        return 42

    monkeypatch.setattr(rrs.db, "get_reaction_role", lookup)
    monkeypatch.setattr(rrs, "reaction_roles_enabled", _enabled())
    monkeypatch.setattr(rrs.db, "get_reaction_message_mode", AsyncMock(return_value=mode))
    monkeypatch.setattr(rrs.db, "get_reaction_roles_for_message", AsyncMock(return_value=[]))
    apply = AsyncMock(return_value=rrs.RoleMenuOutcome())
    monkeypatch.setattr(rrs, "_apply", apply)
    if adding:
        _, strip = await rrs.handle_reaction_add(guild, member, 555, "x")
        assert strip == (case == "ok" and mode == "verify")
    else:
        await rrs.handle_reaction_remove(guild, member, 555, "x")
    if case == "ok":
        guild.fetch_member.assert_awaited_once_with(member.id)
        assert apply.await_args.args[0] is live
    else:
        apply.assert_not_awaited()


@pytest.mark.asyncio
async def test_raw_add_from_previous_join_cannot_use_new_cache(monkeypatch):
    from cogs.role_cog import RoleCog

    guild = _Guild()
    guild.cached.bot = False
    sender = _Member([])
    sender.joined_at -= timedelta(seconds=1)
    payload = SimpleNamespace(
        guild_id=guild.id, user_id=sender.id, member=sender, message_id=555, emoji="x"
    )
    cog = SimpleNamespace(bot=SimpleNamespace(user=SimpleNamespace(id=1), get_guild=lambda _: guild))
    handler = AsyncMock(return_value=(None, False))
    monkeypatch.setattr(rrs, "handle_reaction_add", handler)
    await RoleCog.on_raw_reaction_add(cog, payload)
    handler.assert_not_awaited()
    sender.joined_at = _JOIN
    await RoleCog.on_raw_reaction_add(cog, payload)
    handler.assert_awaited_once()
    payload.member = None
    await RoleCog.on_raw_reaction_add(cog, payload)
    handler.assert_awaited_once()


@pytest.mark.asyncio
async def test_verify_cannot_strip_a_new_members_reaction(monkeypatch):
    from cogs.role_cog import RoleCog

    guild = _Guild()
    guild.cached.bot = False
    sender = _Member([])
    payload = SimpleNamespace(
        guild_id=guild.id, user_id=sender.id, member=sender, message_id=555, emoji="x"
    )
    cog = SimpleNamespace(
        bot=SimpleNamespace(user=SimpleNamespace(id=1), get_guild=lambda _: guild),
        _strip_reaction=AsyncMock(),
    )

    async def verify(*args):
        guild.cached.joined_at += timedelta(seconds=1)
        return None, True

    monkeypatch.setattr(rrs, "handle_reaction_add", verify)
    await RoleCog.on_raw_reaction_add(cog, payload)
    cog._strip_reaction.assert_not_awaited()


@pytest.mark.asyncio
async def test_reaction_removal_rechecks_verify_mode_after_member_read(monkeypatch):
    guild = _Guild()
    monkeypatch.setattr(rrs.db, "get_reaction_role", AsyncMock(return_value=42))
    monkeypatch.setattr(rrs, "reaction_roles_enabled", _enabled())
    mode = AsyncMock(side_effect=["normal", "verify"])
    monkeypatch.setattr(rrs.db, "get_reaction_message_mode", mode)
    apply = AsyncMock()
    monkeypatch.setattr(rrs, "_apply", apply)
    assert await rrs.handle_reaction_remove(guild, guild.cached, 555, "x") is None
    apply.assert_not_awaited()


@pytest.fixture(autouse=True)
def _ordinary_timers(monkeypatch):
    monkeypatch.setattr("utils.db.role_menus.shared_choice_ids", AsyncMock(return_value=set()))
    monkeypatch.setattr("utils.db.role_grants.list_for_member", AsyncMock(return_value=[]))


@pytest.mark.asyncio
async def test_reaction_removal_preserves_interrupted_timer(monkeypatch):
    guild = _Guild()
    monkeypatch.setattr(rrs.db, "get_reaction_role", AsyncMock(return_value=42))
    monkeypatch.setattr(rrs, "reaction_roles_enabled", _enabled())
    monkeypatch.setattr(rrs.db, "get_reaction_message_mode", AsyncMock(return_value="normal"))
    monkeypatch.setattr(
        "utils.db.role_grants.list_for_member",
        AsyncMock(return_value=[{"role_id": 42, "expiry_started_at": _JOIN}]),
    )
    apply = AsyncMock()
    monkeypatch.setattr(rrs, "_apply", apply)
    result = await rrs.handle_reaction_remove(guild, guild.cached, 555, "x")
    assert result is not None and "Review timers" in result.note
    apply.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("adding", [True, False])
async def test_reaction_preserves_shared_role(monkeypatch, adding):
    guild = _Guild()
    monkeypatch.setattr(rrs.db, "get_reaction_role", AsyncMock(return_value=42))
    monkeypatch.setattr(rrs, "reaction_roles_enabled", _enabled())
    monkeypatch.setattr(rrs.db, "get_reaction_message_mode", AsyncMock(return_value="normal"))
    monkeypatch.setattr(rrs.menus_db, "shared_choice_ids", AsyncMock(return_value={42}))
    apply = AsyncMock()
    monkeypatch.setattr(rrs, "_apply", apply)
    if adding:
        result, strip = await rrs.handle_reaction_add(guild, guild.cached, 555, "x")
        assert not strip
    else:
        result = await rrs.handle_reaction_remove(guild, guild.cached, 555, "x")
    apply.assert_not_awaited()
    assert result is not None and "Nothing changed" in result.note


@pytest.mark.asyncio
@pytest.mark.parametrize("adding", [True, False])
async def test_reaction_rechecks_overlap_after_final_binding(monkeypatch, adding):
    guild = _Guild()
    binding = AsyncMock(return_value=42)
    monkeypatch.setattr(rrs.db, "get_reaction_role", binding)
    monkeypatch.setattr(rrs, "reaction_roles_enabled", _enabled())
    monkeypatch.setattr(rrs.db, "get_reaction_message_mode", AsyncMock(return_value="normal"))
    apply = AsyncMock(return_value=rrs.RoleMenuOutcome(removed=(42,)))
    monkeypatch.setattr(rrs, "_apply", apply)

    async def sources(guild_id):
        assert guild_id == guild.id
        return {42} if binding.await_count == 2 else set()

    monkeypatch.setattr(rrs.menus_db, "shared_choice_ids", sources)
    if adding:
        outcome, strip = await rrs.handle_reaction_add(guild, guild.cached, 555, "x")
        assert not strip
    else:
        outcome = await rrs.handle_reaction_remove(guild, guild.cached, 555, "x")
    apply.assert_not_awaited()
    assert outcome is not None and "Nothing changed" in outcome.note


@pytest.mark.asyncio
async def test_reaction_rechecks_binding_after_late_source_check(monkeypatch):
    guild = _Guild()
    monkeypatch.setattr(rrs.db, "get_reaction_role", AsyncMock(side_effect=[42, 42, 43]))
    monkeypatch.setattr(rrs, "reaction_roles_enabled", _enabled())
    monkeypatch.setattr(rrs.db, "get_reaction_message_mode", AsyncMock(return_value="normal"))
    apply = AsyncMock()
    monkeypatch.setattr(rrs, "_apply", apply)
    assert await rrs.handle_reaction_remove(guild, guild.cached, 555, "x") is None
    apply.assert_not_awaited()


@pytest.mark.asyncio
async def test_unique_reaction_keeps_unbound_sibling(monkeypatch):
    guild = _Guild()
    member = _Member([10])
    guild.fetch_member = AsyncMock(return_value=member)
    monkeypatch.setattr(rrs.db, "get_reaction_role", AsyncMock(return_value=42))
    monkeypatch.setattr(rrs, "reaction_roles_enabled", _enabled())
    monkeypatch.setattr(rrs.db, "get_reaction_message_mode", AsyncMock(return_value="unique"))
    monkeypatch.setattr(
        rrs.db,
        "get_reaction_roles_for_message",
        AsyncMock(side_effect=[[{"role_id": 42}, {"role_id": 10}], [{"role_id": 42}]]),
    )
    apply = AsyncMock(return_value=rrs.RoleMenuOutcome(removed=(10,)))
    monkeypatch.setattr(rrs, "_apply", apply)
    assert await rrs.handle_reaction_add(guild, member, 555, "x") == (None, False)
    apply.assert_not_awaited()
