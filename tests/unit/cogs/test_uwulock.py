"""Uwulock — timed uwu speech lock (owner request 2026-12-21).

Covers the four layers: the pure rewrite (``utils.uwuify``), the audited
service seam (``services.uwulock_service``), the webhook relay + message
stage (``cogs/uwulock/``), and the cog's timers / recap / boot sweep.
"""

from __future__ import annotations

import asyncio
import random
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs.uwulock import relay as relay_mod
from cogs.uwulock.recap import format_duration, recap_text
from cogs.uwulock.stage import UwulockStage
from cogs.uwulock_cog import UwulockCog
from core.runtime.message_pipeline import MessagePipelineContext
from services import uwulock_service
from services.uwulock_config import UwulockPolicy
from utils.speech_engine import MAX_MESSAGE_LEN
from utils.uwuify import uwuify_scored

# ruff: noqa: S101

NOW = datetime(2026, 12, 21, 13, 0, tzinfo=timezone.utc)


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
        "user_id": 2,
        "locked_by": 3,
        "channel_id": 4,
        "unlock_at": datetime.now(tz=timezone.utc) + timedelta(minutes=10),
        "locked_at": datetime.now(tz=timezone.utc),
        "message_count": 0,
        "top_line": "",
        "top_score": 0,
    }
    row.update(over)
    return row


# ---------------------------------------------------------------- rewrite
# Strong is the original uwu speak; the readable strengths and the other styles
# are covered in tests/unit/utils/test_speech_corpus.py.


def uwuify(text, rng=None):
    return uwuify_scored(text, "strong", rng=rng)[0]


def test_uwuify_rewrites_prose():
    out = uwuify("Alright, here is one for you", rng=random.Random(0))
    assert "Awwight" in out
    assert "hewe" in out
    assert "fow" in out


def test_uwuify_keeps_links_code_mentions_and_emoji_verbatim():
    text = (
        "really https://example.com/real/url <@123> <@&456> <#789> "
        "`real code` ```\nreal block\n``` <:pog:999> :smile: <t:1700000000:R>"
    )
    out = uwuify(text, rng=random.Random(1))
    for part in (
        "https://example.com/real/url",
        "<@123>",
        "<@&456>",
        "<#789>",
        "`real code`",
        "```\nreal block\n```",
        "<:pog:999>",
        ":smile:",
        "<t:1700000000:R>",
    ):
        assert part in out
    assert out.startswith("weawwy")


def test_uwuify_unchanged_text_scores_zero():
    for text in ("ok", "123", "https://x.com/really", "", "   "):
        _, score = uwuify_scored(text, "strong")
        assert score == 0


def test_uwuify_is_deterministic_without_rng():
    text = "Hello there, I really love this lighthouse story!"
    assert uwuify(text) == uwuify(text)


def test_uwuify_leaves_text_whose_rewrite_would_be_too_long():
    # Codex P2 (round 1): truncating lost the tail (here, the link) while the
    # relay deleted the full original. Too long → unchanged, score 0.
    text = "na " * 650 + "https://example.com/important"
    assert len(text) <= MAX_MESSAGE_LEN
    out, score = uwuify_scored(text, "strong")
    assert out == text and score == 0


# ---------------------------------------------------------------- service


def _service_patches(**db_over):
    db = MagicMock()
    db.upsert_lock = AsyncMock(side_effect=lambda **kw: _row(
        guild_id=kw["guild_id"],
        user_id=kw["user_id"],
        locked_by=kw["locked_by"],
        channel_id=kw["channel_id"],
        unlock_at=kw["unlock_at"],
    ))
    db.delete_lock = AsyncMock(return_value=_row(message_count=3, top_line="h-hewwo"))
    db.record_message = AsyncMock()
    db.all_locks = AsyncMock(return_value=[])
    for name, value in db_over.items():
        setattr(db, name, value)
    return (
        patch.object(uwulock_service, "db", db),
        patch.object(uwulock_service, "bus", MagicMock(emit=AsyncMock())),
        patch.object(uwulock_service, "_audit", new=AsyncMock()),
    ), db


ON = UwulockPolicy(enabled=True, default_minutes=10, max_locked=2)


@pytest.mark.asyncio
async def test_lock_refused_when_disabled():
    (p1, p2, p3), db = _service_patches()
    with p1, p2, p3, pytest.raises(uwulock_service.UwulockDisabledError):
        await uwulock_service.lock(1, 2, actor_id=3, channel_id=4, policy=UwulockPolicy())
    db.upsert_lock.assert_not_awaited()


@pytest.mark.asyncio
async def test_lock_stores_and_indexes():
    (p1, p2, p3), db = _service_patches()
    with p1, p2, p3:
        lock = await uwulock_service.lock(1, 2, actor_id=3, channel_id=4, policy=ON)
    assert uwulock_service.get_active(1, 2) == lock
    kwargs = db.upsert_lock.await_args.kwargs
    delta = kwargs["unlock_at"] - datetime.now(tz=timezone.utc)
    assert timedelta(minutes=9) < delta <= timedelta(minutes=10)


@pytest.mark.asyncio
async def test_lock_limit_and_duration():
    (p1, p2, p3), _ = _service_patches()
    with p1, p2, p3:
        await uwulock_service.lock(1, 10, actor_id=3, channel_id=4, policy=ON)
        await uwulock_service.lock(1, 11, actor_id=3, channel_id=4, policy=ON)
        with pytest.raises(uwulock_service.UwulockLimitError):
            await uwulock_service.lock(1, 12, actor_id=3, channel_id=4, policy=ON)
        # Re-locking someone already locked is not a new slot.
        await uwulock_service.lock(1, 11, actor_id=3, channel_id=4, minutes=5, policy=ON)
        with pytest.raises(uwulock_service.UwulockDurationError):
            await uwulock_service.lock(1, 10, actor_id=3, channel_id=4, minutes=0, policy=ON)


@pytest.mark.asyncio
async def test_concurrent_locks_cannot_exceed_the_limit():
    # Codex P2 (round 1): two overlapping adds for the last slot both passed
    # the check while the first was still writing.
    gate = asyncio.Event()

    async def slow_upsert(**kw):
        await gate.wait()
        return _row(guild_id=kw["guild_id"], user_id=kw["user_id"])

    (p1, p2, p3), _ = _service_patches(upsert_lock=AsyncMock(side_effect=slow_upsert))
    one = UwulockPolicy(enabled=True, default_minutes=10, max_locked=1)
    with p1, p2, p3:
        first = asyncio.ensure_future(
            uwulock_service.lock(1, 20, actor_id=3, channel_id=4, policy=one),
        )
        second = asyncio.ensure_future(
            uwulock_service.lock(1, 21, actor_id=3, channel_id=4, policy=one),
        )
        await asyncio.sleep(0)
        gate.set()
        results = await asyncio.gather(first, second, return_exceptions=True)
    assert sum(isinstance(r, uwulock_service.UwulockLimitError) for r in results) == 1
    assert len(uwulock_service.active_for_guild(1)) == 1


@pytest.mark.asyncio
async def test_member_cannot_remove_own_lock():
    (p1, p2, p3), db = _service_patches()
    with p1, p2, p3:
        await uwulock_service.lock(1, 2, actor_id=3, channel_id=4, policy=ON)
        with pytest.raises(uwulock_service.SelfUnlockError):
            await uwulock_service.unlock(1, 2, actor_id=2, reason="removed")
    assert uwulock_service.get_active(1, 2) is not None
    db.delete_lock.assert_not_awaited()


@pytest.mark.asyncio
async def test_unlock_returns_final_record():
    (p1, p2, p3), _ = _service_patches()
    with p1, p2, p3:
        await uwulock_service.lock(1, 2, actor_id=3, channel_id=4, policy=ON)
        record = await uwulock_service.unlock(1, 2, actor_id=None, reason="expired")
    assert record is not None and record.message_count == 3
    assert uwulock_service.get_active(1, 2) is None


@pytest.mark.asyncio
async def test_record_relay_keeps_highest_scoring_line_and_marks_message():
    (p1, p2, p3), db = _service_patches()
    with p1, p2, p3:
        await uwulock_service.lock(1, 2, actor_id=3, channel_id=4, policy=ON)
        await uwulock_service.record_relay(
            1, 2, message_id=900, channel_id=4, line="big", score=9
        )
        await uwulock_service.record_relay(
            1, 2, message_id=901, channel_id=4, line="small", score=2
        )
    lock = uwulock_service.get_active(1, 2)
    assert lock.message_count == 2
    assert lock.top_line == "big"
    assert uwulock_service.was_relayed(900) and uwulock_service.was_relayed(901)
    assert db.record_message.await_count == 2


@pytest.mark.asyncio
async def test_lines_from_other_channels_count_but_are_never_quoted():
    # Codex P1 (round 2): a line written in a private channel must never
    # become the top line quoted in the (public) lock channel's recap.
    (p1, p2, p3), db = _service_patches()
    with p1, p2, p3:
        await uwulock_service.lock(1, 2, actor_id=3, channel_id=4, policy=ON)
        await uwulock_service.record_relay(
            1, 2, message_id=902, channel_id=77, line="private secret", score=50
        )
    lock = uwulock_service.get_active(1, 2)
    assert lock.message_count == 1
    assert lock.top_line == ""
    assert db.record_message.await_args.kwargs == {"line": "", "score": 0}


@pytest.mark.asyncio
async def test_failed_delete_keeps_the_lock_enforced():
    # Codex P2 (round 2): the cache entry used to go before the DB delete.
    (p1, p2, p3), _ = _service_patches(delete_lock=AsyncMock(side_effect=RuntimeError("db")))
    with p1, p2, p3:
        await uwulock_service.lock(1, 2, actor_id=3, channel_id=4, policy=ON)
        with pytest.raises(RuntimeError):
            await uwulock_service.unlock(1, 2, actor_id=3, reason="removed")
    assert uwulock_service.get_active(1, 2) is not None


# ---------------------------------------------------------------- relay


def _message(content="I really love this", *, attachments=(), perms_ok=True):
    perms = SimpleNamespace(manage_webhooks=perms_ok, manage_messages=perms_ok)
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = 4
    channel.permissions_for = MagicMock(return_value=perms)
    guild = SimpleNamespace(id=1, me=MagicMock())
    author = SimpleNamespace(
        id=2,
        display_name="Discord Fan",
        display_avatar=SimpleNamespace(url="https://cdn/avatar.png"),
    )
    return SimpleNamespace(
        id=900,
        content=content,
        attachments=list(attachments),
        stickers=[],
        poll=None,
        channel=channel,
        guild=guild,
        author=author,
        delete=AsyncMock(),
    )


def test_relay_text_leaves_attachments_and_unchanged_text():
    assert relay_mod.relay_text(_message(attachments=[object()])) is None
    assert relay_mod.relay_text(_message(content="ok 123")) is None
    assert relay_mod.relay_text(_message()) is not None


def test_safe_webhook_name_avoids_reserved_words():
    name = relay_mod.safe_webhook_name("Discord Fan")
    assert "discord" not in name.lower()
    assert relay_mod.safe_webhook_name("   ") == "uwulocked member"


@pytest.mark.asyncio
async def test_relay_sends_without_pings_then_deletes():
    message = _message()
    hook = MagicMock(send=AsyncMock())
    cache = relay_mod.WebhookCache()
    cache.get = AsyncMock(return_value=hook)
    order: list[str] = []
    hook.send.side_effect = lambda **_: order.append("send")
    message.delete.side_effect = lambda: order.append("delete")

    result = await relay_mod.relay_message(message, cache, bot_user_id=99)

    assert result is not None
    assert order == ["send", "delete"]
    kwargs = hook.send.call_args.kwargs
    assert kwargs["content"] == result[0]
    assert kwargs["allowed_mentions"].users is False
    assert kwargs["allowed_mentions"].everyone is False
    assert kwargs["avatar_url"] == "https://cdn/avatar.png"
    assert uwulock_service.was_relayed(900)


@pytest.mark.asyncio
async def test_relay_leaves_message_without_permissions():
    message = _message(perms_ok=False)
    cache = relay_mod.WebhookCache()
    cache.get = AsyncMock()
    assert await relay_mod.relay_message(message, cache, bot_user_id=99) is None
    cache.get.assert_not_awaited()
    message.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_relay_send_failure_keeps_original():
    message = _message()
    hook = MagicMock(send=AsyncMock(side_effect=discord.HTTPException(MagicMock(), "x")))
    cache = relay_mod.WebhookCache()
    cache.get = AsyncMock(return_value=hook)
    assert await relay_mod.relay_message(message, cache, bot_user_id=99) is None
    message.delete.assert_not_awaited()


# ---------------------------------------------------------------- stage


def _ctx(message, bot=None, **metadata):
    bot = bot or MagicMock(user=SimpleNamespace(id=99), get_command=MagicMock(return_value=None))
    return MessagePipelineContext(bot=bot, message=message, metadata=dict(metadata))


def _lock_member(minutes=10):
    uwulock_service._active[(1, 2)] = uwulock_service.UwuLock.from_row(
        _row(unlock_at=datetime.now(tz=timezone.utc) + timedelta(minutes=minutes)),
    )


@pytest.mark.asyncio
async def test_stage_ignores_members_who_are_not_locked():
    stage = UwulockStage(MagicMock())
    with patch("cogs.uwulock.stage.relay_message", new=AsyncMock()) as relay:
        result = await stage.process(_ctx(_message()))
    assert not result.short_circuit
    relay.assert_not_awaited()


@pytest.mark.asyncio
async def test_stage_relays_locked_member_and_short_circuits():
    _lock_member()
    stage = UwulockStage(MagicMock())
    with (
        patch("cogs.uwulock.stage.relay_message", new=AsyncMock(return_value=("I w-wuv", 7))),
        patch.object(uwulock_service, "record_relay", new=AsyncMock()) as record,
    ):
        result = await stage.process(_ctx(_message()))
    assert result.deleted and result.short_circuit
    record.assert_awaited_once()
    assert record.await_args.kwargs["score"] == 7


@pytest.mark.asyncio
async def test_stage_skips_game_channels_and_commands():
    _lock_member()
    stage = UwulockStage(MagicMock())
    bot = MagicMock(user=SimpleNamespace(id=99), get_command=MagicMock(return_value=object()))
    with patch("cogs.uwulock.stage.relay_message", new=AsyncMock()) as relay:
        counting = await stage.process(_ctx(_message(), game_channel="counting"))
        command = await stage.process(_ctx(_message(content="!balance"), bot=bot))
    assert not counting.short_circuit and not command.short_circuit
    relay.assert_not_awaited()


@pytest.mark.asyncio
async def test_stage_ignores_an_expired_lock():
    _lock_member(minutes=-1)
    stage = UwulockStage(MagicMock())
    with patch("cogs.uwulock.stage.relay_message", new=AsyncMock()) as relay:
        result = await stage.process(_ctx(_message()))
    assert not result.short_circuit
    relay.assert_not_awaited()


# ---------------------------------------------------------------- cog


def test_format_duration():
    assert format_duration(613) == "10 minutes 13 seconds"
    assert format_duration(60) == "1 minute"
    assert format_duration(3661) == "1 hour 1 minute"
    assert format_duration(0) == "0 seconds"


def test_recap_text_reports_time_count_and_top_line():
    lock = uwulock_service.UwuLock.from_row(
        _row(locked_at=NOW - timedelta(seconds=613), message_count=23, top_line="A stowy, h-huh"),
    )
    text = recap_text(lock, ended_by=None, now=NOW)
    assert "Time's up" in text
    assert "<@2>" in text
    assert "**10 minutes 13 seconds**" in text
    assert "**23** messages" in text
    assert "Most unhinged line" in text and "> A stowy, h-huh" in text


def test_recap_outside_lock_channel_omits_the_quote():
    lock = uwulock_service.UwuLock.from_row(
        _row(locked_at=NOW - timedelta(minutes=1), message_count=2, top_line="hewwo"),
    )
    text = recap_text(lock, ended_by=None, now=NOW, quote_line=False)
    assert "hewwo" not in text
    assert "**2** messages" in text


@pytest.mark.asyncio
async def test_remove_elsewhere_does_not_quote_and_db_error_is_reported():
    cog = UwulockCog(MagicMock())
    actor = SimpleNamespace(id=3, mention="<@3>")
    member = SimpleNamespace(id=2, display_name="Menno")
    record = uwulock_service.UwuLock.from_row(_row(message_count=1, top_line="hewwo"))
    with patch.object(uwulock_service, "unlock", new=AsyncMock(return_value=record)):
        here, _ = await cog._do_unlock(SimpleNamespace(id=1), SimpleNamespace(id=4), actor, member)
        there, _ = await cog._do_unlock(SimpleNamespace(id=1), SimpleNamespace(id=8), actor, member)
    assert "hewwo" in here
    assert "hewwo" not in there
    with patch.object(uwulock_service, "unlock", new=AsyncMock(side_effect=RuntimeError("db"))):
        text, error = await cog._do_unlock(SimpleNamespace(id=1), SimpleNamespace(id=4), actor, member)
    assert text is None and "still active" in error.description


@pytest.mark.asyncio
async def test_failed_expiry_is_retried():
    # Codex P2 (round 2): a failed expiry used to drop its timer for good.
    cog = UwulockCog(MagicMock())
    lock = uwulock_service.UwuLock.from_row(
        _row(unlock_at=datetime.now(tz=timezone.utc) - timedelta(seconds=1)),
    )
    calls = []
    with (
        patch.object(cog, "_end_lock", new=AsyncMock(side_effect=RuntimeError("db"))),
        patch("cogs.uwulock_cog._EXPIRY_RETRY_SECONDS", 0.0),
    ):
        original = cog._schedule_expiry
        cog._schedule_expiry = calls.append  # type: ignore[method-assign]
        original(lock)
        await asyncio.sleep(0.05)
    assert len(calls) == 1
    assert calls[0].user_id == 2
    assert calls[0].unlock_at > lock.unlock_at


def test_recap_text_with_no_messages():
    lock = uwulock_service.UwuLock.from_row(_row(locked_at=NOW - timedelta(minutes=10)))
    assert "didn't send a single message" in recap_text(lock, ended_by=None, now=NOW)


@pytest.mark.asyncio
async def test_self_unlock_attempt_keeps_the_expiry_timer():
    cog = UwulockCog(MagicMock())
    timer = MagicMock()
    cog._timers[(1, 2)] = timer
    member = SimpleNamespace(id=2, display_name="Menno")
    actor = SimpleNamespace(id=2, mention="<@2>")
    with patch.object(
        uwulock_service,
        "unlock",
        new=AsyncMock(side_effect=uwulock_service.SelfUnlockError("no")),
    ):
        text, error = await cog._do_unlock(SimpleNamespace(id=1), SimpleNamespace(id=4), actor, member)
    assert text is None and error is not None
    assert cog._timers[(1, 2)] is timer
    timer.cancel.assert_not_called()


@pytest.mark.asyncio
async def test_expiry_posts_recap_in_lock_channel():
    bot = MagicMock()
    channel = MagicMock(spec=discord.TextChannel)
    channel.send = AsyncMock()
    bot.get_channel = MagicMock(return_value=channel)
    cog = UwulockCog(bot)
    record = uwulock_service.UwuLock.from_row(_row(message_count=1, top_line="hewwo"))
    with patch.object(uwulock_service, "unlock", new=AsyncMock(return_value=record)):
        await cog._end_lock(1, 2, ended_by=None)
    bot.get_channel.assert_called_once_with(4)
    sent = channel.send.await_args
    assert "Time's up" in sent.args[0]
    mentions = sent.kwargs["allowed_mentions"]
    assert [u.id for u in mentions.users] == [2]
    # Codex P2 (round 1): the quoted top line is member text — never let it
    # ping @everyone/@here or roles.
    assert mentions.everyone is False and mentions.roles is False


@pytest.mark.asyncio
async def test_reconcile_ends_overdue_and_reschedules_pending():
    bot = MagicMock()
    bot.get_guild = MagicMock(return_value=object())
    cog = UwulockCog(bot)
    overdue = uwulock_service.UwuLock.from_row(
        _row(user_id=5, unlock_at=datetime.now(tz=timezone.utc) - timedelta(minutes=1)),
    )
    pending = uwulock_service.UwuLock.from_row(_row(user_id=6))
    with (
        patch.object(uwulock_service, "load_all", new=AsyncMock(return_value=[overdue, pending])),
        patch.object(cog, "_end_lock", new=AsyncMock()) as end,
        patch.object(cog, "_schedule_expiry") as schedule,
    ):
        await cog._reconcile_locks()
    end.assert_awaited_once_with(1, 5, ended_by=None)
    schedule.assert_called_once_with(pending)


@pytest.mark.asyncio
async def test_failed_boot_read_is_retried_on_next_ready():
    # Codex P2 (round 1): a DB blip at boot used to mark recovery done forever.
    cog = UwulockCog(MagicMock())
    load = AsyncMock(side_effect=[RuntimeError("db down"), []])
    with patch.object(uwulock_service, "load_all", new=load):
        await cog.on_ready()
        assert cog._reconciled is False
        await cog.on_ready()
        assert cog._reconciled is True
        await cog.on_ready()
    assert load.await_count == 2


@pytest.mark.asyncio
async def test_lock_rejects_bots_and_reports_disabled():
    cog = UwulockCog(MagicMock())
    guild = SimpleNamespace(id=1, me=MagicMock())
    actor = SimpleNamespace(id=3, mention="<@3>")
    bot_member = SimpleNamespace(id=9, bot=True)
    _, error = await cog._do_lock(guild, SimpleNamespace(id=4), actor, bot_member, None)
    assert error is not None
    member = SimpleNamespace(id=2, bot=False, mention="<@2>")
    with patch.object(
        uwulock_service,
        "lock",
        new=AsyncMock(side_effect=uwulock_service.UwulockDisabledError("off")),
    ):
        text, error = await cog._do_lock(guild, SimpleNamespace(id=4), actor, member, None)
    assert text is None and "off in this server" in error.description


@pytest.mark.asyncio
async def test_logging_skips_relayed_deletes():
    from cogs.logging_cog import LoggingCog

    uwulock_service.mark_relayed(900)
    cog = LoggingCog.__new__(LoggingCog)
    message = SimpleNamespace(id=900, guild=object(), author=SimpleNamespace(bot=False))
    with patch("services.server_logging.log_message_delete", new=AsyncMock()) as log:
        await LoggingCog.on_message_delete(cog, message)
        message.id = 901
        await LoggingCog.on_message_delete(cog, message)
    assert log.await_count == 1


@pytest.mark.asyncio
async def test_logging_skips_relayed_uncached_deletes():
    from cogs.logging_cog import LoggingCog

    uwulock_service.mark_relayed(900)
    cog = LoggingCog.__new__(LoggingCog)
    cog.bot = MagicMock()
    payload = SimpleNamespace(guild_id=1, cached_message=None, message_id=900, channel_id=4)
    with patch(
        "services.server_logging.log_uncached_message_delete",
        new=AsyncMock(),
    ) as log:
        await LoggingCog.on_raw_message_delete(cog, payload)
        payload.message_id = 901
        await LoggingCog.on_raw_message_delete(cog, payload)
    assert log.await_count == 1


def test_stage_order_is_unique():
    from cogs.uwulock.stage import UWULOCK_STAGE_ORDER

    assert UWULOCK_STAGE_ORDER == 45
    assert asyncio.iscoroutinefunction(UwulockStage.process)
