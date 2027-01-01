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
    monkeypatch.setattr(listener.xp_service, "award_message", award)
    emit = AsyncMock()
    monkeypatch.setattr(listener.xp_service, "emit_award_events", emit)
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
    assert award.await_count == emit.await_count == expected


@pytest.mark.parametrize("won", [True, False])
async def test_only_committed_chat_xp_reaches_subscribers_after_member_turn(monkeypatch, won):
    from core import events
    from utils.member_turns import one_at_a_time

    service = listener.xp_service
    cfg = XpConfig(xp_min=1, xp_max=1, cooldown=60, announce_channel="")
    monkeypatch.setattr(listener, "get_xp_config", AsyncMock(return_value=cfg))
    monkeypatch.setattr(listener, "_xp_participation_allowed", AsyncMock(return_value=True))
    monkeypatch.setattr(listener, "time", SimpleNamespace(time=lambda: 500))
    monkeypatch.setattr(listener.db, "get_xp", AsyncMock(return_value={"last_xp": 0}))
    # The local read passed. A competing writer can still win the locked check.
    result = service.XpAward(100, 1, True, 1, "chat") if won else None
    commit = AsyncMock(return_value=result)
    monkeypatch.setattr(service, "award_message", commit)
    bus = events.EventBus()
    monkeypatch.setattr(service, "bus", bus)
    monkeypatch.setattr(events, "_HANDLER_TIMEOUT", 1.0)
    observed = []

    @one_at_a_time
    async def refresh(guild_id, user_id, event):
        observed.append((guild_id, user_id, event))

    async def subscriber(**payload):
        event = "award" if "delta" in payload else "level"
        await asyncio.gather(refresh(payload["guild_id"], payload["user_id"], event))

    bus.on(service.EVT_XP_AWARDED, subscriber)
    bus.on(service.EVT_LEVEL_UP, subscriber)
    announce = AsyncMock()
    monkeypatch.setattr(listener, "announce_level_up", announce)
    msg = SimpleNamespace(
        author=SimpleNamespace(id=718, bot=False), guild=SimpleNamespace(id=9122), content="hi"
    )
    await listener.handle_message(object(), msg)
    commit.assert_awaited_once_with(
        guild_id=9122, user_id=718, amount=1, source="chat", now=500, cooldown=60
    )
    if won:
        assert observed == [(9122, 718, "award"), (9122, 718, "level")]
        announce.assert_awaited_once()
    else:
        assert not bus.delivery_stats()
        announce.assert_not_awaited()


@pytest.mark.parametrize("damage", ["stale_join", "wrong_source", "amount", "valid"])
async def test_coordinated_chat_binds_ingress_before_config_wait(monkeypatch, damage):
    from datetime import datetime, timedelta, timezone
    from uuid import NAMESPACE_URL, uuid4, uuid5
    from services import role_cutover

    joined = datetime(2026, 12, 31, tzinfo=timezone.utc)
    author = SimpleNamespace(id=718, bot=False, joined_at=joined)
    message = SimpleNamespace(id=501, author=author, guild=SimpleNamespace(id=9122), content="hi")
    item = listener.xp_service.XpIntake(
        uuid5(NAMESPACE_URL, "discord:xp:501"), 9122, 718, joined, uuid4(),
        "command" if damage == "wrong_source" else "chat", AsyncMock(),
        20 if damage == "amount" else 7, 501,
    )

    async def config(guild_id):
        if damage == "stale_join":
            author.joined_at += timedelta(seconds=1)
        return XpConfig(xp_min=1, xp_max=8, cooldown=60, announce_channel="")

    monkeypatch.setattr(role_cutover, "_ROUTES", {9122: {501: item}.get})
    monkeypatch.setattr(listener, "get_xp_config", config)
    monkeypatch.setattr(listener, "_xp_participation_allowed", AsyncMock(return_value=True))
    monkeypatch.setattr(listener, "time", SimpleNamespace(time=lambda: 500))
    monkeypatch.setattr(listener.db, "get_xp", AsyncMock(return_value={"last_xp": 0}))
    monkeypatch.setattr(listener, "random", SimpleNamespace(randint=lambda *_: pytest.fail("redraw")))
    commit = AsyncMock(return_value=None)
    monkeypatch.setattr(listener.xp_service, "award_message", commit)
    await listener.handle_message(object(), message)
    if damage == "valid":
        commit.assert_awaited_once_with(
            guild_id=9122, user_id=718, amount=7, source="chat", now=500, cooldown=60, intake=item
        )
    else:
        commit.assert_not_awaited()
