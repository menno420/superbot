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
from typing import NamedTuple
from uuid import UUID, uuid4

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


async def _initial_link(menu, message, *, channel=123):
    await menus.set_menu_message(
        menu, message, guild_id=_TEST_GUILD, expected_channel_id=channel
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("original", [None, 111])
async def test_competing_links_keep_one_winner(postgres_pool, original):
    menu = await _new_menu()
    if original is not None:
        await _initial_link(menu, original)

    async def settle(message):
        try:
            if original is None:
                await _initial_link(menu, message)
            else:
                await menus.set_menu_location(
                    menu, 124, message, guild_id=_TEST_GUILD,
                    expected_channel_id=123, expected_message_id=original,
                )
        except menus.StaleMenuLocationError:
            return None
        return message

    results = await asyncio.gather(settle(112), settle(113))
    winner, = [message for message in results if message is not None]
    row = await menus.get_menu(menu)
    assert row["message_id"] == winner
    assert row["channel_id"] == (123 if original is None else 124)


@pytest.mark.asyncio
async def test_only_exact_original_location_can_move(postgres_pool):
    menu = await _new_menu()
    with pytest.raises(menus.StaleMenuLocationError):
        await _initial_link(menu, 111, channel=124)
    with pytest.raises(menus.StaleMenuLocationError):
        await menus.set_menu_message(menu, 111, guild_id=_TEST_GUILD + 1, expected_channel_id=123)
    await _initial_link(menu, 111)
    for guild, channel, message in (
        (_TEST_GUILD + 1, 123, 111), (_TEST_GUILD, 124, 111),
        (_TEST_GUILD, 123, 110), (_TEST_GUILD, 123, None),
    ):
        with pytest.raises(menus.StaleMenuLocationError):
            await menus.set_menu_location(
                menu, 125, 112, guild_id=guild,
                expected_channel_id=channel, expected_message_id=message,
            )
    row = await menus.get_menu(menu)
    assert (row["channel_id"], row["message_id"]) == (123, 111)


@pytest.mark.asyncio
async def test_deleted_menu_cannot_acknowledge_either_link(postgres_pool):
    menu = await _new_menu()
    await menus.delete_menu(menu)
    with pytest.raises(menus.StaleMenuLocationError):
        await _initial_link(menu, 111)
    with pytest.raises(menus.StaleMenuLocationError):
        await menus.set_menu_location(
            menu, 124, 112, guild_id=_TEST_GUILD, expected_channel_id=123, expected_message_id=None
        )
    assert await menus.get_menu(menu) is None


@pytest.mark.asyncio
async def test_only_matching_unpublished_menu_can_be_cleaned_up(postgres_pool):
    menu = await _new_menu()
    await menus.replace_options(menu, [(51, None, "Blue")])
    for guild, channel in ((_TEST_GUILD + 1, 123), (_TEST_GUILD, 124)):
        with pytest.raises(menus.StaleMenuLocationError):
            await menus.delete_menu(menu, guild_id=guild, unpublished_channel_id=channel)

    # A different worker linked its post before the original send was refused.
    await _initial_link(menu, 111)
    with pytest.raises(menus.StaleMenuLocationError):
        await menus.delete_menu(menu, guild_id=_TEST_GUILD, unpublished_channel_id=123)
    assert (await menus.get_menu(menu))["message_id"] == 111
    assert [row["role_id"] for row in await menus.get_options(menu)] == [51]

    unposted = await _new_menu()
    await menus.delete_menu(unposted, guild_id=_TEST_GUILD, unpublished_channel_id=123)
    assert await menus.get_menu(unposted) is None
    with pytest.raises(menus.StaleMenuLocationError):
        await menus.delete_menu(unposted, guild_id=_TEST_GUILD, unpublished_channel_id=123)


@pytest.mark.asyncio
async def test_list_posted_menus_only_after_message_set(postgres_pool):
    menu_id = await _new_menu()
    posted_ids = {m["menu_id"] for m in await menus.list_posted_menus()}
    assert menu_id not in posted_ids  # not posted yet

    await _initial_link(menu_id, 7777)
    posted_ids = {m["menu_id"] for m in await menus.list_posted_menus()}
    assert menu_id in posted_ids


@pytest.mark.asyncio
async def test_external_delete_only_clears_the_current_publication(postgres_pool):
    from services import reaction_role_service as service

    first, second, other = await _new_menu(), await _new_menu(), await _new_menu()
    await menus.replace_options(first, [(90, None, "Blue")])
    await _initial_link(first, 111)
    await _initial_link(second, 112)
    await _initial_link(other, 113)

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

    await menus.set_menu_location(
        first, 123, 114, guild_id=_TEST_GUILD, expected_channel_id=123, expected_message_id=None
    )
    assert await service.menu_posts_deleted(_TEST_GUILD, 123, [111, 112]) == 0
    assert (await menus.get_menu(first))["message_id"] == 114
    await menus.set_menu_location(
        first, 124, 115, guild_id=_TEST_GUILD, expected_channel_id=123, expected_message_id=114
    )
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
        await _initial_link(mid, 800 + channel, channel=channel)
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
    await _initial_link(draft, 905, channel=105)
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
    await _initial_link(mid, 800)
    row = await menus.get_selection(mid)
    assert row["style"] == "dropdown"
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


async def _authorized():
    return None


async def _review(guild, **changes):
    rows = await roles.get_reviewable_thresholds(guild)
    name = changes.get("role_name", "Blue")
    revision = next((row["revision"] for row in rows if row["role_name"] == name), "absent")
    return dict(
        guild_id=guild,
        role_name="Blue",
        days_required=4,
        level_required=8,
        xp_auto_assign=True,
        display_name="Original",
        reviewed_role_id=11,
        reviewed_role_name="Sea",
        revision=revision,
        schedule_revision=rows[0]["schedule_revision"] if rows else frozenset(),
        revalidate=_authorized,
    ) | changes


@pytest.mark.asyncio
@pytest.mark.parametrize("days,level,enabled", [(0, None, False), (4, None, False), (0, 8, False), (4, 8, True)])
async def test_review_links_only_id_and_blocks_replay(threshold_guild, days, level, enabled):
    guild = threshold_guild
    if days or level is None:
        await roles.set_role_threshold(guild, "Blue", days, display_name="Original")
    if level is not None:
        await roles.set_role_xp_threshold(guild, "Blue", level, enabled, display_name="Original")
    (before,) = await roles.get_role_thresholds(guild)
    reviewed = await _review(guild, days_required=days, level_required=level, xp_auto_assign=enabled)
    await roles.link_reviewed_threshold(**reviewed)
    with pytest.raises(roles.ThresholdConflictError):
        await roles.link_reviewed_threshold(**reviewed)
    with pytest.raises(roles.ThresholdConflictError):
        await roles.clear_role_time_threshold(guild, "Blue", role_id=None)
    assert await roles.get_role_thresholds(guild) == [dict(before, role_id=11)]


@pytest.mark.asyncio
@pytest.mark.parametrize("delete_first", [False, True])
async def test_review_rejects_identical_replacement(threshold_guild, delete_first):
    guild = threshold_guild

    async def write():
        await roles.set_role_threshold(guild, "Blue", 4, display_name="Original")
        await roles.set_role_xp_threshold(guild, "Blue", 8, True)

    await write()
    preview = await _review(guild)
    before = await roles.get_role_thresholds(guild)
    if delete_first:
        await roles.remove_role_threshold(guild, "Blue", role_id=None)
    await write()
    assert await roles.get_role_thresholds(guild) == before
    with pytest.raises(roles.ThresholdConflictError):
        await roles.link_reviewed_threshold(**preview)
    assert await roles.get_role_thresholds(guild) == before
    await roles.link_reviewed_threshold(**(await _review(guild)))


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [PermissionError, asyncio.TimeoutError, asyncio.CancelledError])
async def test_review_rolls_back_if_final_validation_fails(threshold_guild, failure):
    guild = threshold_guild

    async def denied():
        raise failure

    await roles.set_role_threshold(guild, "Blue", 4, display_name="Original")
    await roles.set_role_xp_threshold(guild, "Blue", 8, True)
    preview = await _review(guild)
    before = await roles.get_role_thresholds(guild)
    with pytest.raises(failure):
        await roles.link_reviewed_threshold(**(preview | {"revalidate": denied}))
    assert await roles.get_role_thresholds(guild) == before
    await roles.link_reviewed_threshold(**preview)


@pytest.mark.asyncio
async def test_review_refuses_stale_or_invalid_snapshot(threshold_guild):
    guild = threshold_guild
    await roles.set_role_threshold(guild, "Blue", 4, display_name="Original")
    await roles.set_role_xp_threshold(guild, "Blue", 8, True)
    before = await roles.get_role_thresholds(guild)
    for change in (
        dict(role_name="blue"), dict(days_required=5), dict(level_required=9),
        dict(xp_auto_assign=False), dict(display_name=None), dict(reviewed_role_id=guild),
        dict(reviewed_role_id=True), dict(reviewed_role_id=0), dict(reviewed_role_id=2**63),
        dict(reviewed_role_name=" "), dict(guild_id=guild + 1),
    ):
        with pytest.raises(roles.ThresholdConflictError):
            await roles.link_reviewed_threshold(**(await _review(guild, **change)))
    assert await roles.get_role_thresholds(guild) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("other,role_id,label", [
    ("Red", 11, None), (" sea ", 22, None), ("Red", 22, "SEA"), ("Sea", None, None),
])
async def test_review_refuses_collisions(threshold_guild, other, role_id, label):
    guild = threshold_guild
    await roles.set_role_threshold(guild, "Blue", 4, display_name="Original")
    await roles.set_role_xp_threshold(guild, "Blue", 8, True)
    await roles.set_role_threshold(guild, other, 30, role_id=role_id, display_name=label)
    before = await roles.get_role_thresholds(guild)
    with pytest.raises(roles.ThresholdConflictError):
        await roles.link_reviewed_threshold(**(await _review(guild)))
    assert await roles.get_role_thresholds(guild) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["add", "delete", "edit", "identical"])
async def test_repair_rejects_changed_sibling_schedule(threshold_guild, change):
    guild = threshold_guild
    await roles.set_role_threshold(guild, "Blue", 4, display_name="Original")
    await roles.set_role_xp_threshold(guild, "Blue", 8, True)
    if change != "add":
        await roles.set_role_threshold(guild, "Green", 4, role_id=33)
    preview = await _review(guild)
    if change == "delete":
        await roles.remove_role_threshold(guild, "Green", role_id=33)
    else:
        await roles.set_role_threshold(guild, "Green", 7 if change == "edit" else 4, role_id=33)
    before = await roles.get_role_thresholds(guild)
    with pytest.raises(roles.ThresholdConflictError, match="schedule changed"):
        await roles.link_reviewed_threshold(**preview)
    assert await roles.get_role_thresholds(guild) == before
    await roles.link_reviewed_threshold(**(await _review(guild)))


@pytest.mark.asyncio
async def test_competing_reviews_cannot_share_one_id(threshold_guild):
    guild = threshold_guild
    for name in ("Blue", "Green"):
        await roles.set_role_threshold(guild, name, 4, display_name="Original")
        await roles.set_role_xp_threshold(guild, name, 8, True)
    previews = [await _review(guild, role_name=name) for name in ("Blue", "Green")]
    results = await asyncio.gather(
        *(roles.link_reviewed_threshold(**preview) for preview in previews),
        return_exceptions=True,
    )
    assert results.count(None) == 1
    assert sum(isinstance(r, roles.ThresholdConflictError) for r in results) == 1
    rows = await roles.get_role_thresholds(guild)
    assert len(rows) == 2 and {row["role_id"] for row in rows} == {None, 11}


@pytest.mark.asyncio
async def test_link_racing_an_edit_never_attaches_a_changed_schedule(threshold_guild):
    guild = threshold_guild
    await roles.set_role_threshold(guild, "Blue", 4, display_name="Original")
    await roles.set_role_xp_threshold(guild, "Blue", 8, True)
    results = await asyncio.gather(
        roles.link_reviewed_threshold(**(await _review(guild))),
        roles.set_role_threshold(guild, "Blue", 7),
        return_exceptions=True,
    )
    assert results.count(None) == 1
    assert sum(isinstance(r, roles.ThresholdConflictError) for r in results) == 1
    (row,) = await roles.get_role_thresholds(guild)
    assert (row["role_id"], row["days_required"]) in {(11, 4), (None, 7)}
    assert row["level_required"] == 8 and row["xp_auto_assign"] is True


@pytest.mark.asyncio
async def test_time_clear_checks_reviewed_days_and_keeps_xp(threshold_guild):
    guild = threshold_guild
    await roles.set_role_threshold(guild, "Blue", 4, role_id=11)
    await roles.set_role_xp_threshold(guild, "Blue", 8, True, role_id=11)
    await roles.set_role_threshold(guild, "Blue", 7, role_id=11)
    (changed,) = await roles.get_role_thresholds(guild)
    with pytest.raises(roles.ThresholdConflictError):
        await roles.clear_role_time_threshold(guild, "Blue", role_id=11, expected_days=4)
    assert await roles.get_role_thresholds(guild) == [changed]
    await roles.clear_role_time_threshold(guild, "Blue", role_id=11, expected_days=7)
    assert await roles.get_role_thresholds(guild) == [dict(changed, days_required=0)]
    (xp,) = await roles.get_xp_threshold_roles(guild)
    assert xp["role_id"] == 11 and xp["level_required"] == 8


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


class _Intent(NamedTuple):
    request: UUID
    guild: int
    menu: int
    source: int
    original: int | None
    destination: int
    actor: int
    revision: str


async def _snapshot(conn, guild, menu):
    # All participating writers own the parent before touching options.
    # Take a fresh statement snapshot after waiting. Never wait for a child
    # here: a legacy standalone replacement could already hold that child.
    if not await conn.fetchval(
        "SELECT true FROM role_menus WHERE guild_id=$1 AND menu_id=$2 FOR UPDATE",
        guild, menu,
    ):
        return None
    return await conn.fetchrow(
        """SELECT channel_id, message_id,
                  jsonb_build_array(r.generation, to_jsonb(m),
                      (SELECT jsonb_agg(to_jsonb(o) ORDER BY o.position, o.role_id)
                       FROM role_menu_options o WHERE o.menu_id=m.menu_id))::text AS revision
             FROM role_menus m JOIN qa_role_revisions r USING (menu_id)
             WHERE m.guild_id=$1 AND m.menu_id=$2""",
        guild, menu,
    )


async def _preview(menu):
    async with pool.transaction() as conn:
        row = await _snapshot(conn, _TEST_GUILD, menu)
        return _Intent(
            uuid4(), _TEST_GUILD, menu, row["channel_id"], row["message_id"],
            124, 42, row["revision"],
        )


@pytest_asyncio.fixture
async def menu_revisions(postgres_pool):
    """Instrument only the disposable guild. No production migration.

    A sequence keeps a deleted and recreated key distinct. Never reset it
    on a restore. Gaps after cancellations are intentional. The parent
    serializes writes. A child-first legacy writer must fail on contention
    rather than wait behind a parent that might need its child lock.
    """
    await pool.execute(
        f"""
        CREATE SEQUENCE qa_role_generation AS bigint NO CYCLE;
        CREATE TABLE qa_role_revisions (
          menu_id bigint PRIMARY KEY REFERENCES role_menus(menu_id) ON DELETE CASCADE,
          generation bigint NOT NULL DEFAULT nextval('qa_role_generation')
        );
        CREATE FUNCTION qa_role_changed() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE target bigint;
        BEGIN
          IF TG_TABLE_NAME = 'role_menus' THEN
            IF TG_OP = 'INSERT' THEN
              INSERT INTO qa_role_revisions (menu_id) VALUES (NEW.menu_id);
              RETURN NULL;
            END IF;
            target := NEW.menu_id;
          ELSE
            IF TG_OP = 'UPDATE' AND NEW.menu_id <> OLD.menu_id THEN
              RAISE EXCEPTION 'Cannot move a choice between menus';
            END IF;
            target := CASE WHEN TG_OP = 'DELETE' THEN OLD.menu_id ELSE NEW.menu_id END;
            PERFORM 1 FROM role_menus WHERE menu_id=target AND guild_id={_TEST_GUILD}
              FOR UPDATE NOWAIT;
            IF NOT FOUND THEN
              IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
              RETURN NEW;
            END IF;
          END IF;
          UPDATE qa_role_revisions SET generation=nextval('qa_role_generation')
            WHERE menu_id=target;
          IF NOT FOUND THEN RAISE EXCEPTION 'Missing menu generation'; END IF;
          IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
          RETURN NEW;
        END; $$;
        CREATE TRIGGER qa_header AFTER INSERT OR UPDATE ON role_menus
          FOR EACH ROW WHEN (NEW.guild_id={_TEST_GUILD}) EXECUTE FUNCTION qa_role_changed();
        -- Fence even an empty-list replacement before the foreign key check
        -- can wait on a parent whose editor is inserting the very same key.
        CREATE TRIGGER qa_choices BEFORE INSERT OR UPDATE OR DELETE ON role_menu_options
          FOR EACH ROW EXECUTE FUNCTION qa_role_changed();
        """
    )
    try:
        yield
    finally:
        await pool.execute(
            """DROP TRIGGER qa_choices ON role_menu_options;
               DROP TRIGGER qa_header ON role_menus;
               DROP FUNCTION qa_role_changed();
               DROP TABLE qa_role_revisions;
               DROP SEQUENCE qa_role_generation"""
        )


@pytest_asyncio.fixture
async def publication(menu_revisions):
    """Test-only reservation shared by independent connections, no HTTP in a transaction."""
    table = "qa_publish_" + uuid4().hex
    await pool.execute(
        f"""CREATE TABLE {table} (
            request_id uuid PRIMARY KEY, guild_id bigint NOT NULL, menu_id bigint NOT NULL,
            source bigint NOT NULL, original bigint, destination bigint NOT NULL,
            actor bigint NOT NULL, revision text NOT NULL,
            dispatched boolean NOT NULL DEFAULT false, posted_id bigint UNIQUE);
            CREATE UNIQUE INDEX ON {table} (guild_id, menu_id) WHERE posted_id IS NULL"""
    )
    match = """request_id=$1 AND guild_id=$2 AND menu_id=$3 AND source=$4
               AND original IS NOT DISTINCT FROM $5 AND destination=$6
               AND actor=$7 AND revision=$8"""

    async def advance(intent, step, *, posted=None, interrupt=False):
        async with pool.transaction() as conn:
            if step == "receipt":
                return await conn.fetchval(
                    f"SELECT posted_id FROM {table} WHERE {match}", *intent
                )
            row = await _snapshot(conn, intent.guild, intent.menu)
            if row is None or tuple(row) != (intent.source, intent.original, intent.revision):
                return False
            if step == "reserve":
                won = await conn.fetchval(
                    f"""INSERT INTO {table}
                          (request_id,guild_id,menu_id,source,original,destination,actor,revision)
                        VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
                        ON CONFLICT DO NOTHING RETURNING true""",
                    *intent,
                )
            elif step == "dispatch":
                # In production the service must recheck fresh Discord access,
                # hierarchy and role identities before consuming this permit.
                won = await conn.fetchval(
                    f"""UPDATE {table} SET dispatched=true WHERE {match}
                        AND NOT dispatched AND posted_id IS NULL RETURNING true""",
                    *intent,
                )
            else:
                assert step == "link"
                if not isinstance(posted, int) or isinstance(posted, bool):
                    return False
                if posted <= 0 or posted == intent.original:
                    return False
                won = await conn.fetchval(
                    f"""UPDATE {table} SET posted_id=$9 WHERE {match}
                        AND dispatched AND posted_id IS NULL RETURNING true""",
                    *intent, posted,
                )
                if won:
                    linked = await conn.fetchval(
                        """UPDATE role_menus SET channel_id=$5, message_id=$6
                           WHERE guild_id=$1 AND menu_id=$2 AND channel_id=$3
                             AND message_id IS NOT DISTINCT FROM $4 RETURNING true""",
                        intent.guild, intent.menu, intent.source, intent.original,
                        intent.destination, posted,
                    )
                    assert linked  # roll back both writes on a missing target
            if interrupt:
                raise asyncio.CancelledError
        return bool(won)

    try:
        yield advance
    finally:
        await pool.execute(f"DROP TABLE {table}")


@pytest.mark.asyncio
@pytest.mark.parametrize("original", [None, 10])
async def test_repost_survives_worker_loss_before_link(publication, original):
    menu = await _new_menu()
    await menus.replace_options(menu, [(51, None, "Blue")])
    if original:
        await _initial_link(menu, original)
    requests = [await _preview(menu), await _preview(menu)]
    results = await asyncio.gather(*(publication(r, "reserve") for r in requests))
    assert sorted(results) == [False, True]
    winner = requests[results.index(True)]
    loser = requests[results.index(False)]
    assert not await publication(winner, "link", posted=11)
    assert not await publication(loser, "dispatch")
    for changed in (
        winner._replace(actor=43), winner._replace(destination=125),
        winner._replace(guild=_TEST_GUILD + 1), winner._replace(menu=menu + 1),
        winner._replace(source=125), winner._replace(original=9),
        winner._replace(revision="different"),
    ):
        assert not await publication(changed, "dispatch")
    with pytest.raises(asyncio.CancelledError):
        await publication(winner, "dispatch", interrupt=True)
    permits = await asyncio.gather(*(publication(winner, "dispatch") for _ in range(2)))
    assert sorted(permits) == [False, True]

    # Discord accepted message 11 and the worker disappeared. No resend.
    assert not await publication(winner, "reserve")
    assert not await publication(await _preview(menu), "reserve")
    assert not await publication(winner, "dispatch")
    assert not await publication(loser, "link", posted=11)
    assert not await publication(winner._replace(actor=43), "link", posted=11)
    with pytest.raises(asyncio.CancelledError):
        await publication(winner, "link", posted=11, interrupt=True)
    assert (await menus.get_menu(menu))["message_id"] == original
    assert await publication(winner, "receipt") is None
    assert not await publication(await _preview(menu), "reserve")

    # Trusted reconciliation verified the exact accepted post. Lose the
    # acknowledgement AFTER commit. Recover by reading the immutable receipt.
    await publication(winner, "link", posted=11)
    assert await publication(winner, "receipt") == 11
    assert await publication(winner._replace(actor=43), "receipt") is None
    current = await menus.get_menu(menu)
    assert (current["channel_id"], current["message_id"]) == (124, 11)
    assert not await publication(winner, "link", posted=12)
    assert not await publication(loser, "reserve")
    fresh = await _preview(menu)
    assert not await publication(fresh._replace(request=winner.request), "reserve")
    assert await publication(fresh, "reserve")
    assert await publication(fresh, "dispatch")
    await menus.set_menu_location(
        menu, 124, 12, guild_id=_TEST_GUILD, expected_channel_id=124, expected_message_id=11
    )
    refreshed = await _preview(menu)
    assert not await publication(fresh, "link", posted=13)
    assert not await publication(refreshed._replace(request=fresh.request), "link", posted=13)
    assert not await publication(refreshed, "reserve")
    assert (await menus.get_menu(menu))["message_id"] == 12


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["header", "options", "restore", "detach", "delete"])
@pytest.mark.parametrize("sent", [False, True])
async def test_changed_menu_blocks_dispatch_and_settlement(publication, change, sent):
    menu = await _new_menu()
    await menus.replace_options(menu, [(51, None, "Blue")])
    await _initial_link(menu, 10)
    intent = await _preview(menu)
    assert await publication(intent, "reserve")
    if sent:
        assert await publication(intent, "dispatch")
    if change == "header":
        await pool.execute("UPDATE role_menus SET title='New' WHERE menu_id=$1", (menu,))
    elif change == "options":
        await menus.replace_options(menu, [(52, None, "Blue")])
    elif change == "restore":
        await menus.remove_option(menu, 51)
        await menus.add_option(menu, 51, label="Blue")
    elif change == "detach":
        assert await menus.clear_deleted_menu_posts(_TEST_GUILD, 123, [10]) == 1
    else:
        await menus.delete_menu(menu)
    before = await menus.get_menu(menu)
    step = "link" if sent else "dispatch"
    assert not await publication(intent, step, posted=11)
    if before:
        refreshed = await _preview(menu)
        assert not await publication(refreshed._replace(request=intent.request), step, posted=11)
        assert not await publication(refreshed, "reserve")
    assert await publication(intent, "receipt") is None
    assert await menus.get_menu(menu) == before


@pytest.mark.asyncio
async def test_generation_distinguishes_undo_even_inside_one_transaction(publication):
    menu = await _new_menu()
    await menus.replace_options(menu, [(51, None, "Blue")])
    intent = await _preview(menu)
    assert await publication(intent, "reserve")
    async with pool.transaction() as conn:
        original = await _snapshot(conn, _TEST_GUILD, menu)
        await conn.execute("UPDATE role_menus SET title='B' WHERE menu_id=$1", menu)
        await conn.execute("UPDATE role_menus SET title='A' WHERE menu_id=$1", menu)
        first = await _snapshot(conn, _TEST_GUILD, menu)
        await conn.execute("UPDATE role_menus SET title='C' WHERE menu_id=$1", menu)
        await conn.execute("UPDATE role_menus SET title='A' WHERE menu_id=$1", menu)
        second = await _snapshot(conn, _TEST_GUILD, menu)
        await menus.replace_options(menu, [(51, None, "Blue")], conn=conn)
        third = await _snapshot(conn, _TEST_GUILD, menu)
        await menus.replace_options(menu, [(51, None, "Blue")], conn=conn)
        fourth = await _snapshot(conn, _TEST_GUILD, menu)
        assert len({r["revision"] for r in (original, first, second, third, fourth)}) == 5
    assert not await publication(intent, "dispatch")
    assert not await publication(await _preview(menu), "reserve")


@pytest.mark.asyncio
@pytest.mark.parametrize("populated", [False, True])
async def test_standalone_option_writer_cannot_invert_parent_lock(publication, populated):
    import asyncpg

    menu = await _new_menu()
    if populated:
        await menus.replace_options(menu, [(51, None, "Blue")])
    intent = await _preview(menu)
    async with pool.transaction() as owner:
        await _snapshot(owner, _TEST_GUILD, menu)
        async with pool.transaction() as writer:
            assert owner.get_server_pid() != writer.get_server_pid()
            await writer.execute("SET LOCAL statement_timeout = '3s'")
            with pytest.raises(asyncpg.LockNotAvailableError):
                async with writer.transaction():
                    await menus.replace_options(menu, [(52, None, "Red")], conn=writer)
        assert (await _snapshot(owner, _TEST_GUILD, menu))["revision"] == intent.revision
    # Parent-first retry after contention succeeds, invalidating the old preview.
    async with pool.transaction() as writer:
        await _snapshot(writer, _TEST_GUILD, menu)
        await menus.replace_options(menu, [(52, None, "Red")], conn=writer)
    assert not await publication(intent, "reserve")
    assert await publication(await _preview(menu), "reserve")


@pytest.mark.asyncio
async def test_missing_revision_and_invalid_receipts_never_authorize_a_link(publication):
    menu = await _new_menu()
    intent = await _preview(menu)
    assert await publication(intent, "reserve")
    assert await publication(intent, "dispatch")
    for invalid in (None, False, 0, -1):
        assert not await publication(intent, "link", posted=invalid)
    await pool.execute("DELETE FROM qa_role_revisions WHERE menu_id=$1", (menu,))
    assert not await publication(intent, "link", posted=11)
    assert await publication(intent, "receipt") is None
    assert (await menus.get_menu(menu))["message_id"] is None


class _Draft(NamedTuple):
    guild: int
    draft: UUID
    revision: int
    actor: int
    destination: int
    choices: tuple[UUID, ...]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "fault", ["none", "blocked", "lost_pending", "lost_id", "changed_id", "lost_receipt"]
)
async def test_reserve_draft_before_creating_any_roles(postgres_pool, fault):
    """No menu row exists yet. The two editors must share a saved draft identity."""
    table = "qa_draft_" + uuid4().hex
    # The editor owns the revision. Every change, even an undo, advances it.
    # The choice tokens identify the ordered subset that needs role creation.
    preview = _Draft(_TEST_GUILD, uuid4(), 1, 42, 123, (uuid4(), uuid4()))
    await pool.execute(
        f"""CREATE TABLE {table} (
            guild_id bigint NOT NULL, draft uuid NOT NULL, revision bigint NOT NULL,
            actor bigint NOT NULL, destination bigint NOT NULL, choices uuid[] NOT NULL,
            request uuid UNIQUE, pending uuid, created bigint[] NOT NULL DEFAULT '{{}}',
            blocked boolean NOT NULL DEFAULT false, PRIMARY KEY (guild_id,draft),
            CHECK (cardinality(choices) BETWEEN 1 AND 25),
            CHECK (array_position(created, NULL) IS NULL),
            CHECK (cardinality(created) <= cardinality(choices)));
            CREATE TABLE {table}_permits (
                request uuid NOT NULL REFERENCES {table}(request),
                position int NOT NULL CHECK (position BETWEEN 1 AND 25),
                choice uuid NOT NULL, role_id bigint UNIQUE CHECK (role_id > 0),
                PRIMARY KEY (request, position), UNIQUE (request, choice))"""
    )
    scope = """guild_id=$1 AND draft=$2 AND revision=$3 AND actor=$4
               AND destination=$5 AND choices=$6"""

    async def claim(editor, request):
        if request is None or not editor.choices or None in editor.choices:
            return False
        if len(set(editor.choices)) != len(editor.choices):
            return False
        async with pool.transaction() as conn:
            won = await conn.fetchval(
                f"""UPDATE {table} SET request=$7
                    WHERE {scope} AND request IS NULL AND NOT blocked RETURNING true""",
                *editor, request,
            )
        return bool(won)

    async def checked(conn, editor, request):
        # The editor projection alone cannot distinguish a lost pending
        # flag from a fresh choice, or a truncated list from earlier progress.
        row = await conn.fetchrow(
            f"""SELECT pending, created, blocked FROM {table}
                WHERE {scope} AND request=$7 FOR UPDATE""", *editor, request
        )
        if row is None:
            return None
        permits = await conn.fetch(
            f"""SELECT position, choice, role_id FROM {table}_permits
                WHERE request=$1 ORDER BY position FOR UPDATE""", request
        )
        pending, created = row["pending"], row["created"]
        position = len(created) + 1
        expected = [(i, editor.choices[i - 1], role) for i, role in enumerate(created, 1)]
        if pending is not None:
            if position > len(editor.choices) or pending != editor.choices[position - 1]:
                return None
            expected.append((position, pending, None))
        if [tuple(r) for r in permits] != expected:
            return None
        return pending, created, row["blocked"]

    async def advance(editor, request, choice, *, verified_id=None, interrupt=False):
        # A caller must check fresh permissions before consuming each permit.
        # Only an exact Discord receipt or verified operator decision can settle it.
        async with pool.transaction() as conn:
            state = await checked(conn, editor, request)
            if state is None:
                return False
            pending, created, blocked = state
            if blocked:
                return False
            position = len(created) + 1
            if position > len(editor.choices) or editor.choices[position - 1] != choice:
                return False
            if verified_id is None:
                if pending is not None:
                    return False
                await conn.execute(
                    f"INSERT INTO {table}_permits VALUES ($1,$2,$3,NULL)",
                    request, position, choice,
                )
                await conn.execute(f"UPDATE {table} SET pending=$2 WHERE request=$1", request, choice)
            else:
                if (pending is None or not isinstance(verified_id, int)
                        or isinstance(verified_id, bool) or not 0 < verified_id < 2**63):
                    return False
                if verified_id in created:
                    return False
                # A role cannot settle another draft. Keep the pending permit
                # on collision, including two confirmations racing for one ID.
                import asyncpg

                try:
                    async with conn.transaction():
                        await conn.execute(
                            f"""UPDATE {table}_permits SET role_id=$3
                                WHERE request=$1 AND position=$2""",
                            request, position, verified_id,
                        )
                except asyncpg.UniqueViolationError:
                    return False
                await conn.execute(
                    f"""UPDATE {table} SET pending=NULL, created=array_append(created,$2::bigint)
                        WHERE request=$1""", request, verified_id,
                )
            if interrupt:
                raise asyncio.CancelledError
        return True

    async def receipt():
        async with pool.transaction() as conn:
            state = await checked(conn, preview, request)
            return (request, *state[:2]) if state is not None else None

    try:
        await pool.execute(
            f"INSERT INTO {table} VALUES ($1,$2,$3,$4,$5,$6)", tuple(preview)
        )
        first, second = preview.choices
        role = 9000000000000000051
        assert not await claim(preview, None)
        duplicate = preview._replace(draft=uuid4(), choices=(first, first))
        await pool.execute(
            f"INSERT INTO {table} VALUES ($1,$2,$3,$4,$5,$6)", tuple(duplicate)
        )
        assert not await claim(duplicate, uuid4())
        changed = [
            preview._replace(guild=1), preview._replace(draft=uuid4()),
            preview._replace(revision=2), preview._replace(actor=43),
            preview._replace(destination=124), preview._replace(choices=(second, first)),
        ]
        for editor in changed:
            assert not await claim(editor, uuid4())
        requests = [uuid4(), uuid4()]
        wins = await asyncio.gather(*(claim(preview, r) for r in requests))
        assert sorted(wins) == [False, True]
        request = requests[wins.index(True)]
        # Every editor must freeze this generation until reconciliation.
        assert not await pool.fetchone(
            f"""UPDATE {table} SET revision=revision+1 WHERE guild_id=$1 AND draft=$2
                AND request IS NULL RETURNING true""", (preview.guild, preview.draft)
        )
        assert not await advance(preview, requests[wins.index(False)], first)
        assert not await advance(preview, request, second)
        for editor in changed:
            assert not await advance(editor, request, first)
        with pytest.raises(asyncio.CancelledError):
            await advance(preview, request, first, interrupt=True)
        permits = await asyncio.gather(*(advance(preview, request, first) for _ in range(2)))
        assert sorted(permits) == [False, True]
        # Role creation succeeded, then the worker lost the response. A fresh
        # connection can inspect the pending choice but cannot create or skip it.
        assert await receipt() == (request, first, [])
        assert not await claim(preview, request)
        assert not await claim(preview, uuid4())
        assert not await advance(preview, request, first)
        assert not await advance(preview, request, second)
        assert not await advance(preview, request, second, verified_id=role)
        for invalid in (True, 0, -1, 2**63, "namesake"):
            assert not await advance(preview, request, first, verified_id=invalid)
        if fault == "lost_pending":
            await pool.execute(f"UPDATE {table} SET pending=NULL WHERE request=$1", (request,))
            assert await receipt() is None
            assert not await advance(preview, request, first)
            assert not await advance(preview, request, first, verified_id=role)
            return
        with pytest.raises(asyncio.CancelledError):
            await advance(preview, request, first, verified_id=role, interrupt=True)
        assert await receipt() == (request, first, [])
        # Race an exact reconciliation and the original worker, then lose
        # both acknowledgements. Recover the ID without making another role.
        settled = await asyncio.gather(*(
            advance(preview, request, first, verified_id=role) for _ in range(2)
        ))
        assert sorted(settled) == [False, True]
        assert await receipt() == (request, None, [role])
        if fault in ("lost_id", "changed_id", "lost_receipt"):
            if fault == "lost_receipt":
                await pool.execute(f"DELETE FROM {table}_permits WHERE request=$1", (request,))
            else:
                damaged = [] if fault == "lost_id" else [role + 9]
                await pool.execute(
                    f"UPDATE {table} SET created=$2 WHERE request=$1", (request, damaged)
                )
            assert await receipt() is None
            assert not await advance(preview, request, first)
            assert not await advance(preview, request, second)
            return
        assert not await advance(preview, request, first, verified_id=role + 1)
        assert not await advance(preview, request, first)
        assert await advance(preview, request, second)
        assert not await advance(preview, request, second, verified_id=role)
        if fault == "blocked":
            # Staff intervention freezes the record for manual review.
            await pool.execute(f"UPDATE {table} SET blocked=true WHERE request=$1", (request,))
            assert not await advance(preview, request, second, verified_id=role + 1)
            assert await receipt() == (request, second, [role])
        else:
            assert await advance(preview, request, second, verified_id=role + 1)
            assert await receipt() == (request, None, [role, role + 1])
            assert not await advance(preview, request, second)
            assert not await claim(preview, uuid4())
            other = preview._replace(draft=uuid4(), choices=(uuid4(),))
            await pool.execute(f"INSERT INTO {table} VALUES ($1,$2,$3,$4,$5,$6)", tuple(other))
            new_request = uuid4()
            assert await claim(other, new_request)
            assert await advance(other, new_request, other.choices[0])
            assert not await advance(other, new_request, other.choices[0], verified_id=role)
            assert not await advance(other, new_request, other.choices[0])
    finally:
        await pool.execute(f"DROP TABLE {table}_permits; DROP TABLE {table}")


# QA43. Use the same real PostgreSQL job as the menu and timer lifecycle tests.
@pytest_asyncio.fixture
async def held_timer(postgres_pool, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from unittest.mock import AsyncMock

    from services import timer_review
    from utils.db import role_grants

    async def clear():
        await role_grants.delete_for_guild(_TEST_GUILD)
        await pool.execute(
            "DELETE FROM mod_logs WHERE guild_id=$1 AND action='retire_interrupted_timer'",
            (_TEST_GUILD,),
        )

    await clear()
    monkeypatch.setattr(timer_review, "emit_audit_action", AsyncMock(return_value=True))
    now = datetime.now(tz=timezone.utc)
    created = now - timedelta(hours=2)
    due = now - timedelta(hours=1)
    try:
        for role in (41, 42, 43):
            await role_grants.grant(
                _TEST_GUILD, 31, role, due, granted_by=55, observed_at=created
            )
        rows = await role_grants.list_expired(_TEST_GUILD, now)
        for row in rows:
            if row["role_id"] != 43:
                assert await role_grants.begin_expiry(
                    _TEST_GUILD, row["grant_id"], 31, row["role_id"], created, due
                )
        first, second = await timer_review.list_interrupted(_TEST_GUILD)
        assert [first["role_id"], second["role_id"]] == [41, 42]
        assert await timer_review.list_interrupted(
            _TEST_GUILD, after=first["grant_id"], limit=1
        ) == [second]
        assert not await timer_review.list_interrupted(_TEST_GUILD - 1)
        yield first
    finally:
        await clear()


async def _close_timer(row, actor=81, check=_authorized):
    from time import monotonic

    from services import timer_review

    return await timer_review.resolve_interrupted(
        row, actor_id=actor, guild_id=_TEST_GUILD, deadline=monotonic() + 120,
        recheck=check,
    )


async def _timer_history():
    from utils.db import moderation

    return await moderation.get_mod_logs(41, _TEST_GUILD)


@pytest.mark.asyncio
async def test_competing_timer_review_transactions(held_timer):
    from utils.db import role_grants

    results = await asyncio.gather(*(
        role_grants.retire_interrupted(held_timer, actor, _authorized)
        for actor in (81, 82)
    ))
    assert sorted(results) == [False, True]
    receipt, = await _timer_history()
    assert receipt["moderator_id"] == 81 + results.index(True)
    assert receipt["action"] == "retire_interrupted_timer"
    assert f"#{held_timer['grant_id']}" in receipt["reason"]
    assert await role_grants.timed_roles(_TEST_GUILD) == {(31, 42), (31, 43)}


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["deny", "cancel", "audit", "rewrite", "scope", "cutover"])
async def test_timer_review_rolls_back(held_timer, failure, monkeypatch):
    from services import timer_review
    from utils.db import moderation, role_grants

    async def fail(*args, **kwargs):
        raise RuntimeError("audit failure")

    async def validate():
        if failure == "deny":
            raise PermissionError
        if failure == "cancel":
            raise asyncio.CancelledError
        if failure == "cutover":
            monkeypatch.setattr(timer_review, "legacy_blocked", lambda g: True)

    row = dict(held_timer)
    error = timer_review.StaleTimerError
    if failure == "audit":
        monkeypatch.setattr(moderation, "log_mod_action", fail)
        error = RuntimeError
    elif failure == "deny":
        error = PermissionError
    elif failure == "cancel":
        error = asyncio.CancelledError
    elif failure == "rewrite":
        await pool.execute(
            "UPDATE role_grants SET granted_by=granted_by WHERE grant_id=$1",
            (row["grant_id"],),
        )
    elif failure == "scope":
        row["guild_id"] -= 1
    with pytest.raises(error):
        await _close_timer(row, check=validate)
    assert not await _timer_history()
    assert (await role_grants.list_interrupted(_TEST_GUILD, 0, 1))[0]["role_id"] == 41
    timer_review.emit_audit_action.assert_not_awaited()


@pytest.mark.asyncio
async def test_lost_timer_receipt_cannot_close_replacement(held_timer):
    from services import timer_review
    from utils.db import role_grants

    timer_review.emit_audit_action.side_effect = OSError("dropped")
    assert await _close_timer(held_timer) is False
    await role_grants.grant(
        _TEST_GUILD, 31, 41, held_timer["expires_at"], observed_at=held_timer["created_at"]
    )
    with pytest.raises(timer_review.StaleTimerError):
        await _close_timer(held_timer)
    assert (31, 41) in await role_grants.timed_roles(_TEST_GUILD)
    assert len(await _timer_history()) == 1
    timer_review.emit_audit_action.assert_awaited_once()


@pytest.mark.asyncio
async def test_lost_timer_commit_acknowledgement(held_timer, monkeypatch):
    from contextlib import asynccontextmanager

    from services import timer_review

    original = pool.transaction

    @asynccontextmanager
    async def lost():
        async with original() as conn:
            yield conn
        raise OSError("lost commit response")

    with monkeypatch.context() as patch:
        patch.setattr(pool, "transaction", lost)
        with pytest.raises(OSError):
            await _close_timer(held_timer)
    with pytest.raises(timer_review.StaleTimerError):
        await _close_timer(held_timer)
    assert len(await _timer_history()) == 1
    timer_review.emit_audit_action.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("delay", [8, 120])
async def test_slow_timer_review_cannot_commit(held_timer, monkeypatch, delay):
    from services import timer_review
    from utils.db import role_grants

    clock = [0]
    monkeypatch.setattr(timer_review, "monotonic", lambda: clock[0])

    async def delayed():
        clock[0] += delay

    with pytest.raises(timer_review.StaleTimerError):
        await timer_review.resolve_interrupted(
            held_timer, guild_id=_TEST_GUILD, actor_id=81, deadline=120, recheck=delayed
        )
    assert not await _timer_history()
    assert (31, 41) in await role_grants.timed_roles(_TEST_GUILD)
    timer_review.emit_audit_action.assert_not_awaited()


@pytest.mark.asyncio
async def test_supersession_cannot_erase_review_evidence(held_timer):
    from utils.db import role_grants

    for rid in (41, 43):
        await role_grants.remove(_TEST_GUILD, 31, rid)
    assert (await role_grants.list_interrupted(_TEST_GUILD, 0, 1)) == [held_timer]
    assert await role_grants.timed_roles(_TEST_GUILD, 31) == {(31, 41), (31, 42)}
    assert await _close_timer(held_timer)


@pytest.mark.asyncio
async def test_shared_choices_require_published_sources_or_linked_rules(threshold_guild):
    guild = threshold_guild
    first, second = await _new_menu(), await _new_menu()
    await menus.replace_options(first, [(n, None, None) for n in (41, 42, 43, 44)])
    await menus.replace_options(second, [(41, None, None)])
    await _initial_link(first, 801)
    await roles.set_role_threshold(guild, "Reward", 2, role_id=43)
    await roles.set_role_threshold(guild, "44", 2)
    assert await menus.shared_choice_ids(guild) == {43}
    await _initial_link(second, 802)
    bindings = [("a", 42), ("b", 50), ("c", 50)]
    try:
        for emoji, role_id in bindings:
            await roles.add_reaction_role(guild, 803, emoji, role_id)
        assert await menus.shared_choice_ids(guild) == {41, 42, 43, 50}
        await menus.replace_options(second, [(51, None, None)])
        assert await menus.shared_choice_ids(guild) == {42, 43, 50}
    finally:
        for emoji, role_id in bindings:
            await roles.remove_reaction_role(guild, 803, emoji, role_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("binding", ["menu", "reaction"])
@pytest.mark.parametrize("clear", ["time", "xp", "full"])
async def test_last_rule_stays_until_member_choice_is_retired(threshold_guild, binding, clear):
    guild = threshold_guild
    menu = await _new_menu()
    await menus.replace_options(menu, [(43, None, None)])
    if binding == "menu":
        await _initial_link(menu, 801)
    else:
        await roles.add_reaction_role(guild, 803, "a", 43)
    try:
        await roles.set_role_threshold(guild, "Reward", 2, role_id=43)
        await roles.set_role_xp_threshold(guild, "Reward", 4, True, role_id=43)
        if clear == "xp":
            await roles.clear_role_time_threshold(guild, "Reward", role_id=43)
            remove = roles.clear_role_xp_threshold
        elif clear == "time":
            await roles.clear_role_xp_threshold(guild, "Reward", role_id=43)
            remove = roles.clear_role_time_threshold
        else:
            remove = roles.remove_role_threshold
        before = await roles.get_role_thresholds(guild)
        with pytest.raises(roles.ThresholdConflictError, match="earned role"):
            await remove(guild, "Reward", role_id=43)
        assert before and await roles.get_role_thresholds(guild) == before
        assert 43 in await menus.shared_choice_ids(guild)
    finally:
        if binding == "menu":
            await menus.replace_options(menu, [(44, None, None)])
        else:
            await roles.remove_reaction_role(guild, 803, "a", 43)
    await remove(guild, "Reward", role_id=43)
    assert not await roles.get_role_thresholds(guild)
