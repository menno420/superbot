"""Real-Postgres tests: a ticket dies with its channel."""

from __future__ import annotations

import os
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
import pytest_asyncio

from services import ticket_mutation, ticket_service
from utils import db as database
from utils.db import pool

_GUILD = 992_000_000_000_000_000
_MEMBER = 992_000_000_000_000_001
_CHANNEL = 992_000_000_000_000_010


async def _sweep() -> None:
    for table in ("tickets", "ticket_config"):
        await pool.execute(f"DELETE FROM {table} WHERE guild_id = $1", (_GUILD,))


@pytest_asyncio.fixture
async def ticket_db():
    if os.environ.get("REQUIRE_POSTGRES") != "1":
        pytest.skip("Disposable PostgreSQL integration test")
    if not os.environ.get("DATABASE_URL"):
        pytest.fail("Missing disposable DATABASE_URL")
    await database.init()
    try:
        await _sweep()
        await database.ticket_upsert_config(_GUILD, staff_role_id=55, updated_at=1)
        yield
    finally:
        try:
            await _sweep()
        finally:
            await database.close()
            await pool.close()


async def _open() -> dict:
    await database.ticket_create(_GUILD, _CHANNEL, _MEMBER, "help", created_at=1)
    return await database.ticket_get_by_channel(_CHANNEL)


def _guild(fetch: AsyncMock) -> MagicMock:
    guild = MagicMock(id=_GUILD)
    guild.me.id = 1
    guild.get_channel.return_value = None
    guild.fetch_channel = fetch
    return guild


async def _may_open() -> bool:
    return (await ticket_service.check_open_eligibility(_GUILD, _MEMBER)).allowed


@pytest.mark.asyncio
async def test_deleting_the_channel_frees_the_member(ticket_db):
    ticket = await _open()
    assert not await _may_open()

    assert await ticket_mutation.close_deleted_channel(_guild(AsyncMock()), _CHANNEL)

    assert (await database.ticket_get(ticket["id"]))["status"] == "closed"
    assert await _may_open()


@pytest.mark.asyncio
async def test_channel_deleted_while_away_is_released(ticket_db):
    await _open()
    gone = discord.NotFound(MagicMock(status=404), "Unknown Channel")

    await ticket_mutation.release_vanished_tickets(
        _guild(AsyncMock(side_effect=gone)), _MEMBER
    )

    assert await _may_open()


@pytest.mark.asyncio
async def test_unreachable_channel_keeps_the_ticket(ticket_db):
    await _open()
    away = discord.HTTPException(MagicMock(status=503), "unavailable")

    await ticket_mutation.release_vanished_tickets(
        _guild(AsyncMock(side_effect=away)), _MEMBER
    )

    assert not await _may_open()
