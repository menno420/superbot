"""One choice for the server's AI: what it says is what the bot does."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import ai_natural_language_policy as nlp
from services.settings_mutation import SettingsMutationPipeline
from views.ai.policy.server import CHOSEN, EVERYWHERE, OFF, ServerAI
from views.scope_panel import ScopeError, open_scope

# ruff: noqa: S101


@pytest.fixture
def switches(monkeypatch):
    """Both stored switches, read by the page and by the live resolver."""
    stored = {"ai_enabled": False, "ai_natural_language_enabled": False}
    order: list[tuple[str, bool]] = []

    async def bundle(_guild_id):
        return {
            "policy": {
                "enabled": stored["ai_enabled"],
                "natural_language_enabled": stored["ai_natural_language_enabled"],
                "minimum_level_default": 2,
                "cooldown_seconds": 30,
            },
            "category": {},
            "channel": {},
            "role": {},
        }

    async def set_value(_self, _guild, subsystem, name, value, _actor):
        assert subsystem == "ai"
        stored[name] = value
        order.append((name, value))
        return SimpleNamespace(projection_committed=True)

    monkeypatch.setattr(nlp, "_load_bundle", bundle)
    monkeypatch.setattr(SettingsMutationPipeline, "set_value", set_value)
    return SimpleNamespace(stored=stored, order=order)


def _press(*, admin=True):
    i = MagicMock(spec=discord.Interaction)
    i.guild, i.guild_id = SimpleNamespace(id=1), 1
    i.user = SimpleNamespace(
        id=5, guild_permissions=discord.Permissions(administrator=admin)
    )
    i.response = MagicMock(send_message=AsyncMock())
    return i


async def _answers(channel_id=10):
    decision = await nlp.resolve(
        nlp.MessageContext(1, channel_id, None, 9, 50, (), False, False)
    )
    return decision.allowed


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("choice", "answers"), [(OFF, False), (CHOSEN, False), (EVERYWHERE, True)]
)
async def test_the_page_and_the_bot_agree(switches, choice, answers):
    page = ServerAI()
    await page.write(_press(), choice)
    assert (await page.read(_press())).picked == choice
    assert await _answers() is answers


@pytest.mark.asyncio
async def test_turning_on_never_answers_more_than_asked_in_between(switches):
    switches.stored["ai_natural_language_enabled"] = True
    await ServerAI().write(_press(), CHOSEN)
    assert switches.order == [
        ("ai_natural_language_enabled", False),
        ("ai_enabled", True),
    ]


@pytest.mark.asyncio
async def test_off_is_the_way_back_and_only_admins_get_in(switches):
    await ServerAI().write(_press(), EVERYWHERE)
    await ServerAI().write(_press(), None)
    embed, _view = await open_scope(_press(), ServerAI())
    assert "Now: **Off**" in embed.description
    with pytest.raises(ScopeError):
        await open_scope(_press(admin=False), ServerAI())


@pytest.mark.asyncio
async def test_a_half_finished_save_never_claims_to_be_off(switches, monkeypatch):
    """The setting was stored, but the rules the bot answers by were not updated."""
    await ServerAI().write(_press(), EVERYWHERE)
    monkeypatch.setattr(
        SettingsMutationPipeline,
        "set_value",
        AsyncMock(return_value=SimpleNamespace(projection_committed=False)),
    )
    with pytest.raises(ScopeError, match="not taken this over"):
        await ServerAI().write(_press(), OFF)
    assert (await ServerAI().read(_press())).picked == EVERYWHERE
    assert await _answers()
