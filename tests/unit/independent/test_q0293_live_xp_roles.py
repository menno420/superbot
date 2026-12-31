"""Independent checks of the live XP role path changed by the Q-0293 stack."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import xp_role_sync
from services.role_exemption_service import ExemptRoleIds

JOIN = datetime(2026, 12, 1, tzinfo=timezone.utc)


async def _level_up(monkeypatch, rows, roles, *, stack):
    """Run the real sync and planner; return the role IDs sent to apply()."""
    guild = SimpleNamespace(id=1, roles=roles)
    member = SimpleNamespace(
        id=51, guild=guild, joined_at=JOIN, roles=[], display_name="u"
    )
    guild.get_role = lambda rid: next((r for r in roles if r.id == rid), None)
    guild.get_member = lambda uid: member
    guild.fetch_member = AsyncMock(return_value=member)
    client = SimpleNamespace(get_guild=lambda gid: guild)
    monkeypatch.setattr(
        xp_role_sync, "get_xp_threshold_roles", AsyncMock(return_value=rows)
    )
    monkeypatch.setattr(xp_role_sync.db, "get_xp", AsyncMock(return_value={"level": 5}))
    monkeypatch.setattr(
        xp_role_sync.role_grants,
        "timed_roles",
        AsyncMock(return_value=frozenset()),
    )
    monkeypatch.setattr(
        "services.role_exemption_service.get_exempt_role_ids",
        AsyncMock(return_value=ExemptRoleIds(frozenset(), frozenset())),
    )
    monkeypatch.setattr(
        "services.role_exemption_service.xp_roles_stack",
        AsyncMock(return_value=stack),
    )
    apply = AsyncMock(
        return_value=SimpleNamespace(succeeded=1, failed=0, failures=())
    )
    monkeypatch.setattr("services.role_automation.apply", apply)
    await xp_role_sync.sync_level_roles(
        1, 51, guild, 5, client=client, joined=JOIN
    )
    if not apply.await_args:
        return []
    return [plan.add_role_id for plan in apply.await_args.args[1]]


def _row(role_id, name, level):
    return {"role_id": role_id, "role_name": name, "level_required": level}


@pytest.mark.parametrize("stack", [True, False])
@pytest.mark.xfail(
    strict=True,
    reason="Live XP sync dropped the unique-name fallback: legacy rules without a "
    "stored role ID silently stop granting (time automation and import still do).",
)
async def test_legacy_name_only_rule_with_unique_role_still_grants(monkeypatch, stack):
    roles = [SimpleNamespace(id=5, name="Regular")]
    assert await _level_up(
        monkeypatch, [_row(None, "Regular", 5)], roles, stack=stack
    ) == [5]


@pytest.mark.xfail(
    strict=True,
    reason="Replace mode: one deleted role anywhere in the ladder (even a higher, "
    "unreached tier) silently disables every XP role grant in the server.",
)
async def test_deleted_higher_tier_does_not_disable_earned_tier(monkeypatch):
    roles = [SimpleNamespace(id=5, name="Regular")]
    rows = [_row(5, "Regular", 5), _row(999, "Deleted", 50)]
    assert await _level_up(monkeypatch, rows, roles, stack=False) == [5]


async def test_stack_mode_skips_only_the_deleted_tier(monkeypatch):
    roles = [SimpleNamespace(id=5, name="Regular")]
    rows = [_row(5, "Regular", 5), _row(999, "Deleted", 50)]
    assert await _level_up(monkeypatch, rows, roles, stack=True) == [5]
