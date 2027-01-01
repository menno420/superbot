"""Returning owners should see paused rules before staging new tiers."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from utils.db import roles as roles_db
from views.setup.sections.roles import _read_current_summary


@pytest.mark.asyncio
async def test_unlinked_zero_day_rule_is_visible(monkeypatch):
    rows = [{"role_name": "New", "days_required": 0, "role_id": None}]
    read = AsyncMock(return_value=rows)
    monkeypatch.setattr(roles_db, "get_role_thresholds", read)
    summary = await _read_current_summary(SimpleNamespace(id=71))
    read.assert_awaited_once_with(71)
    assert summary
    assert "New" in summary
    assert "0d" in summary
    assert "paused" in summary
    assert "Diagnostics" in summary


@pytest.mark.asyncio
async def test_unlinked_shared_rule_beyond_preview(monkeypatch):
    rows = [
        {"role_name": "A" * 100, "role_id": i + 1, "days_required": i + 1}
        for i in range(12)
    ]
    rows.append(
        dict(
            role_name="Legacy", days_required=30, level_required=5, xp_auto_assign=True
        )
    )
    monkeypatch.setattr(roles_db, "get_role_thresholds", AsyncMock(return_value=rows))
    summary = await _read_current_summary(SimpleNamespace(id=71))
    assert summary
    assert len(summary) <= 1024
    assert "Legacy" in summary
    assert "30d" in summary
    assert "XP level 5" in summary
    assert "1 rule" in summary
    assert "Diagnostics" in summary


@pytest.mark.asyncio
async def test_linked_xp_only_does_not_imply_join_role(monkeypatch):
    row = dict(
        role_id=3,
        role_name="XP",
        days_required=0,
        level_required=5,
        xp_auto_assign=True,
    )
    monkeypatch.setattr(roles_db, "get_role_thresholds", AsyncMock(return_value=[row]))
    summary = await _read_current_summary(SimpleNamespace(id=71))
    assert summary
    assert "XP level 5" in summary
    assert "0d" not in summary
    assert "paused" not in summary
