"""One choice for the server's AI: what it says is what the bot does."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import ai_natural_language_policy as nlp
from services.settings_mutation import SettingsMutationPipeline
from utils.db import ai as ai_db
from views.ai.policy.server import CHOSEN, EVERYWHERE, MENTIONED, OFF, ServerAI
from views.scope_panel import ScopeError, open_scope

# ruff: noqa: S101


@pytest.fixture
def switches(monkeypatch):
    """Both stored switches, read by the page and by the live resolver."""
    stored = {
        "ai_enabled": False,
        "ai_natural_language_enabled": False,
        "mention_only": False,
    }
    order: list[tuple[str, bool]] = []

    async def bundle(_guild_id):
        return {
            "policy": {
                "enabled": stored["ai_enabled"],
                "natural_language_enabled": stored["ai_natural_language_enabled"],
                "mention_only": stored["mention_only"],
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

    async def set_mention_only(_guild_id, *, mention_only, updated_by):
        assert updated_by == 5
        stored["mention_only"] = mention_only
        order.append(("mention_only", mention_only))
        return 1

    monkeypatch.setattr(ai_db, "set_guild_mention_only", set_mention_only)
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


async def _answers(channel_id=10, *, mentioned=False):
    decision = await nlp.resolve(
        nlp.MessageContext(1, channel_id, None, 9, 50, (), mentioned, False)
    )
    return decision.allowed


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("choice", "answers", "mentioned"),
    [
        (OFF, False, False),
        (CHOSEN, False, False),
        (MENTIONED, False, True),
        (EVERYWHERE, True, True),
    ],
)
@pytest.mark.parametrize("before", [OFF, CHOSEN, MENTIONED, EVERYWHERE])
async def test_the_page_and_the_bot_agree(switches, before, choice, answers, mentioned):
    page = ServerAI()
    await page.write(_press(), before)
    await page.write(_press(), choice)
    assert (await page.read(_press())).picked == choice
    assert await _answers() is answers
    assert await _answers(mentioned=True) is mentioned


@pytest.mark.asyncio
async def test_turning_on_never_answers_more_than_asked_in_between(switches):
    switches.stored["ai_natural_language_enabled"] = True
    await ServerAI().write(_press(), CHOSEN)
    assert switches.order == [
        ("ai_natural_language_enabled", False),
        ("ai_enabled", True),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("stale", [True, False])
async def test_only_when_mentioned_never_answers_everything_in_between(
    switches, monkeypatch, stale
):
    """Every step of the way, a message without a mention stays unanswered."""
    switches.stored["mention_only"] = stale
    inner, seen = SettingsMutationPipeline.set_value, []

    async def spy(*args):
        result = await inner(*args)
        seen.append(await _answers())
        return result

    monkeypatch.setattr(SettingsMutationPipeline, "set_value", spy)
    await ServerAI().write(_press(), MENTIONED)
    assert seen == [False, False]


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


@pytest.mark.asyncio
async def test_pictures_are_off_until_an_admin_turns_them_on(monkeypatch):
    from views.ai.policy.pictures import OFF as TEXT_ONLY
    from views.ai.policy.pictures import ON, SeesPictures

    row = {"enabled": True}

    async def save(_guild_id, *, see_images, updated_by):
        assert updated_by == 5
        row["see_images"] = see_images
        return 1

    async def bundle(_guild_id):
        return {"policy": row, "category": {}, "channel": {}, "role": {}}

    monkeypatch.setattr(ai_db, "set_guild_see_images", save)
    monkeypatch.setattr(nlp, "_load_bundle", bundle)
    page = SeesPictures()
    shown = await page.read(_press())
    assert shown.picked == TEXT_ONLY
    assert "sent to the AI company" in shown.notes[0]
    for choice, now in ((ON, True), (None, False)):
        await page.write(_press(), choice)
        assert (await page.read(_press())).picked == (ON if now else TEXT_ONLY)
    with pytest.raises(ScopeError):
        page.check(_press(admin=False))
    with pytest.raises(ScopeError):
        await page.write(_press(admin=False), ON)
