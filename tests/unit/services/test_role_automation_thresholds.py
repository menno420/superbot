"""Tests for the audited threshold-setter seam in role_automation (PR11).

``set_time_threshold`` / ``set_xp_threshold`` give the auto-role
thresholds a single audited service seam so the setup wizard's
``set_role_threshold`` op can route through a service (not raw DB) and
the change surfaces on the audit channel.  Pins:

* the canonical DB writer is called with id-groundwork captured,
* the XP path invalidates the XP-threshold cache,
* both emit the ``audit.action_recorded`` companion and return a
  ``mutation_id``.

DB-free: the canonical writers + cache + audit emit are patched.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services import role_automation
from utils.db.roles import ThresholdConflictError


@pytest.mark.asyncio
async def test_set_time_threshold_writes_and_audits():
    with (
        patch(
            "utils.db.roles.set_role_threshold",
            new_callable=AsyncMock,
        ) as writer,
        patch(
            "services.role_automation.emit_audit_action",
            new_callable=AsyncMock,
        ) as emit,
    ):
        mid = await role_automation.set_time_threshold(
            guild_id=1,
            role_id=555,
            role_name="Veteran",
            days=7,
            actor_id=99,
        )

    assert mid  # a mutation_id is returned
    writer.assert_awaited_once()
    args, kwargs = writer.await_args.args, writer.await_args.kwargs
    assert args[0] == 1  # guild_id
    assert args[1] == "Veteran"  # role_name (the row key)
    assert args[2] == 7  # days
    # id-groundwork captured so a rename does not orphan the tier.
    assert kwargs["role_id"] == 555
    assert kwargs["display_name"] == "Veteran"

    emit.assert_awaited_once()
    ekw = emit.await_args.kwargs
    assert ekw["subsystem"] == "role_automation"
    assert ekw["mutation_type"] == "set_time_threshold"
    assert ekw["target"] == "role:555"
    assert ekw["guild_id"] == 1
    assert ekw["actor_id"] == 99
    assert ekw["new_value"] == "7d"
    assert ekw["mutation_id"] == mid


@pytest.mark.asyncio
async def test_set_time_threshold_name_only_when_role_id_none():
    """``role_id=None`` (the legacy free-text ``!setrole`` path, where the named
    role may not exist) still writes + audits; the audit target falls back to the
    role name since there is no id to reference.
    """
    with (
        patch(
            "utils.db.roles.set_role_threshold",
            new_callable=AsyncMock,
        ) as writer,
        patch(
            "services.role_automation.emit_audit_action",
            new_callable=AsyncMock,
        ) as emit,
    ):
        mid = await role_automation.set_time_threshold(
            guild_id=1,
            role_id=None,
            role_name="Ghost",
            days=5,
            actor_id=99,
        )

    assert mid
    writer.assert_awaited_once()
    assert writer.await_args.kwargs["role_id"] is None
    emit.assert_awaited_once()
    assert emit.await_args.kwargs["target"] == "role:Ghost"  # name fallback


@pytest.mark.asyncio
async def test_set_xp_threshold_writes_invalidates_and_audits():
    invalidate = MagicMock()
    with (
        patch(
            "utils.db.roles.set_role_xp_threshold",
            new_callable=AsyncMock,
        ) as writer,
        patch(
            "utils.guild_config_accessors.invalidate_xp_threshold_roles",
            invalidate,
        ),
        patch(
            "services.role_automation.emit_audit_action",
            new_callable=AsyncMock,
        ) as emit,
    ):
        mid = await role_automation.set_xp_threshold(
            guild_id=1,
            role_id=777,
            role_name="Pro",
            level=25,
            actor_id=99,
        )

    assert mid
    writer.assert_awaited_once()
    args, kwargs = writer.await_args.args, writer.await_args.kwargs
    assert args[0] == 1  # guild_id
    assert args[1] == "Pro"  # role_name
    assert args[2] == 25  # level_required
    assert args[3] is True  # auto_assign (default)
    assert kwargs["role_id"] == 777
    assert kwargs["display_name"] == "Pro"

    # The live XP listener reads a cache that must be dropped on write.
    invalidate.assert_called_once_with(1)

    emit.assert_awaited_once()
    ekw = emit.await_args.kwargs
    assert ekw["mutation_type"] == "set_xp_threshold"
    assert ekw["target"] == "role:777"
    assert ekw["new_value"] == "L25"
    assert ekw["mutation_id"] == mid


# ---------------------------------------------------------------------------
# Audited clear seam (Batch 3, RS06) — the field-specific removals route
# through the service: old-value read for the audit row, canonical clear
# primitive, XP-cache invalidation, audit emit, mutation_id returned.
# ---------------------------------------------------------------------------


def _clear_patches(old_rows):
    return (
        patch(
            "utils.db.roles.get_role_thresholds",
            AsyncMock(return_value=old_rows),
        ),
        patch(
            "utils.guild_config_accessors.invalidate_xp_threshold_roles",
        ),
        patch(
            "services.role_automation.emit_audit_action",
            new_callable=AsyncMock,
        ),
    )


@pytest.mark.asyncio
async def test_clear_time_threshold_clears_invalidates_and_audits():
    old_rows = [
        {
            "role_name": "Veteran",
            "days_required": 7,
            "level_required": None,
            "xp_auto_assign": False,
            "role_id": 555,
            "display_name": "Veteran",
        },
    ]
    get_mock, inval_mock, emit_mock = _clear_patches(old_rows)
    with (
        get_mock,
        patch(
            "utils.db.roles.clear_role_time_threshold",
            new_callable=AsyncMock,
        ) as clearer,
        inval_mock as inval,
        emit_mock as emit,
    ):
        mid = await role_automation.clear_time_threshold(
            guild_id=1,
            role_name="Veteran",
            role_id=555,
            actor_id=99,
        )

    assert mid
    clearer.assert_awaited_once_with(1, "Veteran", role_id=555)
    # The row may drop entirely (no XP tier left) — the cache must refresh.
    inval.assert_called_once_with(1)
    emit.assert_awaited_once()
    ekw = emit.await_args.kwargs
    assert ekw["subsystem"] == "role_automation"
    assert ekw["mutation_type"] == "clear_time_threshold"
    assert ekw["target"] == "role:555"  # id-keyed from the stored row
    assert ekw["prev_value"] == "7d"  # the real old tier, not None
    assert ekw["new_value"] is None
    assert ekw["mutation_id"] == mid


@pytest.mark.asyncio
async def test_clear_xp_threshold_clears_invalidates_and_audits():
    old_rows = [
        {
            "role_name": "Sage",
            "days_required": 0,
            "level_required": 20,
            "xp_auto_assign": True,
            "role_id": None,  # name-keyed legacy row
            "display_name": None,
        },
    ]
    get_mock, inval_mock, emit_mock = _clear_patches(old_rows)
    with (
        get_mock,
        patch(
            "utils.db.roles.clear_role_xp_threshold",
            new_callable=AsyncMock,
        ) as clearer,
        inval_mock as inval,
        emit_mock as emit,
    ):
        mid = await role_automation.clear_xp_threshold(
            guild_id=1,
            role_name="Sage",
            role_id=None,
            actor_id=99,
        )

    assert mid
    clearer.assert_awaited_once_with(1, "Sage", role_id=None)
    inval.assert_called_once_with(1)
    ekw = emit.await_args.kwargs
    assert ekw["mutation_type"] == "clear_xp_threshold"
    assert ekw["target"] == "role:Sage"  # name fallback when no id captured
    assert ekw["prev_value"] == "L20"
    assert ekw["new_value"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("tier", ["time", "xp"])
@pytest.mark.parametrize("replacement", [[], [{"role_name": "Ghost", "role_id": 22}]])
async def test_clear_rejects_vanished_or_replaced_rule(tier, replacement):
    get_mock, inval_mock, emit_mock = _clear_patches(old_rows=replacement)
    with (
        get_mock,
        patch(
            f"utils.db.roles.clear_role_{tier}_threshold",
            new_callable=AsyncMock,
        ) as clearer,
        inval_mock as inval,
        emit_mock as emit,
        pytest.raises(ThresholdConflictError),
    ):
        clear = getattr(role_automation, f"clear_{tier}_threshold")
        await clear(guild_id=1, role_name="Ghost", role_id=11, actor_id=99)

    clearer.assert_not_awaited()
    inval.assert_not_called()
    emit.assert_not_awaited()


@pytest.mark.asyncio
async def test_rejected_xp_save_does_not_claim_success():
    with (
        patch(
            "utils.db.roles.set_role_xp_threshold", side_effect=ThresholdConflictError
        ),
        patch("utils.guild_config_accessors.invalidate_xp_threshold_roles") as inval,
        patch("services.role_automation.emit_audit_action") as emit,
        pytest.raises(ThresholdConflictError),
    ):
        await role_automation.set_xp_threshold(
            guild_id=1, role_name="Ghost", role_id=11, level=8, actor_id=99
        )
    inval.assert_not_called()
    emit.assert_not_awaited()


@pytest.mark.asyncio
async def test_edit_prefers_renamed_id_over_a_name_only_rule():
    rows = [
        {"role_id": None, "role_name": "New", "days_required": 1},
        {"role_id": 11, "role_name": "Old", "days_required": 5},
    ]
    role = MagicMock(id=11)
    role.name = "New"
    with patch("utils.db.roles.get_role_thresholds", AsyncMock(return_value=rows)):
        assert await role_automation.stored_threshold(1, role) == rows[1]
