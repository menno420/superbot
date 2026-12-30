"""Opening and closing twice at once, and a transcript that could not be saved."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import ticket_mutation as tm
from services import ticket_service as ts
from services.lifecycle import contracts as lc
from tests.unit.services._ticket_fakes import private_text, ticket_guild
from views.tickets import control


def _cfg(**over):
    base = dict(
        guild_id=1, enabled=True, staff_role_id=99, category_id=None,
        log_channel_id=None, panel_channel_id=None, panel_message_id=None,
        max_open_per_user=1, ping_staff_on_open=True,
    )
    return ts.TicketConfig(**{**base, **over})


@asynccontextmanager
async def _transaction():
    yield MagicMock()


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(tm.db, "transaction", _transaction)
    monkeypatch.setattr(tm, "_emit_audit", AsyncMock())
    monkeypatch.setattr(tm, "_emit_bus", AsyncMock())


async def test_two_opens_at_once_make_one_ticket(monkeypatch, quiet):
    guild = ticket_guild()
    guild.get_channel.return_value = private_text(guild, 555, 99, opener_id=2)
    rows: list[int] = []

    async def create_channels(*_a, **_k):
        await asyncio.sleep(0)
        return SimpleNamespace(
            outcome=lc.SUCCESS, applied=[SimpleNamespace(target_id=555)], first_error=None
        )

    async def create_row(*_a, **_k):
        rows.append(1)
        return len(rows)

    monkeypatch.setattr(ts, "get_config", AsyncMock(return_value=_cfg()))
    monkeypatch.setattr(ts.db, "ticket_is_blacklisted", AsyncMock(return_value=False))
    monkeypatch.setattr(
        ts.db, "ticket_count_open_for_user", AsyncMock(side_effect=lambda *_: len(rows))
    )
    monkeypatch.setattr(tm.db, "ticket_create", create_row)
    monkeypatch.setattr(
        tm, "ChannelLifecycleService", lambda: SimpleNamespace(create_channels=create_channels)
    )
    member = MagicMock(id=2, display_name="bob")
    member.guild.id = 1

    first, second = await asyncio.gather(
        tm.open_ticket(guild, member, "a"), tm.open_ticket(guild, member, "b")
    )

    assert first.success and not second.success
    assert second.message.startswith("You already have an open ticket")
    assert rows == [1]


def _channel(guild, texts=("hello",), *, fails=False):
    channel = MagicMock(spec=discord.TextChannel, id=555, guild=guild)
    channel.name = "ticket-bob"
    channel.delete = AsyncMock()

    def history(*, limit, oldest_first):
        async def read():
            if fails:
                raise discord.Forbidden(MagicMock(status=403), "no")
            for text in list(texts if oldest_first else reversed(texts))[:limit]:
                yield SimpleNamespace(
                    created_at=datetime(2026, 1, 1), content=text, attachments=[],
                    embeds=[], author=SimpleNamespace(display_name="bob"),
                )

        return read()

    channel.history = history
    return channel


def _closing(monkeypatch, *, cfg, dm_open, log_ok=True):
    guild = ticket_guild()
    log = private_text(guild, 12, 99, public=not log_ok)
    guild.get_channel.return_value = log
    opener = MagicMock(send=AsyncMock())
    if not dm_open:
        opener.send.side_effect = discord.Forbidden(MagicMock(status=403), "closed")
    guild.get_member.return_value = opener
    still_open = [True]

    async def close(*_a, **_k):
        return still_open.pop() if still_open else False

    monkeypatch.setattr(tm.db, "ticket_close", close)
    monkeypatch.setattr(ts, "get_config", AsyncMock(return_value=cfg))
    return guild, opener


TICKET = {"id": 8, "opener_id": 2, "subject": "x", "status": "open"}


async def test_two_closes_at_once_close_once(monkeypatch, quiet):
    guild, opener = _closing(monkeypatch, cfg=_cfg(log_channel_id=12), dm_open=True)
    channel = _channel(guild)
    results = await asyncio.gather(
        *(tm.close_ticket(channel, TICKET, MagicMock(id=i)) for i in (3, 4))
    )
    assert [r.success for r in results] == [True, False]
    assert results[1].message == "This ticket is already closed."
    opener.send.assert_awaited_once()
    channel.delete.assert_awaited_once()


@pytest.mark.parametrize(
    ("log", "log_ok", "dm_open", "readable", "kept"),
    [
        (12, False, False, True, True),  # saved nowhere
        (12, True, True, False, True),  # nothing could be read
        (12, False, True, True, False),  # the member has it
        (12, True, False, True, False),  # the log has it
        (None, True, False, True, False),  # this server keeps no transcripts
        (None, True, False, False, False),
    ],
)
async def test_the_channel_stays_when_the_conversation_is_not_saved(
    monkeypatch, quiet, log, log_ok, dm_open, readable, kept
):
    guild, _ = _closing(
        monkeypatch, cfg=_cfg(log_channel_id=log), dm_open=dm_open, log_ok=log_ok
    )
    channel = _channel(guild, fails=not readable)
    result = await tm.close_ticket(channel, TICKET, MagicMock(id=3))
    assert result.success and result.channel_kept is kept
    assert channel.delete.await_count == (0 if kept else 1)
    if kept:
        assert "could not save the conversation" in result.message


async def test_the_closer_is_told_the_channel_stays(monkeypatch):
    kept = tm.TicketActionResult(True, "it stays", channel_kept=True)
    monkeypatch.setattr(control.ticket_mutation, "close_ticket", AsyncMock(return_value=kept))
    told = AsyncMock()
    monkeypatch.setattr(control, "safe_followup", told)
    interaction = MagicMock()
    interaction.channel = MagicMock(spec=discord.TextChannel)
    interaction.user = MagicMock(spec=discord.Member)
    interaction.response.send_message = AsyncMock()
    await control.TicketCloseModal(TICKET).on_submit(interaction)
    assert told.await_args.args[1] == "it stays"


async def test_a_long_ticket_keeps_its_end():
    texts = [f"msg {n}." for n in range(700)]
    full = await ts.build_transcript(_channel(None, texts))
    assert "msg 0." in full.text and "msg 699." in full.text
    assert full.text.index("msg 0.") < full.text.index("msg 699.")

    cut = await ts.build_transcript(_channel(None, texts), max_messages=500)
    assert "msg 699." in cut.text and "msg 199." not in cut.text
    assert "newest 500 messages" in cut.text and cut.complete


@pytest.mark.parametrize("change", ["clear", "move", "new_staff", "unavailable"])
async def test_transcript_rechecks_audience_after_close(monkeypatch, quiet, change):
    initial = _cfg(log_channel_id=12)
    guild, opener = _closing(monkeypatch, cfg=initial, dm_open=False)
    channel = _channel(guild, texts=("private history",))
    next_config = {
        "clear": None,
        "move": _cfg(log_channel_id=13),
        "new_staff": _cfg(log_channel_id=12, staff_role_id=100),
        "unavailable": TimeoutError(),
    }[change]
    monkeypatch.setattr(ts, "get_config", AsyncMock(side_effect=[initial, next_config]))
    result = await tm.close_ticket(channel, TICKET, MagicMock(id=3))
    assert result.success
    guild.get_channel.return_value.send.assert_not_awaited()
    opener.send.assert_awaited_once()
    channel.delete.assert_not_awaited()
