"""Private timer recovery using real discord.py components and simulated REST."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import discord
import pytest
from aiohttp import ClientError

from views.roles import _helpers
from views.roles import timer_review as ui
from views.roles.diagnostics_panel import DiagnosticsPanel


@pytest.fixture
async def case(monkeypatch):
    guild = NS(id=40, owner_id=300, unavailable=False)
    role = NS(
        id=54,
        name="@everyone",
        guild=guild,
        position=5,
        managed=False,
        permissions=discord.Permissions.none(),
        is_default=lambda: False,
    )
    now = datetime.now(timezone.utc)
    actor = NS(
        id=10,
        guild=guild,
        guild_permissions=discord.Permissions(administrator=True),
        top_role=NS(position=8),
        joined_at=now - timedelta(days=5),
        is_timed_out=lambda: False,
    )
    bot = NS(
        id=20,
        guild=guild,
        guild_permissions=discord.Permissions(manage_roles=True),
        top_role=NS(position=9),
    )
    member = NS(id=30, guild=guild, roles=[role], joined_at=now - timedelta(days=2))
    guild.roles = [role]
    guild.fetch_member = AsyncMock(
        side_effect={10: actor, 20: bot, 30: member}.__getitem__
    )
    client = NS(fetch_guild=AsyncMock(return_value=guild), user=bot)
    panel = DiagnosticsPanel(NS(author=actor, guild=guild))
    button = next(b for b in panel.children if isinstance(b, ui.TimerReviewButton))
    press = NS(
        user=actor,
        guild=guild,
        guild_id=guild.id,
        client=client,
        message=NS(flags=NS(ephemeral=False)),
        response=NS(is_done=lambda: False, defer=AsyncMock()),
        edit_original_response=AsyncMock(),
    )
    row = dict(
        grant_id=1,
        guild_id=40,
        role_id=54,
        member_id=30,
        created_at=now - timedelta(days=1),
        expires_at=now - timedelta(minutes=2),
        expiry_started_at=now - timedelta(minutes=1),
        revision="v1",
    )
    read = AsyncMock(return_value=[row])
    committed = []

    async def resolve(review, *, guild_id, actor_id, deadline, recheck):
        assert (guild_id, actor_id, review) == (40, 10, row)
        assert deadline > ui.monotonic()
        await recheck()
        committed.append(review)
        return False

    save = AsyncMock(side_effect=resolve)
    followup = AsyncMock()
    monkeypatch.setattr(ui.timer_review, "resolve_interrupted", save)
    monkeypatch.setattr(ui.timer_review, "list_interrupted", read)
    monkeypatch.setattr(ui._review_response, "safe_followup", followup)
    monkeypatch.setattr(_helpers, "safe_followup", AsyncMock())
    cached = NS(id=10, guild_permissions=discord.Permissions(administrator=True))
    guild.get_member = lambda member_id: cached if member_id == cached.id else None
    return NS(**locals())


async def preview(s):
    await s.button.callback(s.press)
    s.press.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    view = s.press.edit_original_response.call_args.kwargs["view"]
    s.press.message.flags.ephemeral = True
    await view.pick(s.press, ["1"])
    result = s.press.edit_original_response.call_args.kwargs
    assert "role ID 54" in result["content"]
    assert "@everyone" not in result["content"]
    assert "never removes" in result["content"]
    return result["view"]


@pytest.mark.asyncio
async def test_rejoin_review_explains_hold_without_claiming_removal(case):
    case.row["created_at"] = case.member.joined_at - timedelta(days=1)
    await preview(case)
    message = case.press.edit_original_response.call_args.kwargs["content"]
    assert "before the member rejoined" in message
    assert "removal attempt" not in message
    assert not case.committed


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        "staff",
        "bot",
        "hierarchy",
        "member",
        "rejoin",
        "missing",
        "rename",
        "recreate",
        "permissions",
        "actor",
        "guild",
        "public",
        "expiry",
        "closed",
        "cancel",
        "timeout",
    ],
)
async def test_stale_review_cannot_retire_timer(case, change):
    s = case
    view = await preview(s)
    if change == "staff":
        s.actor.guild_permissions.administrator = False
    elif change == "bot":
        s.bot.guild_permissions.manage_roles = False
    elif change == "hierarchy":
        s.role.position = 10
    elif change == "member":
        s.member.roles = []
    elif change == "rejoin":
        s.member.joined_at += timedelta(seconds=5)
    elif change == "missing":
        s.guild.roles = []
    elif change == "rename":
        s.role.name = "new"
    elif change == "recreate":
        s.role.id = 56
    elif change == "permissions":
        s.role.permissions.manage_roles = True
    elif change == "actor":
        s.press.user = NS(id=55)
    elif change == "guild":
        s.press.guild = NS(id=77)
        s.press.guild_id = 77
    elif change == "public":
        s.press.message.flags.ephemeral = False
    elif change == "expiry":
        view.deadline = 0
    elif change == "closed":
        s.panel.stop()
    elif change == "cancel":
        await view.cancel.callback(s.press)
    elif change == "timeout":
        s.guild.fetch_member.side_effect = TimeoutError()
    await view.confirm.callback(s.press)
    assert not s.committed


@pytest.mark.asyncio
async def test_one_decision_and_one_private_fallback_after_lost_receipt(case):
    s = case
    view = await preview(s)
    s.press.edit_original_response.side_effect = discord.HTTPException(
        NS(status=500, reason="Lost"), "lost reply"
    )
    await asyncio.gather(view.confirm.callback(s.press), view.confirm.callback(s.press))
    assert s.committed == [s.row]
    s.save.assert_awaited_once()
    s.followup.assert_awaited_once()
    assert s.followup.call_args.kwargs["ephemeral"]
    assert "staff logging" in s.followup.call_args.args[1]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", [TimeoutError(), ui.timer_review.StaleTimerError("changed")]
)
async def test_uncertain_commit_or_staff_conflict_reopens_without_replay(case, failure):
    s = case
    view = await preview(s)
    s.save.side_effect = failure
    await view.confirm.callback(s.press)
    await view.confirm.callback(s.press)
    s.save.assert_awaited_once()
    assert "Reopen" in s.press.edit_original_response.call_args.kwargs["content"]


@pytest.mark.asyncio
async def test_fresh_authority_before_showing_any_rows(case):
    s = case
    s.actor.guild_permissions.administrator = False
    await s.button.callback(s.press)
    s.read.assert_not_awaited()
    assert "administrator" in s.press.edit_original_response.call_args.kwargs["content"]


@pytest.mark.asyncio
async def test_paged_access_with_duplicate_roles_and_foreign_row_refusal(case):
    s = case
    s.read.return_value = [dict(s.row, grant_id=i) for i in range(1, 26)]
    await s.button.callback(s.press)
    view = s.press.edit_original_response.call_args.kwargs["view"]
    s.press.message.flags.ephemeral = True
    s.read.return_value = [dict(s.row, guild_id=99)]
    await view.more.callback(s.press)
    s.read.assert_awaited_with(40, after=25, limit=25)
    assert s.press.edit_original_response.call_args.kwargs["view"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [ClientError(), OSError(), asyncio.TimeoutError()])
async def test_transport_failure_on_both_receipts_never_replays(case, error):
    s = case
    s.press.message.flags.ephemeral = True
    assert await s.panel.interaction_check(s.press)
    view = await preview(s)
    s.press.edit_original_response.side_effect = error
    s.followup.side_effect = error
    await view.confirm.callback(s.press)
    assert s.committed == [s.row]
    s.save.assert_awaited_once()
    s.followup.assert_awaited_once()
    assert s.followup.call_args.kwargs["ephemeral"]
