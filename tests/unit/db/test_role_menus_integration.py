"""Real-Postgres integration for role menus and threshold identity.

PR 1's ``test_role_menus.py`` covers the base CRUD; this file exercises the
two helpers PR 2 adds — ``replace_options`` (transactional full-list replace, the
builder's create/edit path) and ``list_posted_menus`` (the boot re-attach query).

Run against disposable PostgreSQL only. The CI job requires PostgreSQL, so
connection errors must fail the job. Cleanup targets one exact test guild.
"""

from __future__ import annotations

import asyncio
import os
from uuid import uuid4

import pytest
import pytest_asyncio

from utils.db import pool
from utils.db import role_menus as menus
from utils.db import roles

_TEST_GUILD = 9_000_000_000_000_000_078


async def _sweep() -> None:
    await pool.execute("DELETE FROM role_menus WHERE guild_id=$1", (_TEST_GUILD,))


@pytest_asyncio.fixture
async def postgres_pool():
    if os.environ.get("REQUIRE_POSTGRES") != "1":
        pytest.skip("Set REQUIRE_POSTGRES=1 for disposable PostgreSQL only")
    if not os.environ.get("DATABASE_URL"):
        pytest.fail("Disposable DATABASE_URL required")
    await pool.init()
    await _sweep()
    try:
        yield pool
    finally:
        await _sweep()
        await pool.close()


async def _new_menu() -> int:
    return await menus.create_menu(
        _TEST_GUILD,
        123,
        title="A",
        description=None,
    )


@pytest.mark.asyncio
async def test_replace_options_sets_ordered_list(postgres_pool):
    menu_id = await _new_menu()
    await menus.replace_options(menu_id, [(10, None, "Gamer"), (20, "🎨", "Artist")])
    opts = await menus.get_options(menu_id)
    assert [o["role_id"] for o in opts] == [10, 20]  # position order preserved
    assert opts[1]["emoji"] == "🎨"


@pytest.mark.asyncio
async def test_replace_options_replaces_and_dedupes(postgres_pool):
    menu_id = await _new_menu()
    await menus.replace_options(menu_id, [(10, None, None), (20, None, None)])
    # Replace with a new set that also contains a duplicate role id.
    await menus.replace_options(menu_id, [(30, None, None), (30, None, None)])
    opts = await menus.get_options(menu_id)
    assert [o["role_id"] for o in opts] == [30]  # replaced + deduped


@pytest.mark.asyncio
async def test_list_posted_menus_only_after_message_set(postgres_pool):
    menu_id = await _new_menu()
    posted_ids = {m["menu_id"] for m in await menus.list_posted_menus()}
    assert menu_id not in posted_ids  # not posted yet

    await menus.set_menu_message(menu_id, 7777)
    posted_ids = {m["menu_id"] for m in await menus.list_posted_menus()}
    assert menu_id in posted_ids


@pytest.mark.asyncio
async def test_external_delete_only_clears_the_current_publication(postgres_pool):
    from services import reaction_role_service as service

    first, second, other = await _new_menu(), await _new_menu(), await _new_menu()
    await menus.replace_options(first, [(90, None, "Blue")])
    await menus.set_menu_message(first, 111)
    await menus.set_menu_message(second, 112)
    await menus.set_menu_message(other, 113)

    assert await service.menu_posts_deleted(_TEST_GUILD + 1, 123, [111]) == 0
    assert await service.menu_posts_deleted(_TEST_GUILD, 124, [111]) == 0
    assert (await menus.get_menu(first))["message_id"] == 111
    assert await service.menu_posts_deleted(_TEST_GUILD, 123, [111, 112, 999]) == 2
    assert await service.menu_posts_deleted(_TEST_GUILD, 123, [111]) == 0
    assert (await menus.get_menu(other))["message_id"] == 113
    saved = await menus.get_menu(first)
    assert saved["message_id"] is None and saved["channel_id"] == 123
    assert saved["title"] == "A"
    assert [row["role_id"] for row in await menus.get_options(first)] == [90]
    posted = {m["menu_id"] for m in await menus.list_posted_menus()}
    assert first not in posted and second not in posted and other in posted

    await menus.set_menu_location(first, 123, 114)
    assert await service.menu_posts_deleted(_TEST_GUILD, 123, [111, 112]) == 0
    assert (await menus.get_menu(first))["message_id"] == 114
    await menus.set_menu_location(first, 124, 115)
    assert await service.menu_posts_deleted(_TEST_GUILD, 123, [114]) == 0
    assert (await menus.get_menu(first))["message_id"] == 115


@pytest.mark.asyncio
async def test_count_refresh_finds_only_affected_posts_once(postgres_pool):
    ids = []
    for channel, counted, role_ids in [(101, True, [1, 2]), (102, True, [2]),
                                    (103, False, [2]), (104, True, [3])]:
        mid = await menus.create_menu(
            _TEST_GUILD, channel, title="Choices", description=None, show_counts=counted
        )
        ids.append(mid)
        await menus.replace_options(mid, [(r, None, None) for r in role_ids])
        await menus.set_menu_message(mid, 800 + channel)
    assert [p["menu_id"] for p in await menus.list_counted_posts(_TEST_GUILD, [1, 2])] == ids[:2]
    restored = await menus.list_counted_posts(_TEST_GUILD, None)
    assert [p["menu_id"] for p in restored] == ids
    renamed = await menus.list_counted_posts(_TEST_GUILD, [2], labels=[2])
    assert [p["menu_id"] for p in renamed] == ids[:3]
    mixed = await menus.list_counted_posts(_TEST_GUILD, [2, 3], labels=[3])
    assert [p["menu_id"] for p in mixed] == [ids[0], ids[1], ids[3]]
    assert not await menus.list_counted_posts(_TEST_GUILD + 1, [2], labels=[2])
    assert not await menus.list_counted_posts(_TEST_GUILD + 1, None)
    draft = await menus.create_menu(
        _TEST_GUILD, 105, title="Not posted", description=None, show_counts=False
    )
    await menus.replace_options(draft, [(4, None, None)])
    assert await menus.posted_role_ids(_TEST_GUILD) == {1, 2, 3}
    assert not await menus.posted_role_ids(_TEST_GUILD + 1)
    await menus.set_menu_message(draft, 905)
    assert await menus.posted_role_ids(_TEST_GUILD) == {1, 2, 3, 4}
    assert not await menus.list_counted_posts(_TEST_GUILD + 1, [1, 2])


@pytest.mark.asyncio
@pytest.mark.parametrize("editing", [False, True])
async def test_failed_options_roll_back_menu_and_opt_in(postgres_pool, editing):
    import asyncpg

    from services import reaction_role_service as service

    mid = await _new_menu()
    await menus.replace_options(mid, [(51, None, "Original")])
    before = await menus.list_menus(_TEST_GUILD)
    fields = dict(
        guild_id=_TEST_GUILD, title="Replacement", description=None,
        style="button", mode="normal", max_roles=0, show_counts=True,
        options=[service.RoleOption(1 << 70)], actor_id=42,
    )
    # PostgreSQL bigint rejects this option after the menu header was written.
    with pytest.raises(asyncpg.DataError):
        if editing:
            await service.update_menu(menu_id=mid, **fields)
        else:
            await service.create_menu(channel_id=123, **fields)
    assert await menus.list_menus(_TEST_GUILD) == before
    assert [r["role_id"] for r in await menus.get_options(mid)] == [51]


@pytest.mark.asyncio
async def test_selection_reads_post_rule_and_role_ids_together(postgres_pool):
    mid = await _new_menu()
    await menus.replace_options(mid, [(51, None, "Original"), (42, None, "Other")])
    await menus.set_menu_message(mid, 800)
    row = await menus.get_selection(mid)
    assert row["guild_id"] == _TEST_GUILD and row["channel_id"] == 123
    assert row["message_id"] == 800 and row["mode"] == "normal"
    assert row["max_roles"] == 0 and row["role_ids"] == [51, 42]
    assert await menus.get_selection(-1) is None


# Role threshold regressions share this job's disposable PostgreSQL fixture.
@pytest_asyncio.fixture
async def threshold_guild(postgres_pool):
    query = "DELETE FROM role_thresholds WHERE guild_id=$1"
    await postgres_pool.execute(query, (_TEST_GUILD,))
    try:
        yield _TEST_GUILD
    finally:
        await postgres_pool.execute(query, (_TEST_GUILD,))


@pytest.mark.asyncio
async def test_namesakes_cannot_rebind_the_other_tier(threshold_guild):
    guild = threshold_guild
    await roles.set_role_xp_threshold(guild, "Blue", 8, True, role_id=11)
    for other in (22, None):
        with pytest.raises(roles.ThresholdConflictError):
            await roles.set_role_threshold(guild, "Blue", 4, role_id=other)
    await roles.set_role_threshold(guild, "Blue", 4, role_id=11)
    with pytest.raises(roles.ThresholdConflictError):
        await roles.set_role_xp_threshold(guild, "Blue", 3, True, role_id=22)
    (row,) = await roles.get_role_thresholds(guild)
    assert (row["role_id"], row["level_required"], row["days_required"]) == (11, 8, 4)

    await roles.clear_role_xp_threshold(guild, "Blue", role_id=11)
    await roles.clear_role_time_threshold(guild, "Blue", role_id=11)
    await roles.set_role_threshold(guild, "Blue", 3, role_id=22)
    await roles.set_role_xp_threshold(guild, "Blue", 5, True, role_id=22)
    for clear in (
        roles.clear_role_time_threshold,
        roles.clear_role_xp_threshold,
        roles.remove_role_threshold,
    ):
        with pytest.raises(roles.ThresholdConflictError):
            await clear(guild, "Blue", role_id=11)
    (row,) = await roles.get_role_thresholds(guild)
    assert (row["role_id"], row["level_required"], row["days_required"]) == (22, 5, 3)


@pytest.mark.asyncio
async def test_concurrent_rename_keeps_one_row(threshold_guild):
    guild = threshold_guild
    await asyncio.gather(
        roles.set_role_threshold(guild, "Blue", 4, role_id=11),
        roles.set_role_xp_threshold(guild, "Sea", 8, True, role_id=11),
    )
    (row,) = await roles.get_role_thresholds(guild)
    assert (row["role_id"], row["level_required"], row["days_required"]) == (11, 8, 4)
    await roles.set_role_threshold(guild, "Sky", 7, role_id=11, display_name="Sky")
    (updated,) = await roles.get_role_thresholds(guild)
    assert updated["role_name"] == row["role_name"]
    assert updated["display_name"] == "Sky"
    assert updated["days_required"] == 7


@pytest.mark.asyncio
async def test_zero_days_cannot_be_converted_into_xp_or_lost(threshold_guild):
    guild = threshold_guild
    await roles.set_role_threshold(guild, "Blue", 0, role_id=11)
    with pytest.raises(roles.ThresholdConflictError):
        await roles.set_role_xp_threshold(guild, "Blue", 2, True, role_id=11)
    with pytest.raises(roles.ThresholdConflictError):
        await roles.clear_role_xp_threshold(guild, "Blue", role_id=11)
    (row,) = await roles.get_role_thresholds(guild)
    assert row["days_required"] == 0 and row["level_required"] is None
    await roles.clear_role_time_threshold(guild, "Blue", role_id=11)
    await roles.set_role_xp_threshold(guild, "Blue", 2, True, role_id=11)
    await roles.set_role_xp_threshold(guild, "Blue", 4, False, role_id=11)
    with pytest.raises(roles.ThresholdConflictError):
        await roles.set_role_threshold(guild, "Blue", 0, role_id=11)
    (row,) = await roles.get_role_thresholds(guild)
    assert row["level_required"] == 4 and not row["xp_auto_assign"]


@pytest.mark.asyncio
async def test_legacy_threshold_requires_name_only_identity(threshold_guild):
    guild = threshold_guild
    await roles.set_role_threshold(guild, "Blue", 30)
    await roles.set_role_threshold(guild, "Blue", 5)
    with pytest.raises(roles.ThresholdConflictError):
        await roles.set_role_threshold(guild, "blue", 4)
    with pytest.raises(roles.ThresholdConflictError):
        await roles.set_role_xp_threshold(guild, "Blue", 2, True, role_id=11)
    with pytest.raises(roles.ThresholdConflictError):
        await roles.set_role_threshold(guild, " blue ", 3, role_id=11)
    (legacy,) = await roles.get_role_thresholds(guild)
    assert legacy["role_id"] is None and legacy["days_required"] == 5
    await roles.clear_role_time_threshold(guild, "Blue", role_id=None)
    assert not await roles.get_role_thresholds(guild)


@pytest.mark.asyncio
async def test_rename_cannot_bypass_exact_name_legacy_xp_rule(threshold_guild):
    guild = threshold_guild
    await roles.set_role_threshold(guild, "Blue", 4, role_id=11)
    await roles.set_role_xp_threshold(guild, "Sky", 2, True)
    with pytest.raises(roles.ThresholdConflictError, match="name-only XP"):
        await roles.set_role_xp_threshold(guild, "Sky", 8, True, role_id=11)
    (legacy,) = await roles.get_xp_threshold_roles(guild)
    assert legacy["role_id"] is None and legacy["level_required"] == 2
    await roles.clear_role_xp_threshold(guild, "Sky", role_id=None)
    await roles.set_role_xp_threshold(guild, "Sky", 8, True, role_id=11)
    (saved,) = await roles.get_role_thresholds(guild)
    assert (saved["role_id"], saved["days_required"], saved["level_required"]) == (11, 4, 8)


@pytest.mark.asyncio
async def test_two_namesakes_racing_leave_only_one_rule(threshold_guild):
    guild = threshold_guild
    results = await asyncio.gather(
        roles.set_role_threshold(guild, "Blue", 4, role_id=11),
        roles.set_role_xp_threshold(guild, "Blue", 8, True, role_id=22),
        return_exceptions=True,
    )
    assert sum(isinstance(r, roles.ThresholdConflictError) for r in results) == 1
    (row,) = await roles.get_role_thresholds(guild)
    assert (row["role_id"], row["days_required"], row["level_required"]) in {
        (11, 4, None),
        (22, 0, 8),
    }


@pytest.mark.asyncio
async def test_concurrent_xp_clear_cannot_erase_a_saved_zero_day_rule(threshold_guild):
    guild = threshold_guild
    await roles.set_role_xp_threshold(guild, "Blue", 8, True, role_id=11)
    cleared, saved = await asyncio.gather(
        roles.clear_role_xp_threshold(guild, "Blue", role_id=11),
        roles.set_role_threshold(guild, "Blue", 0, role_id=11),
        return_exceptions=True,
    )
    assert cleared is None
    rows = await roles.get_role_thresholds(guild)
    if isinstance(saved, roles.ThresholdConflictError):
        assert rows == []
    else:
        assert saved is None
        (row,) = rows
        assert row["days_required"] == 0 and row["level_required"] is None


@pytest.mark.asyncio
async def test_reaction_unlink_requires_the_original_binding(postgres_pool):
    key = (_TEST_GUILD, 555, "<a:wave:123456789012345678>")
    try:
        await roles.add_reaction_role(*key, 42)
        await roles.add_reaction_role(*key, 43)
        assert not await roles.remove_reaction_role(*key, 42)
        assert not await roles.remove_reaction_role(_TEST_GUILD + 1, 555, key[2], 43)
        assert await roles.get_reaction_role(*key) == 43
        results = await asyncio.gather(
            roles.remove_reaction_role(*key, 43),
            roles.remove_reaction_role(*key, 43),
        )
        assert sorted(results) == [False, True]
        assert await roles.get_reaction_role(*key) is None
    finally:
        await pool.execute(
            "DELETE FROM reaction_roles WHERE guild_id=$1 AND message_id=$2 AND emoji=$3",
            key,
        )


@pytest.mark.asyncio
async def test_repost_survives_worker_loss_before_link(postgres_pool):
    """Disposable prototype only. A committed reservation precedes any HTTP send."""
    menu = await _new_menu()
    await menus.set_menu_message(menu, 10)
    table = "qa_publish_" + uuid4().hex
    # Deliberately visible to other connections, unlike a temporary table.
    await pool.execute(
        f"""CREATE TABLE {table} (
            guild_id bigint NOT NULL, menu_id bigint NOT NULL, request_id uuid NOT NULL UNIQUE,
            expected_message_id bigint NOT NULL, posted_id bigint);
            CREATE UNIQUE INDEX ON {table} (guild_id, menu_id) WHERE posted_id IS NULL"""
    )

    async def lock(conn, original):
        return await conn.fetchval(
            """SELECT true FROM role_menus
               WHERE guild_id=$1 AND menu_id=$2 AND channel_id=123
                 AND message_id IS NOT DISTINCT FROM $3 FOR UPDATE""",
            _TEST_GUILD, menu, original,
        )

    async def reserve(request, original=10):
        async with pool.transaction() as conn:
            if not await lock(conn, original):
                return False
            won = await conn.fetchval(
                f"""INSERT INTO {table} (guild_id,menu_id,request_id,expected_message_id)
                    VALUES ($1,$2,$3,$4)
                    ON CONFLICT DO NOTHING RETURNING true""",
                _TEST_GUILD, menu, request, original,
            )
        return bool(won)

    async def link(request, original, posted, *, interrupt=False):
        async with pool.transaction() as conn:
            if not await lock(conn, original):
                return False
            owned = await conn.fetchval(
                f"""UPDATE {table} SET posted_id=$4 WHERE guild_id=$1 AND menu_id=$2
                    AND request_id=$3 AND posted_id IS NULL
                    AND expected_message_id=$5 RETURNING true""",
                _TEST_GUILD, menu, request, posted, original,
            )
            if not owned:
                return False
            await conn.execute(
                "UPDATE role_menus SET message_id=$2 WHERE menu_id=$1", menu, posted
            )
            if interrupt:
                raise asyncio.CancelledError
        return True

    try:
        # Distinct dashboard and Discord requests from the same saved location.
        requests = [uuid4(), uuid4()]
        results = await asyncio.gather(*(reserve(r) for r in requests))
        assert sorted(results) == [False, True]
        winner = requests[results.index(True)]
        loser = requests[results.index(False)]
        # Simulate Discord accepting message 11 followed by loss of the worker.
        # Neither the original request nor a new editor may authorize another send.
        assert not await reserve(winner)
        assert not await reserve(uuid4())
        assert not await link(loser, 10, 11)
        assert not await link(winner, 9, 11)
        with pytest.raises(asyncio.CancelledError):
            await link(winner, 10, 11, interrupt=True)
        assert (await menus.get_menu(menu))["message_id"] == 10
        assert not await reserve(uuid4())
        # Trusted reconciliation verified the exact accepted post.
        assert await link(winner, 10, 11)
        assert not await link(winner, 10, 12)
        assert not await reserve(uuid4(), 10)
        assert not await reserve(winner, 11)
        fresh = uuid4()
        assert await reserve(fresh, 11)
        # An independent writer moved the post. Even a refreshed caller cannot
        # reinterpret the dispatch permit as permission to overwrite that move.
        await menus.set_menu_message(menu, 12)
        assert not await link(fresh, 11, 13)
        assert not await link(fresh, 12, 13)
        assert not await reserve(uuid4(), 12)
        assert (await menus.get_menu(menu))["message_id"] == 12
    finally:
        await pool.execute(f"DROP TABLE {table}")
