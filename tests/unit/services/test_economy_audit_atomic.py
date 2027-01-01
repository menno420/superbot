"""A coin change and its audit row commit together, on a real database."""

from __future__ import annotations

import os

import asyncpg
import pytest

from core.events import bus
from services import economy_service
from utils import db
from utils.db import pool

pytestmark = pytest.mark.skipif(
    not os.environ.get("REQUIRE_POSTGRES"),
    reason="REQUIRE_POSTGRES unset — real-Postgres test",
)

GUILD, USER = 1398000000000990071, 1398000000000990072

_REFUSE = f"""
CREATE OR REPLACE FUNCTION test_refuse_economy_audit() RETURNS trigger
LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'audit refused'; END $$;
DROP TRIGGER IF EXISTS test_refuse_economy_audit ON economy_audit_log;
CREATE TRIGGER test_refuse_economy_audit BEFORE INSERT ON economy_audit_log
FOR EACH ROW WHEN (NEW.guild_id = {GUILD})
EXECUTE FUNCTION test_refuse_economy_audit();
"""
_ALLOW = "DROP TRIGGER IF EXISTS test_refuse_economy_audit ON economy_audit_log"


async def _clear() -> None:
    await pool.execute(_ALLOW)
    for table in ("economy_audit_log", "xp"):
        await pool.execute(
            f"DELETE FROM {table} WHERE guild_id = $1",  # noqa: S608
            (GUILD,),
        )


@pytest.fixture
async def seen():
    """A wallet of 100 and every balance event, with the balance it could read."""
    events: list[tuple[int, int]] = []

    async def listen(**payload):
        if payload["guild_id"] == GUILD:
            # Another connection: only committed data is visible to it.
            events.append((payload["delta"], await db.get_coins(USER, GUILD)))

    await db.init()
    await _clear()
    await db.credit_coins(USER, GUILD, 100)
    bus.on(economy_service.EVT_BALANCE_CHANGED, listen)
    try:
        yield events
    finally:
        bus.off(economy_service.EVT_BALANCE_CHANGED, listen)
        await _clear()
        await db.close()


async def _audit_deltas() -> list[int]:
    rows = await pool.fetchall(
        "SELECT delta FROM economy_audit_log WHERE guild_id = $1 ORDER BY delta",
        (GUILD,),
    )
    return [row["delta"] for row in rows]


def _credit():
    return economy_service.credit(GUILD, USER, 40, reason="test:credit")


def _refund():
    return economy_service.refund(GUILD, USER, 40, reason="test:refund")


def _debit():
    return economy_service.debit(GUILD, USER, 40, reason="test:debit")


def _overdraft():
    return economy_service.debit(
        GUILD, USER, 400, reason="test:overdraft", allow_overdraft=True
    )


def _transfer():
    return economy_service.transfer(GUILD, USER, USER + 1, 40, reason="test:gift")


@pytest.mark.parametrize("move", [_credit, _refund, _debit, _overdraft, _transfer])
async def test_no_coins_move_when_the_audit_row_cannot_be_written(seen, move):
    async with pool.get().acquire() as conn:
        await conn.execute(_REFUSE)

    with pytest.raises(asyncpg.RaiseError):
        await move()

    assert await db.get_coins(USER, GUILD) == 100
    assert await db.get_coins(USER + 1, GUILD) == 0
    assert await _audit_deltas() == []
    assert seen == []


@pytest.mark.parametrize(
    ("move", "balance", "delta"),
    [(_credit, 140, 40), (_refund, 140, 40), (_debit, 60, -40), (_overdraft, 0, -400)],
)
async def test_a_change_is_committed_with_its_row_before_the_event(
    seen, move, balance, delta
):
    assert await move() == balance

    assert await _audit_deltas() == [delta]
    assert seen == [(delta, balance)]


async def test_a_refused_debit_writes_nothing(seen):
    with pytest.raises(economy_service.InsufficientFundsError):
        await economy_service.debit(GUILD, USER, 101, reason="test:short")

    assert await db.get_coins(USER, GUILD) == 100
    assert await _audit_deltas() == []
    assert seen == []
