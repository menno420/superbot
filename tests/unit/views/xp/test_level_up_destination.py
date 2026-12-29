"""XP settings should explain the route covered by test_xp_levelup_once."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from views.xp import config_panel
from views.xp.modals import _XpChannelModal


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("value", "source", "status", "expected"),
    [
        (None, "missing", "unresolved", "No level-up channel found"),
        (None, "missing", "missing", "can’t find the saved channel"),
        (None, "missing", "invalid", "can’t find the saved channel"),
        ("77", "binding", "bound", "<#77>"),
        ("77", "fallback", "unresolved", "<#77> (from an earlier setting)"),
        ("88", "binding", "bound", "can’t find the saved channel"),
        ("bad", "fallback", "unresolved", "can’t find the saved channel"),
    ],
)
async def test_level_up_destination(monkeypatch, value, source, status, expected):
    guild = SimpleNamespace(id=1, get_channel={77: SimpleNamespace(id=77)}.get)
    ctx = SimpleNamespace(author=SimpleNamespace(id=2), guild=guild)
    monkeypatch.setattr(
        config_panel, "_guild_xp_settings", AsyncMock(return_value=(15, 25, 60))
    )
    monkeypatch.setattr(
        config_panel,
        "get_xp_announce_channel",
        AsyncMock(
            return_value=SimpleNamespace(
                value=value, source=source, binding_status=status
            )
        ),
    )
    view = config_panel.XpConfigView(ctx)
    embed = await view.build_embed()
    field = next(f for f in embed.fields if f.name == "Level-up channel")
    assert expected in field.value
    assert "economy log, then the original chat" in field.value
    assert "doesn’t turn off" in field.value
    assert "<#88>" not in field.value


@pytest.mark.asyncio
async def test_clear_explains_fallback():
    modal = _XpChannelModal(None)
    assert "blank clears" in modal.channel_id.to_component_dict()["label"]
    assert "economy log" in modal.channel_id.placeholder
