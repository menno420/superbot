"""Discord pagination, generation checks and menu overlap without any network."""

from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import discord
import pytest

from services.role_grant_events import GrantEvent, submit_event
from services.role_grant_policy import (
    Action,
    Delta,
    Kind,
    Snapshot,
    Source,
    Target,
    plan,
)
from services.role_grants_service import Reservation
from services.role_reaction_intake import ReactionBinding, ReactionPort

TARGET = Target(10, 20, datetime(2026, 12, 31, tzinfo=timezone.utc), 30)
GRANT = GrantEvent(
    UUID(int=1),
    TARGET,
    UUID(int=2),
    3,
    Kind.REACTION,
    Action.GRANT,
    4,
    5,
    20,
    message_id=42,
    emoji="\U0001f600",
)
RELEASE = replace(GRANT, action=Action.RELEASE)
MENU = Source(Kind.MENU, "17")


def fixture(event=GRANT, normal=(), burst=(), *, emoji="\U0001f600"):
    async def users(channel, message, token, limit, *, after, type):
        assert (channel, message, after, limit) == (41, 42, 19, 1)
        assert token in ("\U0001f600", "renamed:77")
        assert type in (0, 1)
        return [{"id": str(i)} for i in (normal, burst)[type]]

    http = SimpleNamespace(get_reaction_users=AsyncMock(side_effect=users))
    message = SimpleNamespace(
        id=42,
        channel=SimpleNamespace(id=41),
        guild=SimpleNamespace(id=10, get_member=lambda i: SimpleNamespace(id=i)),
        _state=SimpleNamespace(http=http),
    )
    message.reactions = [
        discord.Reaction(message=message, data={"me": True}, emoji=emoji)
    ]
    reading = ReactionBinding(event, 41, "normal", True, True)
    port = ReactionPort(
        event,
        41,
        AsyncMock(return_value=reading),
        AsyncMock(return_value=message),
        AsyncMock(return_value=True),
    )
    return port, message, http.get_reaction_users


@pytest.mark.parametrize("event", [GRANT, RELEASE])
@pytest.mark.parametrize(
    "normal,burst,present",
    [
        ((20,), (), True),
        ((21,), (20,), True),
        ((), (20,), True),
        ((21,), (22,), False),
        ((), (), False),
        ((20,), (20,), True),
    ],
)
async def test_member_cursor_and_reordered_callbacks(event, normal, burst, present):
    port, _, _ = fixture(event, normal, burst)
    result = await port.read(event.event)
    if present is (event.action is Action.GRANT):
        assert result.reaction_present is present
    else:
        assert result is None
    port.send.assert_not_awaited()


async def test_custom_emoji_rename_uses_id():
    event = replace(GRANT, emoji="custom/77")
    port, _, _ = fixture(
        event, (20,), emoji=discord.PartialEmoji(name="renamed", id=77)
    )
    assert (await port.read(event.event)).reaction_present is True


@pytest.mark.parametrize(
    "change",
    [
        {"authorized": 1},
        {"authorized": False},
        {"mode": "verify"},
        {"mode": "unique"},
        {"held": False},
        {"channel_id": 45},
        {"original": replace(RELEASE, source_id=5)},
        {"original": replace(RELEASE, config_revision=6)},
        {"original": replace(RELEASE, enrollment=UUID(int=7))},
        {"original": replace(RELEASE, target=replace(TARGET, role_id=31))},
        {
            "original": replace(
                RELEASE,
                target=replace(TARGET, joined_at=TARGET.joined_at.replace(year=2025)),
            )
        },
    ],
)
async def test_changed_during_lookup(change):
    port, _, _ = fixture(RELEASE)
    first = port.load.return_value
    port.load.side_effect = [first, replace(first, **change)]
    assert await port.read(RELEASE.event) is None


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "duplicate",
        "guild",
        "channel",
        "message",
        "fetch",
        "normal",
        "burst",
        "bad_cursor",
        "wrong_custom",
        "other_post",
    ],
)
async def test_ambiguity_is_never_an_unreact(fault):
    port, message, users = fixture(RELEASE)
    if fault == "missing":
        message.reactions.clear()
    elif fault == "duplicate":
        message.reactions *= 2
    elif fault == "guild":
        message.guild.id += 1
    elif fault == "channel":
        message.channel.id += 1
    elif fault == "message":
        message.id += 1
    elif fault == "fetch":
        port.fetch.side_effect = OSError()
    elif fault == "normal":
        users.side_effect = OSError()
    elif fault == "burst":
        users.side_effect = [[], OSError()]
    elif fault == "bad_cursor":
        users.side_effect = [[{"id": "19"}]]
    elif fault == "wrong_custom":
        message.reactions[0].emoji = discord.PartialEmoji(name="anchor", id=77)
    else:
        message.reactions[0].message = None
    assert await port.read(RELEASE.event) is None
    port.send.assert_not_awaited()


@pytest.mark.parametrize("event", [GRANT, RELEASE])
async def test_menu_survives_reaction_acquisition_and_release(event):
    source = event.evidence().intent.source
    acquiring = event.action is Action.GRANT
    port, _, _ = fixture(event, (20,) if acquiring else ())
    before = frozenset({MENU} if acquiring else {MENU, source})
    after = frozenset({MENU, source} if acquiring else {MENU})

    async def reserve(batch, held, now):
        assert batch == (event.evidence(),)
        assert held == (True,)
        result = plan(
            Snapshot(TARGET, 3, before),
            target=TARGET,
            expected_revision=3,
            held=held[0],
            action=event.action,
            source=source,
        )
        assert result.sources == after
        assert result.discord is Delta.KEEP
        return Reservation(batch, (result.discord,))

    ledger = SimpleNamespace(reserve=reserve, confirm=AsyncMock(return_value=True))
    assert await submit_event(event, ledger, port) == "confirmed"
    ledger.confirm.assert_awaited_once()
    port.send.assert_not_awaited()


@pytest.mark.parametrize("drift", [False, True])
async def test_last_source_final_read_and_confirmation(drift):
    port, _, users = fixture(RELEASE)
    first = port.load.return_value

    async def load(event):
        return replace(first, held=not port.send.await_count)

    port.load.side_effect = load
    if drift:
        users.side_effect = [[], [], [], [], [{"id": "20"}]]
    ticket = Reservation((RELEASE.evidence(),), (Delta.REMOVE,))
    ledger = SimpleNamespace(
        reserve=AsyncMock(return_value=ticket),
        pending=AsyncMock(return_value=True),
        confirm=AsyncMock(return_value=True),
    )
    result = await submit_event(RELEASE, ledger, port)
    if drift:
        assert result == "review"
        port.send.assert_not_awaited()
        ledger.confirm.assert_not_awaited()
    else:
        assert result == "confirmed"
        port.send.assert_awaited_once_with(RELEASE.evidence(), Delta.REMOVE)
