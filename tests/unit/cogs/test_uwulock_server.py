"""Uwulock v2 — the whole-server lock (owner request 2026-12-21).

*"…update the uwu lock so that it can lock a whole server…"*. A server lock
is one ``uwulock_locks`` row under ``SERVER_USER_ID`` (0), so it reuses the
deadline, expiry timer, boot sweep, recap counters and teardown. Covers the
service seam, who the stage exempts, the per-channel burst budget, the
recap (no pings), the list embed, and a real-Postgres round trip. v1
single-member behaviour stays in ``test_uwulock.py``.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import discord
import pytest
import pytest_asyncio

from cogs.uwulock.recap import recap_text
from cogs.uwulock.stage import (
    SERVER_BURST_LIMIT,
    RelayBudget,
    UwulockStage,
    server_lock_exempt,
)
from cogs.uwulock_cog import UwulockCog
from core.runtime.message_pipeline import MessagePipelineContext
from services import uwulock_service
from views.uwulock.panel import build_speech_embed
from services.uwulock_config import UwulockPolicy

# ruff: noqa: S101

SERVER = uwulock_service.SERVER_USER_ID
ON = UwulockPolicy(enabled=True, default_minutes=10, max_locked=1)


@pytest.fixture(autouse=True)
def _clean_state():
    uwulock_service._reset_for_tests()
    # These cover uwulock while it is on; test_uwulock_off_switch.py covers off.
    with (
        patch("cogs.uwulock.stage.is_enabled", new=AsyncMock(return_value=True)),
        patch("services.uwulock_service.is_enabled", new=AsyncMock(return_value=True)),
        patch(
            "cogs.uwulock.stage.load_strength", new=AsyncMock(return_value="standard")
        ),
    ):
        yield
    uwulock_service._reset_for_tests()


def _row(**over):
    row = {
        "guild_id": 1,
        "user_id": SERVER,
        "locked_by": 3,
        "channel_id": 4,
        "unlock_at": datetime.now(tz=timezone.utc) + timedelta(minutes=10),
        "locked_at": datetime.now(tz=timezone.utc),
        "message_count": 0,
        "top_line": "",
        "top_score": 0,
        "style": "pirate",
    }
    row.update(over)
    return row


def _index(**over):
    lock = uwulock_service.UwuLock.from_row(_row(**over))
    uwulock_service._active[(lock.guild_id, lock.user_id)] = lock
    return lock


def _service_patches():
    db = MagicMock()
    db.upsert_lock = AsyncMock(
        side_effect=lambda **kw: _row(
            user_id=kw["user_id"], style=kw["style"], channel_id=kw["channel_id"]
        )
    )
    db.delete_lock = AsyncMock(return_value=_row(message_count=4))
    return db, (
        patch.object(uwulock_service, "db", db),
        patch.object(uwulock_service, "bus", MagicMock(emit=AsyncMock())),
    )


# ---------------------------------------------------------------- service


@pytest.mark.asyncio
async def test_server_lock_is_stored_under_the_sentinel_and_not_a_member_lock():
    db, (p_db, p_bus) = _service_patches()
    with p_db, p_bus, patch("services.audit_events.emit_audit_action", new=AsyncMock()):
        lock = await uwulock_service.lock_server(
            1, actor_id=3, channel_id=4, style="gangster", policy=ON
        )
    assert lock.is_server
    assert db.upsert_lock.await_args.kwargs["user_id"] == SERVER
    assert uwulock_service.get_server_lock(1) == lock
    # Not a member lock: not listed, and not counted toward max_locked.
    assert uwulock_service.active_for_guild(1) == []


@pytest.mark.asyncio
async def test_server_lock_does_not_use_up_the_member_limit():
    _index()
    db, (p_db, p_bus) = _service_patches()
    with p_db, p_bus, patch("services.audit_events.emit_audit_action", new=AsyncMock()):
        member = await uwulock_service.lock(1, 2, actor_id=3, channel_id=4, policy=ON)
    assert not member.is_server
    assert [lock.user_id for lock in uwulock_service.active_for_guild(1)] == [2]


@pytest.mark.asyncio
async def test_server_lock_follows_the_same_rules():
    with pytest.raises(uwulock_service.UwulockDisabledError):
        await uwulock_service.lock_server(
            1, actor_id=3, channel_id=4, policy=UwulockPolicy(enabled=False)
        )
    with pytest.raises(uwulock_service.UwulockStyleError):
        await uwulock_service.lock_server(
            1, actor_id=3, channel_id=4, style="klingon", policy=ON
        )
    with pytest.raises(uwulock_service.UwulockError, match="lock_server"):
        await uwulock_service.lock(1, SERVER, actor_id=3, channel_id=4, policy=ON)


@pytest.mark.asyncio
async def test_server_lock_and_unlock_are_audited_against_the_guild():
    db, (p_db, p_bus) = _service_patches()
    with (
        p_db,
        p_bus,
        patch("services.audit_events.emit_audit_action", new=AsyncMock()) as audit,
    ):
        await uwulock_service.lock_server(1, actor_id=3, channel_id=4, policy=ON)
        record = await uwulock_service.unlock_server(1, actor_id=3, reason="removed")
    assert [c.kwargs["target"] for c in audit.await_args_list] == ["guild:1", "guild:1"]
    assert record is not None
    assert record.message_count == 4
    assert uwulock_service.get_server_lock(1) is None
    db.delete_lock.assert_awaited_once_with(1, SERVER)


# ---------------------------------------------------------------- stage


def _message(*, staff=False, author_id=2, bot=False):
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = 4
    channel.permissions_for = MagicMock(
        return_value=SimpleNamespace(manage_messages=staff, manage_webhooks=True)
    )
    return SimpleNamespace(
        id=900 + author_id,
        content="Hello my friend, you are cool",
        attachments=[],
        stickers=[],
        poll=None,
        channel=channel,
        guild=SimpleNamespace(id=1, me=MagicMock()),
        author=SimpleNamespace(id=author_id, bot=bot, display_name="Ann"),
        delete=AsyncMock(),
    )


def _ctx(message, **metadata):
    bot = MagicMock(
        user=SimpleNamespace(id=99), get_command=MagicMock(return_value=None)
    )
    return MessagePipelineContext(bot=bot, message=message, metadata=dict(metadata))


async def _run(stage, message, **metadata):
    with (
        patch(
            "cogs.uwulock.stage.relay_message",
            new=AsyncMock(return_value=("Ahoy me matey", 3)),
        ) as relay,
        patch.object(uwulock_service, "record_relay", new=AsyncMock()) as record,
    ):
        result = await stage.process(_ctx(message, **metadata))
    return result, relay, record


@pytest.mark.asyncio
async def test_server_lock_rewrites_any_member_and_counts_toward_the_server():
    _index()
    result, relay, record = await _run(UwulockStage(MagicMock()), _message())
    assert result.short_circuit
    assert relay.await_args.kwargs["style"] == "pirate"
    assert record.await_args.args == (1, SERVER)


@pytest.mark.asyncio
async def test_server_lock_leaves_staff_alone():
    _index()
    result, relay, _ = await _run(UwulockStage(MagicMock()), _message(staff=True))
    assert not result.short_circuit
    relay.assert_not_awaited()


def test_unreadable_permissions_or_bots_are_exempt():
    message = _message()
    message.channel.permissions_for.side_effect = TypeError("not a member")
    assert server_lock_exempt(message)
    assert server_lock_exempt(_message(bot=True))
    assert not server_lock_exempt(_message())


@pytest.mark.asyncio
async def test_a_members_own_lock_wins_over_the_server_lock():
    _index()
    _index(user_id=2, style="gangster")
    # Even a staff member who is personally locked stays locked.
    result, relay, record = await _run(UwulockStage(MagicMock()), _message(staff=True))
    assert result.short_circuit
    assert relay.await_args.kwargs["style"] == "gangster"
    assert record.await_args.args == (1, 2)


@pytest.mark.asyncio
async def test_server_lock_skips_game_channels():
    _index()
    result, relay, _ = await _run(
        UwulockStage(MagicMock()), _message(), game_channel="counting"
    )
    assert not result.short_circuit
    relay.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_busy_channel_degrades_to_messages_as_written():
    _index()
    stage = UwulockStage(MagicMock())
    clock = [100.0]
    stage.budget = RelayBudget(clock=lambda: clock[0])
    outcomes = []
    for n in range(SERVER_BURST_LIMIT + 2):
        result, _, _ = await _run(stage, _message(author_id=10 + n))
        outcomes.append(result.short_circuit)
    assert outcomes == [True] * SERVER_BURST_LIMIT + [False, False]
    clock[0] += stage.budget.window
    result, _, _ = await _run(stage, _message(author_id=50))
    assert result.short_circuit


@pytest.mark.asyncio
async def test_the_burst_budget_never_limits_a_personal_lock():
    _index(user_id=2, style="uwu")
    stage = UwulockStage(MagicMock())
    stage.budget = RelayBudget(limit=0)
    result, _, _ = await _run(stage, _message())
    assert result.short_circuit


@pytest.mark.asyncio
async def test_messages_the_relay_declines_give_their_budget_slot_back():
    # Codex P2 (sb #2498): unchanged text, attachments and the like must not
    # use up the channel's five relays.
    _index()
    stage = UwulockStage(MagicMock())
    stage.budget = RelayBudget(clock=lambda: 100.0)
    with patch("cogs.uwulock.stage.relay_message", new=AsyncMock(return_value=None)):
        for n in range(SERVER_BURST_LIMIT + 3):
            await stage.process(_ctx(_message(author_id=10 + n)))
    result, relay, _ = await _run(stage, _message(author_id=60))
    assert result.short_circuit
    relay.assert_awaited_once()


def test_budget_is_per_channel_and_forgets_idle_channels():
    clock = [0.0]
    budget = RelayBudget(limit=1, window=5.0, clock=lambda: clock[0])
    assert budget.allow(1)
    assert not budget.allow(1)
    assert budget.allow(2)
    clock[0] = 10.0
    for channel in range(600):
        budget.allow(1000 + channel)
    assert 1 not in budget._sent
    assert len(budget._sent) <= 600


# ---------------------------------------------------------------- cog


def test_server_recap_names_no_one_and_quotes_only_in_the_lock_channel():
    now = datetime.now(tz=timezone.utc)
    lock = uwulock_service.UwuLock.from_row(
        _row(locked_at=now - timedelta(minutes=5), message_count=12, top_line="arr")
    )
    text = recap_text(lock, ended_by=None, now=now)
    assert text.startswith(
        "⏰ Time's up. The whole server was pirate-locked for **5 minutes**"
    )
    assert "**12** messages rewritten" in text
    assert "> arr" in text
    assert "> arr" not in recap_text(lock, ended_by=None, now=now, quote_line=False)
    mod = SimpleNamespace(mention="<@3>")
    assert "<@3> lifted the server-wide pirate lock" in recap_text(
        lock, ended_by=mod, now=now
    )
    empty = uwulock_service.UwuLock.from_row(_row(locked_at=now))
    assert "nobody said a word" in recap_text(empty, ended_by=None, now=now)


@pytest.mark.asyncio
async def test_server_expiry_recap_pings_nobody():
    bot = MagicMock()
    channel = MagicMock(spec=discord.TextChannel)
    channel.send = AsyncMock()
    bot.get_channel = MagicMock(return_value=channel)
    cog = UwulockCog(bot)
    record = uwulock_service.UwuLock.from_row(
        _row(message_count=2, top_line="@everyone")
    )
    with patch.object(uwulock_service, "unlock", new=AsyncMock(return_value=record)):
        await cog._end_lock(1, SERVER, ended_by=None)
    mentions = channel.send.await_args.kwargs["allowed_mentions"]
    assert mentions.everyone is False
    assert mentions.users is False
    assert mentions.roles is False


@pytest.mark.asyncio
async def test_start_and_stop_messages():
    cog = UwulockCog(MagicMock())
    guild = SimpleNamespace(id=1, me=MagicMock())
    actor = SimpleNamespace(id=3, mention="<@3>")
    channel = SimpleNamespace(id=4)
    lock = uwulock_service.UwuLock.from_row(_row())
    with (
        patch.object(uwulock_service, "lock_server", new=AsyncMock(return_value=lock)),
        patch.object(cog, "_schedule_expiry") as schedule,
    ):
        text, error = await cog._do_server_lock(guild, channel, actor, None, "pirate")
    assert error is None
    assert "The whole server is now pirate-locked" in text
    assert "Staff (Manage Messages) and bots talk normally" in text
    schedule.assert_called_once_with(lock)

    with patch.object(cog, "_end_lock", new=AsyncMock(return_value=None)):
        text, error = await cog._do_server_unlock(guild, channel, actor)
    assert text is None
    assert "isn't locked" in error.description

    with patch.object(
        uwulock_service,
        "lock_server",
        new=AsyncMock(side_effect=uwulock_service.UwulockDisabledError("off")),
    ):
        text, error = await cog._do_server_lock(guild, channel, actor, None, None)
    assert text is None
    assert "off in this server" in error.description


def test_list_shows_the_server_lock_first():
    server = _index(message_count=7)
    member = _index(user_id=2, style="uwu")
    embed = build_speech_embed(enabled=True, server=server, locks=[member])
    running = embed.fields[0].value
    assert running.startswith("🌐 **The whole server**")
    assert "7 changed so far" in running
    assert running.index("whole server") < running.index("<@2>")


@pytest.mark.asyncio
async def test_server_commands_need_manage_server_and_manage_messages():
    # Codex P2 (sb #2498): Discord shows /speechlock only to Manage Messages
    # holders, so the server lock asks for both, and says so.
    from discord import app_commands
    from discord.ext import commands

    cog = UwulockCog(MagicMock())
    group = next(c for c in cog.__cog_app_commands__ if c.name == "speechlock")
    start = next(c for c in group.commands if c.name == "server").get_command("start")

    def user(**perms):
        return SimpleNamespace(id=12345, guild_permissions=SimpleNamespace(**perms))

    check = start.checks[0]
    with pytest.raises(app_commands.MissingPermissions):
        await check(SimpleNamespace(user=user(manage_guild=True)))
    with pytest.raises(app_commands.MissingPermissions):
        await check(SimpleNamespace(user=user(manage_messages=True)))
    assert await check(
        SimpleNamespace(user=user(manage_guild=True, manage_messages=True))
    )

    prefix = cog.uwulock.get_command("server")
    with pytest.raises(commands.MissingPermissions):
        await prefix.checks[0](SimpleNamespace(author=user(manage_guild=True)))


def test_commands_are_registered_with_manage_server():
    cog = UwulockCog(MagicMock())
    group = next(c for c in cog.__cog_app_commands__ if c.name == "speechlock")
    server = next(c for c in group.commands if c.name == "server")
    assert sorted(c.name for c in server.commands) == ["start", "stop"]
    prefix = cog.uwulock.get_command("server")
    assert prefix is not None
    assert prefix.get_command("stop") is not None


# ---------------------------------------------------------------- real Postgres

_GUILD = 9_220_000_000_000_000_001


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
        yield
    finally:
        await pool.execute("DELETE FROM uwulock_locks WHERE guild_id=$1", (_GUILD,))
        await pool.close()


@pytest.mark.asyncio
async def test_server_lock_round_trip(lock_db):
    policy = UwulockPolicy(enabled=True, max_locked=1)
    with patch("services.audit_events.emit_audit_action", new=AsyncMock()):
        await uwulock_service.lock_server(
            _GUILD,
            actor_id=1403818013408624643,
            channel_id=1403818013408624644,
            style="gangster",
            policy=policy,
        )
        await uwulock_service.lock(
            _GUILD,
            1403818013408624642,
            actor_id=1403818013408624643,
            channel_id=1403818013408624644,
            policy=policy,
        )
        uwulock_service._reset_for_tests()
        loaded = [
            lock for lock in await uwulock_service.load_all() if lock.guild_id == _GUILD
        ]
        assert sorted((lock.user_id, lock.style) for lock in loaded) == [
            (SERVER, "gangster"),
            (1403818013408624642, "uwu"),
        ]
        record = await uwulock_service.unlock_server(
            _GUILD, actor_id=None, reason="expired"
        )
    assert record is not None
    assert record.is_server
    assert uwulock_service.get_server_lock(_GUILD) is None
    assert len(uwulock_service.active_for_guild(_GUILD)) == 1
