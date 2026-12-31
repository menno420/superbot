"""A timer from an earlier membership must not strip the new one's role."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import role_grants_service as svc


@pytest.mark.xfail(
    strict=True,
    reason="role_grants has no join instant; a pre-rejoin timer removes a re-given role",
)
async def test_timer_set_before_a_rejoin_leaves_the_role_alone(monkeypatch):
    now = datetime.now(tz=timezone.utc)
    granted = now - timedelta(days=10)  # timer written in the first membership
    joined = now - timedelta(days=2)  # left, rejoined, staff re-gave the role
    deadline = now - timedelta(minutes=1)
    assert granted < joined < deadline
    role = SimpleNamespace(id=42)
    member = SimpleNamespace(
        id=5, joined_at=joined, roles=[role], remove_roles=AsyncMock()
    )
    guild = SimpleNamespace(
        id=1, unavailable=False, fetch_member=AsyncMock(return_value=member)
    )
    monkeypatch.setattr(svc.resources, "resolve_role", lambda *_a, **_k: role)
    monkeypatch.setattr(
        svc.grants_db, "still_expired", AsyncMock(return_value=deadline)
    )
    monkeypatch.setattr(svc.grants_db, "delete_grant", AsyncMock(return_value=True))
    monkeypatch.setattr(svc, "_emit", AsyncMock())

    await svc._expire(1, 5, guild, 42, 9, now)

    member.remove_roles.assert_not_awaited()
