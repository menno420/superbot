"""Uwulock's off switch — turning it off must stop the locks already running.

ChatGPT's third live test (2026-12-21) turned uwulock off while a server lock
was active: the lock stayed listed. The message stage never read the setting,
so every locked member kept being rewritten. Off now means off at once (the
stage), and the running locks end with their recap (the cog) however the
setting was written.
"""

from __future__ import annotations

import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import discord
import pytest
import pytest_asyncio

from cogs.uwulock.schemas import UWULOCK_SETTINGS
from cogs.uwulock.stage import UwulockStage
from cogs.uwulock_cog import UwulockCog
from core.events import bus
from core.runtime import tasks
from services import uwulock_service
from services.settings_mutation import EVT_SETTINGS_CHANGED
from services.uwulock_config import UwulockPolicy
from tests.unit.cogs.test_uwulock import _ctx, _message, _row

# ruff: noqa: S101

SERVER = uwulock_service.SERVER_USER_ID
CHANGED = {
    "mutation_id": "m",
    "settings_key": "uwulock_enabled",
    "old_value_raw": "true",
    "new_value_raw": "false",
    "occurred_at": "now",
}


@pytest.fixture(autouse=True)
def _clean_state():
    uwulock_service._reset_for_tests()
    yield
    uwulock_service._reset_for_tests()


def _index(**over):
    lock = uwulock_service.UwuLock.from_row(_row(**over))
    uwulock_service._active[(lock.guild_id, lock.user_id)] = lock
    return lock


def _policy(*off: int):
    """``is_enabled`` that is off in the given guilds only."""
    return AsyncMock(side_effect=lambda guild_id: guild_id not in off)


class _FakeDb:
    """``utils.db.uwulock`` over the in-memory rows the test indexed."""

    def __init__(self) -> None:
        self.rows = {
            key: _row(
                guild_id=lock.guild_id,
                user_id=lock.user_id,
                channel_id=lock.channel_id,
                message_count=3,
                top_line="hewwo @everyone",
            )
            for key, lock in uwulock_service._active.items()
        }

    async def delete_all(self, guild_id):
        gone = [key for key in self.rows if key[0] == guild_id]
        return [self.rows.pop(key) for key in gone]


@pytest.fixture
def rig():
    """A loaded cog with two locks in guild 1 and one in guild 2."""
    _index(user_id=2)
    _index(user_id=SERVER, channel_id=5)
    _index(guild_id=2, user_id=7, channel_id=6)
    channels = {}
    for channel_id in (4, 5, 6):
        channel = MagicMock(spec=discord.TextChannel)
        channel.send = AsyncMock()
        channels[channel_id] = channel
    bot = MagicMock()
    bot.get_channel = channels.get
    bot.get_guild = lambda guild_id: SimpleNamespace(id=guild_id)
    cog = UwulockCog(bot)
    audit = AsyncMock()
    with (
        patch.object(uwulock_service, "db", _FakeDb()),
        patch.object(uwulock_service, "bus", MagicMock(emit=AsyncMock())) as events,
        patch("services.audit_events.emit_audit_action", new=audit),
    ):
        yield SimpleNamespace(cog=cog, channels=channels, audit=audit, events=events)


async def _settle():
    """Let the cog's own switch-off task finish."""
    pending = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
    await asyncio.gather(*pending)


# ------------------------------------------------------------------ the stage


@pytest.mark.asyncio
@pytest.mark.parametrize("user_id", [2, SERVER])
async def test_stage_does_not_relay_while_uwulock_is_off(user_id):
    _index(user_id=user_id)
    with (
        patch("cogs.uwulock.stage.is_enabled", new=_policy(1)),
        patch("cogs.uwulock.stage.server_lock_exempt", return_value=False),
        patch(
            "cogs.uwulock.stage.relay_message",
            new=AsyncMock(return_value=("wewwy", 3)),
        ) as relay,
    ):
        result = await UwulockStage(MagicMock()).process(_ctx(_message()))
    relay.assert_not_awaited()
    assert result.deleted is False
    assert result.short_circuit is False


@pytest.mark.asyncio
async def test_stage_reads_the_setting_only_for_a_locked_member():
    with patch("cogs.uwulock.stage.is_enabled", new=_policy()) as enabled:
        await UwulockStage(MagicMock()).process(_ctx(_message()))
    enabled.assert_not_awaited()


# -------------------------------------------------------------- ending locks


@pytest.mark.asyncio
async def test_switching_off_ends_member_and_server_locks_with_recaps(rig):
    with patch.object(uwulock_service, "is_enabled", new=_policy(1)):
        await rig.cog._on_settings_changed(
            guild_id=1, subsystem="uwulock", name="enabled", **CHANGED
        )
        await _settle()
    assert uwulock_service.active_for_guild(1) == []
    assert uwulock_service.get_server_lock(1) is None
    # Another server's lock is untouched.
    assert len(uwulock_service.active_for_guild(2)) == 1
    rig.channels[6].send.assert_not_awaited()
    for channel_id in (4, 5):
        sent = rig.channels[channel_id].send.await_args
        assert "Speechlock was switched off" in sent.args[0]
        assert "Time's up" not in sent.args[0]
        mentions = sent.kwargs["allowed_mentions"]
        assert not (mentions.everyone or mentions.roles or mentions.users)
    assert [c.kwargs["new_value"] for c in rig.audit.await_args_list] == [
        "switched_off",
        "switched_off",
    ]
    assert rig.events.emit.await_count == 2


@pytest.mark.asyncio
async def test_switching_off_cancels_the_expiry_timers(rig):
    for lock in list(uwulock_service._active.values()):
        rig.cog._schedule_expiry(lock)
    timers = dict(rig.cog._timers)
    with patch.object(uwulock_service, "is_enabled", new=_policy(1)):
        await rig.cog._end_locks_where_off([1])
    await asyncio.sleep(0)
    assert timers[(1, 2)].cancelled() and timers[(1, SERVER)].cancelled()
    assert set(rig.cog._timers) == {(2, 7)}
    tasks.cancel_by_prefix("uwulock:")


@pytest.mark.asyncio
async def test_other_changes_end_nothing(rig):
    with patch.object(uwulock_service, "is_enabled", new=_policy()):
        for subsystem, name in (
            ("uwulock", "enabled"),  # switched ON
            ("uwulock", "default_minutes"),
            ("swearjar", "enabled"),
        ):
            await rig.cog._on_settings_changed(
                guild_id=1, subsystem=subsystem, name=name, **CHANGED
            )
        await _settle()
    assert len(uwulock_service._active) == 3


@pytest.mark.asyncio
async def test_a_new_default_only_ends_locks_where_it_applies(rig):
    # Guild 0 = the bot-wide default; guild 2 has its own "on".
    with patch.object(uwulock_service, "is_enabled", new=_policy(1)):
        await rig.cog._on_settings_changed(
            guild_id=0, subsystem="uwulock", name="enabled", **CHANGED
        )
        await _settle()
    assert list(uwulock_service._active) == [(2, 7)]


@pytest.mark.asyncio
async def test_a_late_sweep_leaves_locks_alone_once_uwulock_is_back_on(rig):
    """Codex P2: the sweep can wait behind an add while the switch flips back."""
    on = False
    with patch.object(
        uwulock_service, "is_enabled", new=AsyncMock(side_effect=lambda _g: on)
    ):
        busy = uwulock_service._guild_locks.setdefault(1, asyncio.Lock())
        async with busy:
            sweep = asyncio.create_task(rig.cog._end_locks_where_off([1]))
            await asyncio.sleep(0)
            on = True
        assert await sweep == set()
    assert uwulock_service.get_active(1, 2) is not None


@pytest.mark.asyncio
async def test_a_lock_added_during_the_sweep_keeps_its_timer(rig):
    """Codex P2: only the ended lock's timer goes, not its replacement's."""
    rig.cog._schedule_expiry(uwulock_service.get_active(1, 2))
    old = rig.cog._timers[(1, 2)]

    async def relock(**_kw):  # the audit is written after the guild lock is free
        if (1, 2) not in rig.cog._timers:
            rig.cog._schedule_expiry(_index(user_id=2))

    rig.audit.side_effect = relock
    with patch.object(uwulock_service, "is_enabled", new=_policy(1)):
        await rig.cog._end_locks_where_off([1])
    await asyncio.sleep(0)
    assert old.cancelled()
    assert not rig.cog._timers[(1, 2)].done()
    tasks.cancel_by_prefix("uwulock:")


@pytest.mark.asyncio
async def test_a_new_default_also_reaches_a_server_adding_its_first_lock(rig):
    """Codex P2: that lock isn't in the index yet, but it must end too."""
    async with uwulock_service._guild_locks.setdefault(3, asyncio.Lock()):
        assert uwulock_service.locked_guilds() == [1, 2, 3]
    assert uwulock_service.locked_guilds() == [1, 2]


@pytest.mark.asyncio
async def test_boot_ends_locks_left_over_in_a_server_that_is_off(rig):
    load = AsyncMock(return_value=list(uwulock_service._active.values()))
    with (
        patch.object(uwulock_service, "is_enabled", new=_policy(1)),
        patch.object(uwulock_service, "load_all", new=load),
    ):
        assert await rig.cog._reconcile_locks() is True
    assert list(uwulock_service._active) == [(2, 7)]
    assert set(rig.cog._timers) == {(2, 7)}
    tasks.cancel_by_prefix("uwulock:")


@pytest.mark.asyncio
async def test_a_failed_end_keeps_the_locks_and_the_other_servers_go_on(rig):
    real = uwulock_service.db.delete_all

    async def flaky(guild_id):
        if guild_id == 1:
            raise RuntimeError("db down")
        return await real(guild_id)

    uwulock_service.db.delete_all = flaky
    with patch.object(uwulock_service, "is_enabled", new=_policy(1, 2)):
        done = await rig.cog._end_locks_where_off([1, 2])
    assert done == {(2, 7)}
    # Still known, so the expiry timer or the next boot ends them.
    assert uwulock_service.get_active(1, 2) is not None


@pytest.mark.asyncio
async def test_the_cog_listens_while_loaded_and_stops_when_unloaded():
    bot = MagicMock()
    bot.is_ready = lambda: False
    cog = UwulockCog(bot)
    with patch("cogs.uwulock_cog.register_stage"):
        await cog.cog_load()
    try:
        assert cog._settings_sub in bus._handlers[EVT_SETTINGS_CHANGED]
    finally:
        with patch("cogs.uwulock_cog.unregister_stage"):
            cog.cog_unload()
    assert cog._settings_sub not in bus._handlers[EVT_SETTINGS_CHANGED]


# ---------------------------------------------------------- the confirmation


@pytest.mark.asyncio
async def test_settings_says_which_locks_end():
    note = next(s for s in UWULOCK_SETTINGS if s.name == "enabled").change_note
    assert await note(1, False) is None
    _index(user_id=2)
    assert "Ending now: 1 member lock." in await note(1, False)
    _index(user_id=3)
    _index(user_id=SERVER)
    text = await note(1, False)
    assert "the whole-server lock and 2 member locks" in text
    assert await note(1, True) is None


# -------------------------------------------------------------- real Postgres

_GUILD = 9_220_000_000_000_000_002


@pytest_asyncio.fixture
async def lock_db():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres integration test skipped (CI)")
    from utils.db import pool

    try:
        await pool.init()
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"Postgres unreachable ({type(exc).__name__}) — skipped")
    await pool.execute("DELETE FROM uwulock_locks WHERE guild_id=$1", (_GUILD,))
    try:
        yield pool
    finally:
        await pool.execute("DELETE FROM uwulock_locks WHERE guild_id=$1", (_GUILD,))
        await pool.close()


@pytest.mark.asyncio
async def test_no_lock_survives_a_switch_off_that_races_new_locks(lock_db):
    """Locks added while uwulock is being switched off are ended or refused."""
    enabled = True

    async def policy(_guild_id):
        value = enabled
        await asyncio.sleep(0)  # a real read yields between look and use
        return UwulockPolicy(enabled=value, max_locked=25)

    async def add(user_id):
        await asyncio.sleep(0.001 * (user_id % 5))
        try:
            await uwulock_service.lock(_GUILD, user_id, actor_id=3, channel_id=4)
        except uwulock_service.UwulockDisabledError:
            return "refused"
        return "added"

    async def switch_off():
        nonlocal enabled
        await asyncio.sleep(0.002)
        enabled = False
        return await uwulock_service.end_all_if_off(_GUILD, on_ended=lambda _: None)

    with (
        patch.object(uwulock_service, "load_policy", new=policy),
        patch.object(uwulock_service, "is_enabled", new=AsyncMock(return_value=False)),
        patch("services.audit_events.emit_audit_action", new=AsyncMock()),
    ):
        *added, ended = await asyncio.gather(
            *(add(user_id) for user_id in range(10, 30)), switch_off()
        )
    left = await lock_db.fetchall(
        "SELECT user_id FROM uwulock_locks WHERE guild_id=$1", (_GUILD,)
    )
    assert left == []
    assert uwulock_service.active_for_guild(_GUILD) == []
    assert len(ended) == added.count("added")
