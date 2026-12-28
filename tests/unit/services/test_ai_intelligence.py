"""Exercise intelligence controls without invoking a provider."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cogs.ai import schemas
from services import ai_intelligence as levels
from views.profile import preference_scope
from views.profile.answer_level import AnswerLevel
from views.scope_panel import ScopeError


@pytest.fixture
def store(monkeypatch):
    state = {}
    policy = {"enabled": True}
    cap = AsyncMock(return_value="high")

    async def read(user_id, guild_id, key):
        value = state.get((user_id, guild_id, key))
        return SimpleNamespace(found=value is not None, value=value)

    async def write(*, actor_id, user_id, guild_id, key, value=None):
        assert actor_id == user_id
        assert key == "ai.intelligence"
        if value is None:
            state.pop((user_id, guild_id, key), None)
        else:
            state[user_id, guild_id, key] = value

    monkeypatch.setenv("AI_INTELLIGENCE_ACTIVE_GUILDS", "42")
    monkeypatch.setenv("AI_INTELLIGENCE_CROSS_PROVIDER_GUILDS", "42")
    monkeypatch.setenv("AI_DEFAULT_PROVIDER", "anthropic")
    monkeypatch.setenv("AI_ENABLED", "true")
    monkeypatch.setenv("AI_OPENAI_FUNDING_PERIOD", "offline")
    monkeypatch.delenv("AI_INTELLIGENCE_SHADOW_GUILDS", raising=False)
    monkeypatch.setattr(levels, "get_setting", cap)
    monkeypatch.setattr(levels, "get_preference", read)
    monkeypatch.setattr(
        levels.ai_db, "get_guild_policy", AsyncMock(return_value=policy)
    )
    monkeypatch.setattr(
        preference_scope,
        "ParticipationMutationPipeline",
        lambda: SimpleNamespace(set_preference=write, clear_preference=write),
    )
    return SimpleNamespace(
        interaction=SimpleNamespace(guild_id=42, user=SimpleNamespace(id=11)),
        policy=policy,
        cap=cap,
        state=state,
    )


def test_registered_ceiling():
    setting = next(
        s for s in schemas.AI_SETTINGS if s.name == "ai_intelligence_ceiling"
    )
    assert setting.default == "auto"
    assert setting.capability_required == "ai.settings.configure"
    assert setting.allowed_values == levels.LEVELS
    for level in setting.allowed_values:
        setting.validator(level)
    with pytest.raises(ValueError, match="Choose"):
        setting.validator("unlimited")


async def test_member_guild_isolation_override_and_reset(store):
    panel = AnswerLevel()
    await panel.write(store.interaction, "medium")
    assert (await panel.read(store.interaction)).picked == "medium"
    assert (await levels.resolve_mode(43, 11)).level == "auto"
    assert (await levels.resolve_mode(42, 12)).level == "auto"
    assert (await levels.resolve_mode(42, 11, "low")).level == "low"
    assert (await levels.resolve_mode(42, 11)).level == "medium"
    await panel.write(store.interaction, "auto")
    assert not store.state


async def test_recheck_server_cap_on_stale_panel_and_override(store):
    panel = AnswerLevel()
    await panel.write(store.interaction, "medium")
    store.cap.return_value = "low"
    with pytest.raises(ScopeError):
        await panel.write(store.interaction, "medium")
    state = await panel.read(store.interaction)
    assert state.own == "medium"
    assert state.picked == "auto"
    assert [c.value for c in panel.choices] == ["auto", "low"]
    assert (await levels.resolve_mode(42, 11, "high")).reason == "restricted"
    store.cap.return_value = "high"
    assert (await panel.read(store.interaction)).picked == "medium"


@pytest.mark.parametrize(
    "block",
    [
        "default_model",
        "default_provider",
        "disabled",
        "shadow",
        "legacy",
        "global",
        "task",
        "pinned",
        "unfunded",
    ],
)
async def test_blocked_manual_but_reset_available(store, monkeypatch, block):
    panel = AnswerLevel()
    await panel.write(store.interaction, "low")
    if block == "shadow":
        monkeypatch.setenv("AI_INTELLIGENCE_SHADOW_GUILDS", "42")
    elif block == "global":
        monkeypatch.setenv("AI_ENABLED", "false")
    elif block == "task":
        monkeypatch.setenv("AI_TASK_GENERAL_NL_ANSWER_ENABLED", "false")
    elif block == "pinned":
        monkeypatch.setenv("AI_ROUTING_GENERAL_NL_ANSWER", "openai:private-pin")
    elif block == "unfunded":
        monkeypatch.delenv("AI_OPENAI_FUNDING_PERIOD")
        monkeypatch.delenv("AI_ANTHROPIC_FUNDING_PERIOD", raising=False)
    elif block == "legacy":
        store.cap.return_value = "auto"
    elif block == "disabled":
        store.policy["enabled"] = False
    else:
        store.policy[block] = "private-pin"
    state = await panel.read(store.interaction)
    assert state.notes
    assert "private-pin" not in repr(state)
    assert [c.value for c in panel.choices] == ["auto"]
    with pytest.raises(ScopeError):
        await panel.write(store.interaction, "high")
    await panel.write(store.interaction, None)
    assert not store.state


async def test_unknown_cap_and_failure_never_raise_level(store):
    store.cap.return_value = "unexpected"
    assert (await levels.resolve_mode(42, 11, "high")).ceiling == "auto"
    store.cap.side_effect = RuntimeError()
    assert (await levels.resolve_mode(42, 11, "high")).reason == "unavailable"
    with pytest.raises(ScopeError):
        await AnswerLevel().write(store.interaction, "high")
    assert not store.state


async def test_partial_provider_approval_and_staff_revocation(store, monkeypatch):
    panel = AnswerLevel()
    # Preserve a previous High selection, but do not expose an unavailable
    # option even when both the ceiling and cross-provider switch permit it.
    store.state[(11, 42, "ai.intelligence")] = "high"
    state = await panel.read(store.interaction)
    assert state.picked == "auto" and "paused" in str(state.notes)
    assert [c.value for c in panel.choices] == ["auto", "low", "medium"]
    monkeypatch.delenv("AI_INTELLIGENCE_CROSS_PROVIDER_GUILDS")
    state = await panel.read(store.interaction)
    assert state.picked == "auto" and "paused" in str(state.notes)
    assert [c.value for c in panel.choices] == ["auto", "low", "medium"]
    with pytest.raises(ScopeError):
        await panel.write(store.interaction, "high")
    await panel.write(store.interaction, "medium")
    store.interaction.user.guild_permissions = SimpleNamespace(manage_messages=True)
    with pytest.raises(ScopeError):
        await panel.write(store.interaction, "medium")
    assert "Staff" in str((await panel.read(store.interaction)).notes)
    await panel.write(store.interaction, None)
    assert not store.state
