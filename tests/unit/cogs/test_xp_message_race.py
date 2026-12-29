"""Two concurrent messages by one member share the same cooldown."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cogs.xp import listener
from utils.guild_config_accessors import XpConfig


@pytest.mark.parametrize(("cooldown", "expected"), [(60, 1), (0, 2)])
async def test_overlapping_messages(monkeypatch, cooldown, expected):
    cfg = XpConfig(xp_min=1, xp_max=1, cooldown=cooldown, announce_channel="")
    monkeypatch.setattr(listener, "get_xp_config", AsyncMock(return_value=cfg))
    monkeypatch.setattr(
        listener, "_xp_participation_allowed", AsyncMock(return_value=True)
    )
    monkeypatch.setattr(listener, "time", SimpleNamespace(time=lambda: 500))
    last = 0

    async def read(user_id, guild_id):
        return {"last_xp": last}

    async def grant(**kwargs):
        nonlocal last
        # The second message is already runnable before the first write.
        await asyncio.sleep(0)
        last = kwargs["now"]
        return SimpleNamespace(leveled_up=False)

    award = AsyncMock(side_effect=grant)
    monkeypatch.setattr(listener.db, "get_xp", read)
    monkeypatch.setattr(listener.xp_service, "award", award)
    member = SimpleNamespace(id=718, bot=False)
    guild = SimpleNamespace(id=9122)
    bot = object()
    await asyncio.gather(
        *(
            listener.handle_message(
                bot, SimpleNamespace(author=member, guild=guild, content=text)
            )
            for text in ("hi", "there")
        )
    )
    assert award.await_count == expected
