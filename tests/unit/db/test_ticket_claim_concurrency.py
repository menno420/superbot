"""Two staff pressing Claim together: one of them gets it (real database)."""

import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import ticket_mutation
from utils import db
from utils.db import pool

pytestmark = pytest.mark.skipif(
    not os.environ.get("REQUIRE_POSTGRES"),
    reason="REQUIRE_POSTGRES unset — real-Postgres test",
)

GUILD = 1398000000000990071


async def _clear():
    await pool.execute("DELETE FROM tickets WHERE guild_id = $1", (GUILD,))


async def test_only_one_of_two_simultaneous_claims_wins(monkeypatch):
    monkeypatch.setattr(ticket_mutation, "_emit_audit", AsyncMock())
    await db.init()
    try:
        await _clear()
        ticket_id = await db.ticket_create(GUILD, 72, 73, "help", created_at=1)
        seen = await db.ticket_get(ticket_id)
        results = await asyncio.gather(
            *(
                ticket_mutation.claim_ticket(
                    seen, SimpleNamespace(id=user, mention=f"<@{user}>")
                )
                for user in (81, 82)
            )
        )
        assert sorted(r.success for r in results) == [False, True]
        winner = next(u for u, r in zip((81, 82), results) if r.success)
        assert (await db.ticket_get(ticket_id))["claimed_by"] == winner
    finally:
        await _clear()
        await db.close()
