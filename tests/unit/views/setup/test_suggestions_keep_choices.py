"""A suggestion fills empty slots; it never moves a channel already chosen."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from services.setup_operations import SetupOperation
from views.setup.section_card import call_recommended_ops_builder


def found_slot(op: SetupOperation) -> tuple[str, str | None]:
    return (op.subsystem, op.binding_name)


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


@pytest.mark.asyncio
async def test_a_log_gets_one_offer_and_an_existing_channel_wins():
    from views.setup.sections import channels, logging_presets

    found = _bind("moderation", "mod_channel")
    with (
        patch.object(
            channels, "_recommended_channel_ops", AsyncMock(return_value=[found])
        ),
        patch.object(
            logging_presets,
            "_supported_bindings",
            return_value=logging_presets._LOGGING_BINDINGS,
        ),
    ):
        ops = await logging_presets._recommended_logging_ops(SimpleNamespace(id=1))
    mod = [op for op in ops if (op.subsystem, op.binding_name) == found_slot(found)]
    assert mod == [found]


def test_a_coins_channel_is_only_offered_for_coins():
    from views.setup.sections.channels import _pick

    def channel(ident: int, name: str):
        return SimpleNamespace(
            id=ident,
            name=name,
            type="text",
            bot_can_view=True,
            bot_can_send=True,
            bot_can_embed=True,
        )

    server = SimpleNamespace(
        channels=[channel(1, "economy-log"), channel(2, "mod-log")]
    )
    assert _pick("logging", "logs", server).channel_name == "mod-log"
    assert _pick("economy", "logs", server).channel_name == "economy-log"
    only_coins = SimpleNamespace(channels=[channel(1, "economy-log")])
    assert _pick("logging", "logs", only_coins) is None
