"""Farm workflow tests — the fresh-start fix + the get_status return-moment deltas.

The headline pin is the regression guard: a brand-new farm must start **empty**,
not full. ``chicken_farm.eggs_updated_at`` defaults to epoch 0, and settling from
1970 would instantly cap the coop (a free full collect for every new player), so
``_stored_state`` normalizes a zero timestamp to *now*.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from services import farm_workflow
from utils import farm as farm_mod

_NOW = 1_000_000_000


# --------------------------------------------------------------- fresh-start fix


def test_fresh_farm_starts_empty_not_full():
    # Fresh row defaults (chickens=1, eggs=0, eggs_updated_at=0, coop_level=0).
    stored = farm_workflow._stored_state(_NOW, 1, 0, 0, 0)
    assert stored.updated_at == _NOW  # epoch-0 normalized to now, not 1970
    settled = farm_mod.settle(stored, _NOW)
    assert settled.eggs == 0  # empty coop — no free full collect
    assert farm_mod.collect_value(settled.eggs) == 0


def test_real_timestamp_is_preserved():
    earlier = _NOW - 5 * farm_mod.LAY_INTERVAL_SECONDS
    stored = farm_workflow._stored_state(_NOW, 1, 0, earlier, 0)
    assert stored.updated_at == earlier  # a real timestamp is untouched
    settled = farm_mod.settle(stored, _NOW)
    assert settled.eggs == 5  # 5 intervals × 1 hen → 5 eggs accrued


# ------------------------------------------------------------------- get_status


@pytest.mark.asyncio
async def test_get_status_fresh_farm_reports_no_away_progress():
    with patch(
        "services.farm_workflow.db.get_chicken_farm",
        new=AsyncMock(return_value=(1, 0, 0, 0)),
    ):
        status = await farm_workflow.get_status(123, 456)
    assert status.eggs_gained == 0
    assert status.elapsed_seconds == 0
    assert status.state.eggs == 0
    assert status.at_capacity is False


@pytest.mark.asyncio
async def test_get_status_reports_accrued_delta():
    # 2 hens, last action 3 intervals ago, started with 1 stored egg.
    interval = farm_mod.LAY_INTERVAL_SECONDS
    ts = 1_700_000_000
    with (
        patch(
            "services.farm_workflow.db.get_chicken_farm",
            new=AsyncMock(return_value=(2, 1, ts, 0)),
        ),
        patch("services.farm_workflow.time.time", return_value=ts + 3 * interval),
    ):
        status = await farm_workflow.get_status(123, 456)
    # 2 hens × 3 intervals = 6 new eggs on top of the 1 stored.
    assert status.eggs_gained == 6
    assert status.state.eggs == 7
    assert status.elapsed_seconds == 3 * interval


@pytest.mark.asyncio
async def test_get_status_flags_capacity():
    with (
        patch(
            "services.farm_workflow.db.get_chicken_farm",
            new=AsyncMock(return_value=(1, 0, 1, 0)),
        ),
        patch("services.farm_workflow.time.time", return_value=10**9),
    ):
        status = await farm_workflow.get_status(123, 456)
    assert status.at_capacity is True
    assert status.state.eggs == farm_mod.coop_capacity(0, 1)


# ------------------------------------------------- 2026-12-20: first egg never laid


@pytest.mark.asyncio
async def test_fresh_farm_clock_is_persisted_so_the_first_egg_arrives():
    """A brand-new farm must start its laying clock once, then keep it.

    Before the fix, ``eggs_updated_at`` stayed 0 until the first successful
    collect, so every read normalized to its own *now* — one hen at "12
    eggs/hour" still showed 0/20 after 9½ minutes (fresh-server test).
    """
    interval = farm_mod.LAY_INTERVAL_SECONDS
    row = {"ts": 0}

    async def _get(_user, _guild):
        return (1, 0, row["ts"], 0)

    async def _start(_user, _guild, now):
        if row["ts"] == 0:
            row["ts"] = now

    start_mock = AsyncMock(side_effect=_start)
    with (
        patch("services.farm_workflow.db.get_chicken_farm", new=_get),
        patch("services.farm_workflow.db.start_chicken_farm_clock", new=start_mock),
        patch("services.farm_workflow.time.time", return_value=_NOW),
    ):
        first = await farm_workflow.get_status(1, 2)
    assert first.state.eggs == 0
    start_mock.assert_awaited_once_with(1, 2, _NOW)

    with (
        patch("services.farm_workflow.db.get_chicken_farm", new=_get),
        patch("services.farm_workflow.db.start_chicken_farm_clock", new=start_mock),
        patch(
            "services.farm_workflow.time.time",
            return_value=_NOW + 2 * interval + 30,  # ~10.5 minutes later
        ),
    ):
        later = await farm_workflow.get_status(1, 2)
    assert later.state.eggs == 2  # one hen, two lay intervals
    start_mock.assert_awaited_once()  # the clock is started exactly once


@pytest.mark.asyncio
async def test_running_farm_clock_is_never_rewritten():
    start_mock = AsyncMock()
    with (
        patch(
            "services.farm_workflow.db.get_chicken_farm",
            new=AsyncMock(return_value=(1, 0, _NOW - 10, 0)),
        ),
        patch("services.farm_workflow.db.start_chicken_farm_clock", new=start_mock),
        patch("services.farm_workflow.time.time", return_value=_NOW),
    ):
        await farm_workflow.get_state(1, 2)
    start_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_clock_start_failure_does_not_break_the_panel():
    with (
        patch(
            "services.farm_workflow.db.get_chicken_farm",
            new=AsyncMock(return_value=(1, 0, 0, 0)),
        ),
        patch(
            "services.farm_workflow.db.start_chicken_farm_clock",
            new=AsyncMock(side_effect=RuntimeError("db down")),
        ),
    ):
        state = await farm_workflow.get_state(1, 2)
    assert state.eggs == 0


def test_start_clock_sql_only_fills_an_unset_timestamp():
    from utils.db.games import farm as farm_db

    sql = " ".join(farm_db._START_CLOCK_SQL.split())
    assert "ON CONFLICT (user_id, guild_id) DO UPDATE" in sql
    assert "WHERE chicken_farm.eggs_updated_at = 0" in sql
    # Only the timestamp is touched on conflict — never chickens/eggs/coop.
    update_part = sql.split("DO UPDATE SET", 1)[1]
    assert "chickens" not in update_part.split("WHERE")[0]
