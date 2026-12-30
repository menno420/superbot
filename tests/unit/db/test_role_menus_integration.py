"""Real-Postgres integration for the PR 2 additions to utils.db.role_menus.

PR 1's ``test_role_menus.py`` covers the base CRUD; this file exercises only the
two helpers PR 2 adds — ``replace_options`` (transactional full-list replace, the
builder's create/edit path) and ``list_posted_menus`` (the boot re-attach query).

Run against disposable PostgreSQL only. The CI job requires PostgreSQL, so
connection errors must fail the job. Cleanup targets one exact test guild.
"""

from __future__ import annotations

import os

import pytest
import pytest_asyncio

from utils.db import pool
from utils.db import role_menus as menus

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
    for channel, counted, roles in [(101, True, [1, 2]), (102, True, [2]),
                                    (103, False, [2]), (104, True, [3])]:
        mid = await menus.create_menu(
            _TEST_GUILD, channel, title="Choices", description=None, show_counts=counted
        )
        ids.append(mid)
        await menus.replace_options(mid, [(r, None, None) for r in roles])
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
