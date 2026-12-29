"""R6 regression test: restore_anchors must be a no-op on second call.

on_ready fires on every Discord gateway reconnect.  Without an
idempotency guard, restore_anchors would call bot.add_view() for every
anchor on each reconnect, registering duplicate view instances bound to
the same message id.  discord.py would then dispatch the same
interaction to every duplicate.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from core.runtime import message_anchor_manager


@pytest.fixture(autouse=True)
def _reset_state():
    message_anchor_manager.reset_restoration_state()
    yield
    message_anchor_manager.reset_restoration_state()


@pytest.mark.asyncio
async def test_first_call_runs_restoration():
    anchors = [
        {
            "anchor_id": "a1",
            "subsystem": "role",
            "message_id": 100,
            "user_id": 1,
            "guild_id": 2,
            "channel_id": 3,
        },
    ]
    bot = MagicMock()
    bot.add_view = MagicMock()
    with (
        patch(
            "core.runtime.message_anchor_manager.db.get_all_active_panel_anchors",
            new_callable=AsyncMock,
            return_value=anchors,
        ),
        patch(
            "core.runtime.persistent_views.get_view_class",
            return_value=MagicMock(return_value=MagicMock()),
        ),
        patch("core.runtime.message_anchor_manager.metrics.anchor_restore_total"),
    ):
        await message_anchor_manager.restore_anchors(bot)
        bot.add_view.assert_called_once()


@pytest.mark.asyncio
async def test_second_call_is_noop():
    anchors = [
        {
            "anchor_id": "a1",
            "subsystem": "role",
            "message_id": 100,
            "user_id": 1,
            "guild_id": 2,
            "channel_id": 3,
        },
    ]
    bot = MagicMock()
    bot.add_view = MagicMock()
    with (
        patch(
            "core.runtime.message_anchor_manager.db.get_all_active_panel_anchors",
            new_callable=AsyncMock,
            return_value=anchors,
        ),
        patch(
            "core.runtime.persistent_views.get_view_class",
            return_value=MagicMock(return_value=MagicMock()),
        ),
        patch("core.runtime.message_anchor_manager.metrics.anchor_restore_total"),
    ):
        await message_anchor_manager.restore_anchors(bot)
        await message_anchor_manager.restore_anchors(bot)
        await message_anchor_manager.restore_anchors(bot)
        # Three reconnects, exactly ONE add_view call — duplicates blocked.
        bot.add_view.assert_called_once()


@pytest.mark.asyncio
async def test_help_anchors_are_skipped_and_marked_stale():
    """Help is invoke-and-see — never restore the help panel at startup.

    A restored help view would be a stale snapshot rather than the user's
    current access.  restore_anchors must mark help anchors stale and never
    call bot.add_view for them, so the next !help creates a clean panel via
    panel_manager.
    """
    anchors = [
        {
            "anchor_id": "help-anchor-1",
            "subsystem": "help",
            "message_id": 100,
            "user_id": 1,
            "guild_id": 2,
            "channel_id": 3,
        },
        {
            "anchor_id": "role-anchor-1",
            "subsystem": "role",
            "message_id": 200,
            "user_id": 1,
            "guild_id": 2,
            "channel_id": 3,
        },
    ]
    bot = MagicMock()
    bot.add_view = MagicMock()
    with (
        patch(
            "core.runtime.message_anchor_manager.db.get_all_active_panel_anchors",
            new_callable=AsyncMock,
            return_value=anchors,
        ),
        patch(
            "core.runtime.persistent_views.get_view_class",
            return_value=MagicMock(return_value=MagicMock()),
        ),
        patch("core.runtime.message_anchor_manager.metrics.anchor_restore_total"),
        patch(
            "core.runtime.message_anchor_manager.mark_stale",
            new_callable=AsyncMock,
        ) as mark_stale,
    ):
        await message_anchor_manager.restore_anchors(bot)
        # Help anchor was marked stale; only the role anchor was restored.
        mark_stale.assert_any_await("help-anchor-1")
        bot.add_view.assert_called_once()
    stats = message_anchor_manager.last_restore_stats()
    assert stats["restored"] == 1
    assert stats["stale"] == 1


@pytest.mark.asyncio
async def test_reset_allows_re_restore():
    anchors = [
        {
            "anchor_id": "a1",
            "subsystem": "role",
            "message_id": 100,
            "user_id": 1,
            "guild_id": 2,
            "channel_id": 3,
        },
    ]
    bot = MagicMock()
    bot.add_view = MagicMock()
    with (
        patch(
            "core.runtime.message_anchor_manager.db.get_all_active_panel_anchors",
            new_callable=AsyncMock,
            return_value=anchors,
        ),
        patch(
            "core.runtime.persistent_views.get_view_class",
            return_value=MagicMock(return_value=MagicMock()),
        ),
        patch("core.runtime.message_anchor_manager.metrics.anchor_restore_total"),
    ):
        await message_anchor_manager.restore_anchors(bot)
        message_anchor_manager.reset_restoration_state()
        await message_anchor_manager.restore_anchors(bot)
        assert bot.add_view.call_count == 2


async def test_failed_inventory_read_recovers_without_blocking_startup(monkeypatch):
    bot = MagicMock()
    row = dict(anchor_id="a", subsystem="role", message_id=100)
    read = AsyncMock(side_effect=[ConnectionError, ConnectionError, [row]])
    monkeypatch.setattr(message_anchor_manager.db, "get_all_active_panel_anchors", read)
    monkeypatch.setattr("core.runtime.persistent_views.get_view_class", MagicMock())
    await message_anchor_manager.restore_anchors(bot)
    bot.add_view.assert_not_called()
    await message_anchor_manager.restore_anchors(bot)
    bot.add_view.assert_called_once()
    assert read.await_count == 3


async def test_partial_restore_resumes_only_original_pending_views(monkeypatch):
    import asyncio

    bot = MagicMock()
    rows = [dict(anchor_id=str(n), subsystem="role", message_id=n) for n in range(3)]
    rows[1]["subsystem"] = "help"
    read = AsyncMock(return_value=rows)
    monkeypatch.setattr(message_anchor_manager.db, "get_all_active_panel_anchors", read)
    monkeypatch.setattr("core.runtime.persistent_views.get_view_class", MagicMock())
    started, release = asyncio.Event(), asyncio.Event()

    async def unavailable(*args):
        started.set()
        await release.wait()
        raise ConnectionError

    monkeypatch.setattr(message_anchor_manager, "mark_stale", unavailable)
    restore = message_anchor_manager.restore_anchors
    running = asyncio.create_task(restore(bot))
    await asyncio.wait_for(started.wait(), 2)
    await restore(bot)
    assert read.await_count == 1
    release.set()
    await running
    assert [c.kwargs["message_id"] for c in bot.add_view.call_args_list] == [0, 2]
    rows.append(dict(anchor_id="new", subsystem="role", message_id=3))
    mark = AsyncMock()
    monkeypatch.setattr(message_anchor_manager, "mark_stale", mark)
    await restore(bot)
    await restore(bot)
    mark.assert_awaited_once_with("1")
    assert read.await_count == 2
    assert bot.add_view.call_count == 2


async def test_cancelled_restore_and_late_cog_do_not_duplicate_views(monkeypatch):
    import asyncio

    bot = MagicMock()
    rows = [dict(anchor_id=str(n), subsystem="role", message_id=n) for n in (1, 2, 3)]
    rows[2]["subsystem"] = "help"
    read = AsyncMock(return_value=rows)
    monkeypatch.setattr(message_anchor_manager.db, "get_all_active_panel_anchors", read)
    monkeypatch.setattr(
        "core.runtime.persistent_views.get_view_class",
        MagicMock(side_effect=[MagicMock(), None, MagicMock()]),
    )
    mark = AsyncMock(side_effect=[asyncio.CancelledError, None])
    monkeypatch.setattr(message_anchor_manager, "mark_stale", mark)
    with pytest.raises(asyncio.CancelledError):
        await message_anchor_manager.restore_anchors(bot)
    await message_anchor_manager.restore_anchors(bot)
    await message_anchor_manager.restore_anchors(bot)
    assert [c.kwargs["message_id"] for c in bot.add_view.call_args_list] == [1, 2]
    assert read.await_count == 2
