"""Phase 9g / Track 6 PR 17 — automation executor tests.

Pins:

* Unknown ``action_kind`` returns ``status="failure"`` with a
  reason and never calls a handler.
* Missing required config keys return ``status="failure"``.
* Owner-only actions refuse without ``actor_id``.
* Dry-run never calls ``channel.send`` / ``member.add_roles`` /
  pipeline writes — the handler returns a ``would_*`` summary.
* Each action_kind has a happy path that records the right summary
  keys.
* A handler that raises is caught and surfaced as
  ``status="failure"`` — never propagates.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services.automation_executor import AutomationRunResult, execute_rule


def _channel():
    """MagicMock specced as a TextChannel so isinstance narrowing in the executor
    treats it as sendable."""
    ch = MagicMock(spec=discord.TextChannel)
    ch.id = 100
    ch.guild.id = 1
    ch.permissions_for.return_value = discord.Permissions(
        view_channel=True, send_messages=True
    )
    ch.send = AsyncMock(return_value=MagicMock(id=4242))
    return ch


def _rule(
    *,
    rule_id=7,
    guild_id=1,
    action_kind="send_message",
    action_config=None,
    trigger_config=None,
):
    if action_config is None:
        action_config = {"channel_id": 100, "template": "hi"}
    return {
        "id": rule_id,
        "guild_id": guild_id,
        "name": "x",
        "action_kind": action_kind,
        "action_config": action_config,
        "trigger_config": trigger_config or {},
    }


def _guild(*, channels=None, roles=None, members=None, owner=None):
    g = MagicMock()
    g.id = 1
    g.unavailable = False
    g.me.guild_permissions = discord.Permissions.none()
    g.fetch_channel = AsyncMock(
        side_effect=discord.NotFound(MagicMock(status=404), "gone"),
    )
    channels = channels or {}
    roles = roles or {}
    members = members or {}
    g.get_channel = MagicMock(side_effect=lambda cid: channels.get(cid))
    g.get_role = MagicMock(side_effect=lambda rid: roles.get(rid))
    g.get_member = MagicMock(side_effect=lambda mid: members.get(mid))
    g.owner = owner
    return g


# ---------------------------------------------------------------------------
# Top-level guards
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_execute_rejects_unknown_action_kind():
    rule = _rule(action_kind="garbage")
    result = await execute_rule(rule, dry_run=True)
    assert result.status == "failure"
    assert "unknown action_kind" in (result.error or "")


@pytest.mark.asyncio
async def test_execute_rejects_missing_required_config_keys():
    rule = _rule(
        action_kind="send_message",
        action_config={"channel_id": 100},  # missing template
    )
    result = await execute_rule(rule, dry_run=True)
    assert result.status == "failure"
    assert "template" in (result.error or "")


@pytest.mark.asyncio
async def test_execute_owner_only_refuses_without_actor_id():
    rule = _rule(
        action_kind="bind_channel",
        action_config={
            "subsystem": "logging",
            "binding_name": "mod_channel",
            "channel_id": 100,
        },
    )
    result = await execute_rule(rule, dry_run=False, guild=_guild())
    assert result.status == "failure"
    assert "owner authority" in (result.error or "")


# ---------------------------------------------------------------------------
# send_message
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_send_message_dry_run_does_not_call_send():
    rule = _rule()
    channel = _channel()
    guild = _guild(channels={100: channel})
    result = await execute_rule(rule, dry_run=True, guild=guild)
    assert result.status == "success"
    assert result.result_summary["would_send_to"] == 100
    channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_send_message_happy_path_calls_channel_send():
    rule = _rule()
    channel = _channel()
    guild = _guild(channels={100: channel})
    result = await execute_rule(rule, dry_run=False, guild=guild)
    assert result.status == "success"
    channel.send.assert_awaited_once()
    sent = channel.send.await_args.kwargs
    assert sent["content"] == "hi"
    assert result.result_summary == {"sent_to": 100, "message_id": 4242}


@pytest.mark.asyncio
async def test_send_message_fails_when_the_channel_is_gone():
    rule = _rule()
    guild = _guild(channels={})  # 100 not present
    result = await execute_rule(rule, dry_run=False, guild=guild)
    assert result.status == "failure"
    assert result.exc.reason == "channel_gone"


@pytest.mark.asyncio
async def test_without_a_server_nothing_counts_as_done():
    result = await execute_rule(_rule(), dry_run=False, guild=None)
    assert result.status == "failure"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("action_kind", "config"),
    [
        ("assign_role", {"role_id": 300}),
        ("remove_role", {"role_id": 300}),
        ("notify_owner", {"template": "hi"}),
        ("post_leaderboard_summary", {"channel_id": 100, "subsystem": "xp"}),
    ],
)
async def test_an_action_that_did_nothing_is_a_failure(action_kind, config):
    rule = _rule(action_kind=action_kind, action_config=config)
    result = await execute_rule(rule, dry_run=False, guild=_guild())
    assert result.status == "failure"
    assert result.error


# ---------------------------------------------------------------------------
# assign_role / remove_role
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_assign_role_dry_run_does_not_call_add_roles():
    rule = _rule(
        action_kind="assign_role",
        action_config={"role_id": 300},
        trigger_config={"member_id": 555},
    )
    member = MagicMock()
    member.add_roles = AsyncMock()
    guild = _guild(roles={300: MagicMock()}, members={555: member})
    result = await execute_rule(rule, dry_run=True, guild=guild)
    assert result.status == "success"
    member.add_roles.assert_not_awaited()
    assert result.result_summary["would_assign_role"] == 300


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["assign_role", "remove_role"])
async def test_rule_uses_fresh_member_after_rechecking_rule(kind, monkeypatch):
    from datetime import datetime, timezone
    from utils.db import automation

    rule = _rule(action_kind=kind, action_config={"role_id": 300}, trigger_config={"member_id": 555})
    joined = datetime(2026, 12, 31, tzinfo=timezone.utc)
    rule.update(updated_at=joined, enabled=True)
    role = MagicMock(id=300)
    cached, fresh = [MagicMock(id=555, joined_at=joined) for _ in range(2)]
    guild = _guild(roles={300: role}, members={555: cached})
    cached.guild = fresh.guild = role.guild = guild
    guild.fetch_member = AsyncMock(return_value=fresh)
    fresh.add_roles = AsyncMock()
    fresh.remove_roles = AsyncMock()
    check = AsyncMock(return_value=dict(rule))
    monkeypatch.setattr(automation, "get_rule", check)
    result = await execute_rule(rule, dry_run=False, guild=guild, scheduled_for=joined)
    assert result.status == "success"
    check.assert_awaited_once_with(7)
    guild.fetch_member.assert_awaited_once_with(555)
    target = fresh.add_roles if kind == "assign_role" else fresh.remove_roles
    target.assert_awaited_once_with(role, reason=f"automation:{kind}")
    cached.add_roles.assert_not_called()
    cached.remove_roles.assert_not_called()


# ---------------------------------------------------------------------------
# post_readiness_summary
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_post_readiness_summary_dry_run_does_not_post():
    rule = _rule(
        action_kind="post_readiness_summary",
        action_config={"channel_id": 100},
    )
    channel = _channel()
    guild = _guild(channels={100: channel})
    result = await execute_rule(rule, dry_run=True, guild=guild)
    assert result.status == "success"
    channel.send.assert_not_awaited()
    assert result.result_summary["would_post_readiness_to"] == 100


@pytest.mark.asyncio
async def test_post_readiness_summary_happy_path_posts_embed():
    rule = _rule(
        action_kind="post_readiness_summary",
        action_config={"channel_id": 100},
    )
    channel = _channel()
    guild = _guild(channels={100: channel})
    fake_embed = MagicMock()
    with patch(
        "cogs.diagnostic._platform_embeds.build_setup_readiness_embed",
        new_callable=AsyncMock,
        return_value=fake_embed,
    ):
        result = await execute_rule(rule, dry_run=False, guild=guild)
    assert result.status == "success"
    channel.send.assert_awaited_once_with(embed=fake_embed)


# ---------------------------------------------------------------------------
# post_leaderboard_summary placeholder
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_post_leaderboard_summary_dry_run_returns_placeholder():
    rule = _rule(
        action_kind="post_leaderboard_summary",
        action_config={"channel_id": 100, "subsystem": "xp"},
    )
    result = await execute_rule(rule, dry_run=True, guild=_guild())
    assert result.status == "success"
    assert result.result_summary["placeholder"] is True


# ---------------------------------------------------------------------------
# bind_channel / create_channel — owner-only
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bind_channel_dry_run_does_not_call_pipeline():
    rule = _rule(
        action_kind="bind_channel",
        action_config={
            "subsystem": "logging",
            "binding_name": "mod_channel",
            "channel_id": 100,
        },
    )
    result = await execute_rule(rule, dry_run=True, guild=_guild(), actor_id=99)
    assert result.status == "success"
    assert "would_bind" in result.result_summary


@pytest.mark.asyncio
async def test_create_channel_dry_run_does_not_call_pipeline():
    rule = _rule(
        action_kind="create_channel",
        action_config={
            "subsystem": "logging",
            "binding_name": "audit_channel",
            "name": "bot-audit-log",
        },
    )
    result = await execute_rule(rule, dry_run=True, guild=_guild(), actor_id=99)
    assert result.status == "success"
    assert "would_create" in result.result_summary


# ---------------------------------------------------------------------------
# notify_owner
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_notify_owner_dry_run_does_not_dm():
    rule = _rule(
        action_kind="notify_owner",
        action_config={"template": "ping"},
    )
    owner = MagicMock()
    owner.send = AsyncMock()
    guild = _guild(owner=owner)
    result = await execute_rule(rule, dry_run=True, guild=guild)
    assert result.status == "success"
    owner.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_notify_owner_happy_path_dms():
    rule = _rule(
        action_kind="notify_owner",
        action_config={"template": "ping"},
    )
    owner = MagicMock()
    owner.id = 99
    owner.send = AsyncMock()
    guild = _guild(owner=owner)
    result = await execute_rule(rule, dry_run=False, guild=guild)
    assert result.status == "success"
    owner.send.assert_awaited_once_with("ping")
    assert result.result_summary["dm_sent_to"] == 99


# ---------------------------------------------------------------------------
# Failure isolation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_handler_exception_surfaces_as_failure_status():
    rule = _rule()
    channel = _channel()
    channel.send = AsyncMock(side_effect=RuntimeError("rate limit"))
    guild = _guild(channels={100: channel})
    result = await execute_rule(rule, dry_run=False, guild=guild)
    assert result.status == "failure"
    assert "rate limit" in (result.error or "")
    # Must not raise into caller.
    assert isinstance(result, AutomationRunResult)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["assign_role", "remove_role"])
@pytest.mark.parametrize("fault", [
    "missing", "naive", "fresh_missing", "fresh_naive", "fresh_rejoin",
    "forbidden", "unavailable", "cache_rejoin", "role_replaced", "queued_rejoin",
    "deleted", "disabled", "changed", "wrong_member", "wrong_guild", "detached", "offline", "late", "no_time",
])
async def test_rule_role_write_requires_the_original_membership(kind, fault, monkeypatch):
    import asyncio
    from datetime import datetime, timedelta, timezone

    from utils.member_turns import one_at_a_time

    rule = _rule(
        action_kind=kind, action_config={"role_id": 300}, trigger_config={"member_id": 555}
    )
    from utils.db import automation

    joined = datetime(2026, 12, 31, tzinfo=timezone.utc)
    later = joined + timedelta(microseconds=1)
    rule.update(updated_at=joined, enabled=True)
    current = dict(rule)
    if fault == "deleted":
        current = None
    if fault == "disabled":
        current["enabled"] = False
    if fault == "changed":
        current["updated_at"] = later
    if fault == "wrong_member":
        current["trigger_config"] = {"member_id": 556}
    if fault == "wrong_guild":
        current["guild_id"] = 2
    monkeypatch.setattr(automation, "get_rule", AsyncMock(return_value=current))
    role = MagicMock(id=300)
    roles = {300: role}
    original, fresh, replacement = [MagicMock(id=555) for _ in range(3)]
    members = {555: original}
    guild = _guild(roles=roles, members=members)
    bot = MagicMock()
    bot.get_guild.return_value = guild
    when = joined - timedelta(microseconds=1) if fault == "late" else joined
    kwargs = dict(guild=guild, bot=bot, scheduled_for=None if fault == "no_time" else when)
    role.guild = guild
    for member in (original, fresh, replacement):
        member.guild = guild
        member.joined_at = joined
        member.roles = [role] if kind == "remove_role" else []
        member.add_roles = AsyncMock()
        member.remove_roles = AsyncMock()
    replacement.joined_at = later
    if fault == "missing":
        original.joined_at = fresh.joined_at = None
    if fault == "naive":
        original.joined_at = fresh.joined_at = joined.replace(tzinfo=None)

    async def fetch(user_id):
        assert user_id == 555
        if fault == "detached":
            bot.get_guild.return_value = MagicMock()
        if fault == "offline":
            guild.unavailable = True
        if fault == "forbidden":
            raise discord.Forbidden(MagicMock(status=403), "denied")
        if fault == "fresh_missing":
            fresh.joined_at = None
        if fault == "fresh_naive":
            fresh.joined_at = joined.replace(tzinfo=None)
        if fault == "fresh_rejoin":
            fresh.joined_at = later
        if fault == "cache_rejoin":
            members[555] = replacement
        if fault == "role_replaced":
            roles[300] = MagicMock(guild=guild, id=301)
        return fresh

    guild.fetch_member = None if fault == "unavailable" else AsyncMock(side_effect=fetch)
    if fault == "queued_rejoin":
        @one_at_a_time
        async def hold_turn(guild_id, user_id):
            task = asyncio.create_task(execute_rule(rule, dry_run=False, **kwargs))
            # The request must bind to the old join before waiting for this turn.
            await asyncio.sleep(0)
            guild.get_member.assert_called_with(555)
            guild.fetch_member.assert_not_awaited()
            assert not task.done()
            original.joined_at = fresh.joined_at = later
            return task

        pending = await hold_turn(1, 555)
        result = await asyncio.wait_for(pending, 3)
    else:
        result = await execute_rule(rule, dry_run=False, **kwargs)
        if fault not in {"missing", "naive", "unavailable", "late", "no_time"}:
            guild.fetch_member.assert_awaited_once_with(555)
    assert result.status == "failure"
    for member in (original, fresh, replacement):
        member.add_roles.assert_not_awaited()
        member.remove_roles.assert_not_awaited()
