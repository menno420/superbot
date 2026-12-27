"""What the owner of the bot changes in somebody else's server is told there (Q-0227)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import server_logging


@pytest.fixture
def log(monkeypatch):
    channel = SimpleNamespace(send=AsyncMock())
    state = SimpleNamespace(on=True, channel=channel, private=True)
    monkeypatch.setattr(
        server_logging, "is_enabled", AsyncMock(side_effect=lambda _g: state.on)
    )
    monkeypatch.setattr(
        server_logging,
        "resolve_log_channel",
        AsyncMock(side_effect=lambda *_a: state.channel),
    )
    monkeypatch.setattr(
        server_logging, "_can_deliver", AsyncMock(side_effect=lambda *_a: state.private)
    )
    return state


async def _tell(**kwargs):
    member = SimpleNamespace(mention="<@5>")
    return await server_logging.tell_staff_of_bot_owner(
        SimpleNamespace(id=1), member, "Swear jar, now on", **kwargs
    )


async def test_staff_read_who_changed_what(log):
    assert await _tell()
    sent = log.channel.send.await_args.kwargs
    assert sent["embed"].description == "<@5> changed Swear jar, now on."
    assert sent["allowed_mentions"].users is False


async def test_switching_the_log_off_is_told_too(log):
    log.on = False
    assert not await _tell()
    assert await _tell(even_if_off=True)


async def test_it_is_never_said_where_members_can_read_it(log):
    log.private = False
    assert not await _tell()
    log.private, log.channel = True, None
    assert not await _tell()
