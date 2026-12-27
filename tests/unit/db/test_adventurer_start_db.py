"""The rows of the start for new members, on a real Postgres."""

from __future__ import annotations

import os

import pytest
import pytest_asyncio

from services import adventurer_start as service
from utils import db as database
from utils.db import adventurer_start as db
from utils.db import pool

pytestmark = pytest.mark.skipif(
    not os.environ.get("REQUIRE_POSTGRES"),
    reason="REQUIRE_POSTGRES unset — real-Postgres test",
)

GUILD = 987_654_321_012_345_678


@pytest_asyncio.fixture
async def postgres():
    await database.init()
    await db.delete_for_guild(GUILD)
    try:
        yield
    finally:
        await db.delete_for_guild(GUILD)
        await database.close()
        await pool.close()


async def test_every_choice_is_kept_and_a_first_copy_stays(postgres):
    assert not (await service.load(GUILD)).is_on
    await service.choose_start_channel(GUILD, 1)
    assert await service.choose_role(GUILD, 2) is None
    await service.choose_visible(GUILD, [3, 4])
    await service.choose_open(GUILD, [GUILD, 5])
    await db.set_on(GUILD, True, (1, 9))
    start = await service.load(GUILD)
    assert (start.start_channel_id, start.role_id, start.is_on) == (1, 2, True)
    assert (start.visible_ids, start.open_ids) == ((3, 4), (GUILD, 5))
    assert (start.message_channel_id, start.message_id) == (1, 9)

    first = [{"id": GUILD, "type": "role", "allow": 0, "deny": 1024}]
    await db.save_channel(GUILD, 5, first, {str(GUILD): False})
    await db.set_done(GUILD, 5, True)
    await db.save_channel(GUILD, 5, [], {"2": True})
    [saved] = await service._saved(GUILD)
    assert saved.earlier(GUILD) is False and saved.had(GUILD) and not saved.done
    assert saved.written == {GUILD: False, 2: True}
    assert "Undo it first" in await service.choose_role(GUILD, 7)

    assert await db.add_adventurer(GUILD, 50)
    assert not await db.add_adventurer(GUILD, 50)
    assert await db.is_adventurer(GUILD, 50)

    await db.forget_channel(GUILD, 5)
    await db.set_on(GUILD, False, None)
    assert await db.saved_channels(GUILD) == []
    await db.delete_for_guild(GUILD)
    assert await db.get(GUILD) is None and not await db.is_adventurer(GUILD, 50)
