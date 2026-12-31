"""Existing servers can hold XP rules saved before role IDs (migration 056)."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import xp_role_sync as sync

JOIN = datetime(2026, 1, 1, tzinfo=timezone.utc)


@pytest.mark.xfail(
    strict=True,
    reason="one ID-less or deleted XP rule disables every single-mode XP reward",
)
async def test_one_legacy_rule_does_not_disable_other_level_rewards(monkeypatch):
    role = SimpleNamespace(id=100, name="Level 5")
    member = SimpleNamespace(id=7, roles=[], joined_at=JOIN, display_name="m")
    guild = SimpleNamespace(
        id=1, roles=[role], fetch_member=AsyncMock(return_value=member)
    )
    member.guild = guild
    rows = [
        {"role_name": "Level 5", "level_required": 5, "role_id": 100},
        {"role_name": "Old tier", "level_required": 50, "role_id": None},
    ]
    apply = AsyncMock(return_value=SimpleNamespace(succeeded=1, failed=0))
    patches = {
        "services.xp_role_sync.get_xp_threshold_roles": AsyncMock(return_value=rows),
        "services.xp_role_sync.role_grants.timed_roles": AsyncMock(
            return_value=frozenset()
        ),
        "services.xp_role_sync.db.get_xp": AsyncMock(return_value={"level": 5}),
        "services.role_exemption_service.get_exempt_role_ids": AsyncMock(
            return_value=SimpleNamespace(xp=frozenset())
        ),
        "services.role_exemption_service.xp_roles_stack": AsyncMock(
            return_value=False
        ),
        "services.role_automation.apply": apply,
    }
    for target, value in patches.items():
        monkeypatch.setattr(target, value)
    monkeypatch.setattr(sync.resources, "resolve_member", lambda *_: member)
    monkeypatch.setattr(
        sync.resources,
        "resolve_role",
        lambda _g, role_id=None, name=None: role if role_id == 100 else None,
    )
    client = SimpleNamespace(get_guild=lambda _: guild)

    await sync.sync_level_roles(1, 7, guild, 5, client=client, joined=JOIN)

    apply.assert_awaited_once()
