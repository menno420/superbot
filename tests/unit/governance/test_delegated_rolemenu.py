"""The typed menu builder must respect the same scope as the delegated hub."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import governance
from governance import resolver
from governance.models import GovernanceContext, SubsystemState


@pytest.mark.asyncio
async def test_delegated_rolemenu_rechecks_permission_and_scope(monkeypatch):
    permissions = SimpleNamespace(manage_roles=True)
    member = SimpleNamespace(
        id=123, guild=SimpleNamespace(id=100), guild_permissions=permissions
    )
    ctx = GovernanceContext(guild_id=100, channel_id=200, member=member)
    visible = set()
    monkeypatch.setattr(
        governance, "get_visible_subsystems", AsyncMock(return_value=visible)
    )
    monkeypatch.setattr(
        governance,
        "resolve_cleanup_policy",
        AsyncMock(return_value=SimpleNamespace(send_feedback=False)),
    )
    monkeypatch.setattr(
        resolver, "_resolve_member_tier", AsyncMock(return_value="user")
    )
    overrides = AsyncMock(return_value=({"role": SubsystemState.ENABLED}, {}, {}))
    monkeypatch.setattr(resolver, "_resolve_visibility_overrides", overrides)

    assert (await governance.resolve_command_policy(ctx, "rolemenu")).allowed
    assert "role" not in visible
    assert not (await governance.resolve_command_policy(ctx, "modmenu")).allowed
    permissions.manage_roles = False
    assert not (await governance.resolve_command_policy(ctx, "rolemenu")).allowed
    overrides.assert_awaited_once()

    permissions.manage_roles = True
    overrides.return_value = ({"role": SubsystemState.DISABLED}, {}, {})
    assert not (await governance.resolve_command_policy(ctx, "rolemenu")).allowed
    assert overrides.await_count == 2
