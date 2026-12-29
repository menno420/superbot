"""AI overview and server/place personality through the live view classes."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from services import ai_behavior_profile_service as behavior
from services import ai_config_projection_service as projection
from services import ai_instruction_mutation, ai_policy_mutation
from utils.db import ai as db
from views.ai import panel
from views.ai.behavior.style import ChatStyle
from views.scope_panel import ScopeError, open_scope


def interaction(admin=True):
    it = MagicMock()
    it.guild_id = it.guild.id = 1
    it.user.id = 9
    it.user.guild_permissions.administrator = admin
    it.response.is_done.return_value = False
    it.response.edit_message = AsyncMock()
    return it


@pytest.mark.parametrize("owner", [False, True])
async def test_home_and_advanced_preserve_access(monkeypatch, owner):
    it = interaction()
    monkeypatch.setattr(panel.config, "is_platform_owner", lambda uid: owner)
    snap = projection.AIHomeSnapshot(
        projection.PolicySnapshot(
            guild_id=1,
            enabled=True,
            natural_language_enabled=True,
            mention_only=True,
            minimum_level_default=3,
            cooldown_seconds=0,
            see_images=True,
        ),
        SimpleNamespace(enabled=True, degraded=False),
        projection.InstructionSnapshot(
            profile_id=3, profile_name="chat-style-v1-Playful"
        ),
    )
    monkeypatch.setattr(projection, "build_home_snapshot", AsyncMock(return_value=snap))
    embed, view = await panel.ai_home(it)
    text = " ".join(field.value for field in embed.fields)
    assert all(
        term in text
        for term in ("When mentioned", "Level 3", "No chat wait", "Playful", "Allowed")
    )
    ids = {c.custom_id for c in view.children}
    assert {"ai:server", "ai:policy", "ai:behavior", "ai:wait", "ai:advanced"} <= ids
    assert not ids.intersection({"ai:providers", "ai:tools", "ai:diagnostics"})
    assert ("ai:usage" in ids) == ("ai:image_budget" in ids) == owner
    await view.advanced_btn.callback(it)
    advanced = it.response.edit_message.await_args.kwargs["view"]
    assert {"ai:tools", "ai:providers", "ai:settings"} <= {
        c.custom_id for c in advanced.children
    }


async def test_failed_read_is_not_reported_as_off(monkeypatch):
    monkeypatch.setattr(db, "get_guild_policy", AsyncMock(side_effect=RuntimeError()))
    embed, _ = await panel.ai_home(interaction())
    assert "unavailable" in embed.fields[0].name


async def test_channel_style_composes_and_rechecks_access(monkeypatch):
    it = interaction()
    it.guild.get_channel.return_value = SimpleNamespace(name="general", category_id=5)
    read = AsyncMock(side_effect=[(1, "Brief"), (None, None), (4, "Playful")])
    monkeypatch.setattr(behavior, "style_at", read)
    setting = ChatStyle(1, "channel", 20)
    _, view = await open_scope(it, setting)
    assert view.state.value == "Brief + Playful"
    assert view.state.without == "Brief"
    assert view.state.own == 4
    it.user.guild_permissions.administrator = False
    with pytest.raises(ScopeError):
        await setting.write(it, None)


async def test_style_profile_and_reset(monkeypatch):
    it = interaction()
    monkeypatch.setattr(db, "list_instruction_profiles", AsyncMock(return_value=[]))
    create = AsyncMock(return_value=SimpleNamespace(profile_id=8))
    bind = AsyncMock()
    monkeypatch.setattr(ai_instruction_mutation, "upsert_profile", create)
    monkeypatch.setattr(ai_policy_mutation, "bind_guild_profile", bind)
    await behavior.save_style(1, "guild", 1, "Professional", it.user)
    assert create.await_args.kwargs["guild_id"] == 1
    bind.assert_awaited_once_with(1, 8, actor=it.user)
    await behavior.save_style(1, "guild", 1, None, it.user)
    bind.assert_awaited_with(1, None, actor=it.user)
    monkeypatch.setattr(
        db, "get_instruction_profile", AsyncMock(return_value={"guild_id": 2})
    )
    with pytest.raises(behavior.UnknownBehaviorPresetError):
        await behavior.save_style(1, "guild", 1, 19, it.user)
    assert bind.await_count == 2


async def test_chat_wait_shortcut_shows_typed_wait_and_uses_schema(monkeypatch):
    from cogs.ai.schemas import AI_CONFIG_SCHEMA
    from core.runtime import subsystem_schema
    from views.ai.policy import where
    from views.settings.edit_number_presets import NumericPresetsView

    it = interaction()
    it.response.send_message = AsyncMock()
    monkeypatch.setattr(subsystem_schema, "get_schema", lambda key: AI_CONFIG_SCHEMA)
    monkeypatch.setattr(
        where,
        "server_decision",
        AsyncMock(return_value=SimpleNamespace(effective_cooldown=43)),
    )
    await panel._panel_view().wait_btn.callback(it)
    call = it.response.send_message.await_args
    assert "43s" in call.args[0]
    assert isinstance(call.kwargs["view"], NumericPresetsView)
    assert call.kwargs["ephemeral"]


def test_empty_place_is_not_an_override_but_explicit_zero_is():
    assert not projection.has_place_rule({"mode": "inherit", "cooldown_seconds": None})
    assert projection.has_place_rule({"mode": "inherit", "cooldown_seconds": 0})
    assert projection.has_place_rule({"mode": "inherit", "instruction_profile_id": 1})


def test_member_can_ask_again_at_the_exact_chat_boundary(monkeypatch):
    from cogs.ai.schemas import AI_CONFIG_SCHEMA
    from services import ai_permission_service as permissions

    wait = next(
        spec.default
        for spec in AI_CONFIG_SCHEMA.settings
        if spec.name == "ai_cooldown_seconds"
    )
    now = SimpleNamespace(time=lambda: 100.0)
    monkeypatch.setattr(permissions, "time", now)
    guild = 920_000_000_000_000_302
    try:
        permissions.mark_reply_sent(guild, 33)
        now.time = lambda: 114.99
        assert permissions.is_on_cooldown(guild, 33, wait)
        assert not permissions.is_on_cooldown(guild, 34, wait)
        assert not permissions.is_on_cooldown(guild, 33, 0)
        now.time = lambda: 115.0
        assert not permissions.is_on_cooldown(guild, 33, wait)
        assert permissions.is_on_cooldown(guild, 33, 30)
    finally:
        permissions.forget_guild(guild)
