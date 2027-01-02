"""A suggestion fills empty slots; it never moves a channel already chosen."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from services.setup_operations import SetupOperation
from views.setup.section_card import call_recommended_ops_builder


def _bind(subsystem: str, name: str) -> SetupOperation:
    return SetupOperation(
        "bind_channel",
        subsystem,
        binding_name=name,
        target_id=5,
        target_kind="channel",
    )


async def _suggest(slot: AsyncMock) -> list[str | None]:
    async def builder(_guild):
        return [
            _bind("logging", "mod_channel"),
            _bind("logging", "events_channel"),
            _bind("logging", "debug_channel"),
        ]

    with patch("core.runtime.bindings.get_binding", slot):
        ops = await call_recommended_ops_builder(builder, guild=SimpleNamespace(id=1))
    return [op.binding_name for op in ops]


@pytest.mark.asyncio
async def test_only_empty_slots_that_are_used_get_a_suggestion():
    async def slot(_guild_id, _subsystem, name):
        return SimpleNamespace(target_id=9 if name == "mod_channel" else None)

    assert await _suggest(AsyncMock(side_effect=slot)) == ["events_channel"]


@pytest.mark.asyncio
async def test_an_unreadable_slot_gets_no_suggestion():
    assert await _suggest(AsyncMock(side_effect=RuntimeError)) == []
