"""Staff actions leave a record, and an undelivered card is visible.

Covers the success, failed, partial and uncertain paths.
"""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs.utility_cog import UtilityCog
from core.events import bus
from services import moderation_service, server_logging, xp_admin


def _ctx() -> MagicMock:
    ctx = MagicMock()
    ctx.guild.id = 1
    ctx.channel.id = 2
    ctx.channel.purge = AsyncMock()
    ctx.author.id = 3
    ctx.send = AsyncMock()
    return ctx


def _http(cls: type) -> Exception:
    response = MagicMock(status=500, reason="x")
    return cls(response, "boom")


@pytest.fixture
def recorded():
    with patch.object(moderation_service, "_record_action", AsyncMock()) as record:
        yield record


async def _clear(ctx: MagicMock, amount: int = 5) -> None:
    cog = UtilityCog(MagicMock())
    await cog.clear.callback(cog, ctx, amount)


async def test_clear_records_who_removed_how_many(recorded):
    ctx = _ctx()
    ctx.channel.purge = AsyncMock(return_value=[MagicMock()] * 4)

    await _clear(ctx)

    kwargs = recorded.await_args.kwargs
    assert kwargs["action"] == "cleanup_history:clear"
    assert (kwargs["guild_id"], kwargs["target_id"], kwargs["actor_id"]) == (1, 2, 3)
    assert kwargs["event_extra"] == {"deleted": 4}


async def test_clear_that_removed_nothing_records_nothing(recorded):
    ctx = _ctx()
    ctx.channel.purge = AsyncMock(return_value=[])

    await _clear(ctx)

    recorded.assert_not_awaited()


async def test_refused_clear_leaves_no_success_record(recorded):
    ctx = _ctx()
    ctx.channel.purge = AsyncMock(side_effect=_http(discord.Forbidden))

    with pytest.raises(discord.Forbidden):
        await _clear(ctx)

    recorded.assert_not_awaited()


async def test_clear_that_failed_part_way_is_recorded_as_uncertain(recorded):
    ctx = _ctx()
    ctx.channel.purge = AsyncMock(side_effect=_http(discord.HTTPException))

    with pytest.raises(discord.HTTPException):
        await _clear(ctx)

    kwargs = recorded.await_args.kwargs
    assert "may be gone" in kwargs["reason"]
    assert kwargs["event_extra"] is None


async def test_manual_xp_grant_is_recorded_after_it_commits():
    result = MagicMock(new_xp=150)
    with (
        patch.object(
            xp_admin.xp_service, "award", AsyncMock(return_value=result)
        ),
        patch.object(xp_admin, "emit_audit_action", AsyncMock()) as emit,
    ):
        await xp_admin.grant(
            guild_id=1, user_id=2, amount=50, actor_id=3, source="admin:givexp"
        )

    kwargs = emit.await_args.kwargs
    assert (kwargs["actor_id"], kwargs["target"]) == (3, "member:2")
    assert (kwargs["prev_value"], kwargs["new_value"]) == ("100 XP", "150 XP (+50)")


async def test_failed_xp_grant_records_nothing():
    with (
        patch.object(
            xp_admin.xp_service, "award", AsyncMock(side_effect=RuntimeError("db"))
        ),
        patch.object(xp_admin, "emit_audit_action", AsyncMock()) as emit,
        pytest.raises(RuntimeError),
    ):
        await xp_admin.grant(
            guild_id=1, user_id=2, amount=50, actor_id=3, source="admin:givexp"
        )

    emit.assert_not_awaited()


async def test_action_still_reaches_staff_when_history_cannot_be_saved():
    """The ban happened: staff must hear of it even with mod_logs down."""
    seen: list[dict] = []

    async def listen(**payload):
        seen.append(payload)

    bus.on(moderation_service.EVT_MOD_ACTION, listen)
    try:
        with (
            patch.object(
                moderation_service.db,
                "log_mod_action",
                AsyncMock(side_effect=OSError("db gone")),
            ),
            patch.object(moderation_service, "emit_audit_action", AsyncMock()) as emit,
        ):
            await moderation_service._record_action(
                guild_id=1, action="ban", target_id=2, actor_id=3, reason="spam"
            )
    finally:
        bus.off(moderation_service.EVT_MOD_ACTION, listen)

    emit.assert_awaited_once()
    assert seen[0]["history"].startswith("Not saved")


def _channel(guild: MagicMock) -> MagicMock:
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = 9
    channel.guild = guild
    return channel


async def test_blocked_log_channel_warns_once_and_names_no_content(caplog):
    server_logging._reset_for_tests()
    guild = MagicMock()
    guild.id = 1
    check = MagicMock(available=False, missing=("embed_links",))
    check.status.value = "override"
    with (
        patch("services.setup_capabilities.assess", return_value=check),
        caplog.at_level(logging.WARNING, logger="bot.server_logging"),
    ):
        for _ in range(3):
            assert not await server_logging._can_deliver(guild, _channel(guild))

    warnings = [r.getMessage() for r in caplog.records]
    assert len(warnings) == 1
    assert "embed_links" in warnings[0]
    assert server_logging.counters_snapshot()["counters"]["permission_error"] == 3


async def test_missing_mod_log_channel_is_reported_once(caplog):
    server_logging._reset_for_tests()
    guild = MagicMock()
    guild.id = 1
    with (
        patch.object(server_logging, "is_enabled", AsyncMock(return_value=True)),
        patch.object(
            server_logging, "resolve_log_channel", AsyncMock(return_value=None)
        ),
        patch.object(
            server_logging, "auto_create_enabled", AsyncMock(return_value=False)
        ),
        caplog.at_level(logging.WARNING, logger="bot.server_logging"),
    ):
        for _ in range(2):
            assert not await server_logging.log_event(
                guild,
                action="ban",
                target_id=2,
                actor_id=3,
                reason="secret reason",
            )

    assert len(caplog.records) == 1
    assert "secret reason" not in caplog.text


async def test_failed_economy_receipt_is_visible_without_its_contents(caplog):
    server_logging._reset_for_tests()
    guild = MagicMock()
    guild.id = 1
    channel = _channel(guild)
    channel.send = AsyncMock(side_effect=_http(discord.HTTPException))
    guild.get_channel.return_value = channel
    bot = MagicMock()
    bot.get_guild.return_value = guild
    with (
        patch.object(
            server_logging, "_economy_destination", AsyncMock(return_value=9)
        ),
        patch.object(server_logging, "_can_deliver", AsyncMock(return_value=True)),
        caplog.at_level(logging.WARNING, logger="bot.server_logging"),
    ):
        await server_logging.post_log_embed(
            bot, 1, discord.Embed(description="wallet 500")
        )

    assert "HTTPException" in caplog.text
    assert "wallet 500" not in caplog.text
