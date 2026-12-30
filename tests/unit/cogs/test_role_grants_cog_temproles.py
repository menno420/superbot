"""Tests for the ``!temproles`` member-facing listing on ``RoleGrantsCog``.

The command reads through ``role_grants_service.list_active_grants`` (a pure read
seam) and renders the caller's — or, with Manage Roles, another member's — active
temp roles. These tests drive the command callback directly with stubbed ctx.
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs.role_grants_cog import RoleGrantsCog


def _ctx(author, guild):
    return SimpleNamespace(author=author, guild=guild, send=AsyncMock())


def _author(uid: int, *, manage_roles: bool = False, name: str = "Asker"):
    # spec=discord.Member so the cog's ``isinstance(author, discord.Member)``
    # staff check sees a Member (as it would in a guild context).
    author = MagicMock(spec=discord.Member)
    author.id = uid
    author.display_name = name
    author.guild_permissions = SimpleNamespace(manage_roles=manage_roles)
    return author


@pytest.mark.asyncio
async def test_temproles_lists_own_active_grants():
    cog = RoleGrantsCog(MagicMock())
    author = _author(5)
    guild = SimpleNamespace(id=1)
    ctx = _ctx(author, guild)
    expires = datetime(2099, 6, 21, 14, 0, tzinfo=timezone.utc)
    role = SimpleNamespace(id=42, mention="<@&42>")

    with patch(
        "cogs.role_grants_cog.role_grants_service.list_active_grants",
        new=AsyncMock(return_value=[(role, expires)]),
    ) as list_mock:
        await cog.temproles.callback(cog, ctx, None)

    list_mock.assert_awaited_once_with(guild, 5, include_pending=True)
    sent = ctx.send.await_args.args[0]
    assert "You have" in sent and "1 active temp role" in sent
    assert "<@&42>" in sent and str(int(expires.timestamp())) in sent


@pytest.mark.asyncio
async def test_temproles_empty_message_when_none():
    cog = RoleGrantsCog(MagicMock())
    ctx = _ctx(_author(5), SimpleNamespace(id=1))
    with patch(
        "cogs.role_grants_cog.role_grants_service.list_active_grants",
        new=AsyncMock(return_value=[]),
    ):
        await cog.temproles.callback(cog, ctx, None)
    assert "no active temp roles" in ctx.send.await_args.args[0]


@pytest.mark.asyncio
async def test_temproles_other_member_denied_without_manage_roles():
    cog = RoleGrantsCog(MagicMock())
    ctx = _ctx(_author(5, manage_roles=False), SimpleNamespace(id=1))
    other = _author(7, name="Other")
    with patch(
        "cogs.role_grants_cog.role_grants_service.list_active_grants",
        new=AsyncMock(),
    ) as list_mock:
        await cog.temproles.callback(cog, ctx, other)

    list_mock.assert_not_awaited()
    assert "Manage Roles" in ctx.send.await_args.args[0]


@pytest.mark.asyncio
async def test_temproles_staff_can_view_other_member():
    cog = RoleGrantsCog(MagicMock())
    ctx = _ctx(_author(5, manage_roles=True), SimpleNamespace(id=1))
    other = _author(7, name="Other")
    expires = datetime(2099, 6, 21, 14, 0, tzinfo=timezone.utc)
    role = SimpleNamespace(id=42, mention="<@&42>")
    with patch(
        "cogs.role_grants_cog.role_grants_service.list_active_grants",
        new=AsyncMock(return_value=[(role, expires)]),
    ) as list_mock:
        await cog.temproles.callback(cog, ctx, other)

    list_mock.assert_awaited_once_with(ctx.guild, 7, include_pending=True)
    sent = ctx.send.await_args.args[0]
    assert "**Other** has" in sent and "<@&42>" in sent


@pytest.mark.asyncio
async def test_temproles_staff_viewing_self_uses_you_phrasing():
    cog = RoleGrantsCog(MagicMock())
    author = _author(5, manage_roles=True)
    ctx = _ctx(author, SimpleNamespace(id=1))
    with patch(
        "cogs.role_grants_cog.role_grants_service.list_active_grants",
        new=AsyncMock(return_value=[]),
    ):
        await cog.temproles.callback(cog, ctx, author)
    assert "You have" in ctx.send.await_args.args[0]


@pytest.mark.asyncio
async def test_a_failed_guild_does_not_skip_other_expiries(monkeypatch):
    from cogs import role_grants_cog

    first, second = SimpleNamespace(id=1), SimpleNamespace(id=2)
    cog = RoleGrantsCog(SimpleNamespace(guilds=[first, second]))
    sweep = AsyncMock(side_effect=[ConnectionError(), 1])
    monkeypatch.setattr(role_grants_cog.role_grants_service, "sweep_expired", sweep)
    await cog._sweep_loop()
    assert [call.args[0] for call in sweep.await_args_list] == [first, second]


@pytest.mark.asyncio
async def test_temproles_shows_elapsed_timer_pending_discord_removal():
    cog = RoleGrantsCog(MagicMock())
    ctx = _ctx(_author(5), SimpleNamespace(id=1))
    role = SimpleNamespace(mention="<@&42>")
    expired = datetime(2020, 1, 1, tzinfo=timezone.utc)
    with patch(
        "cogs.role_grants_cog.role_grants_service.list_active_grants",
        AsyncMock(return_value=[(role, expired)]),
    ):
        await cog.temproles.callback(cog, ctx, None)
    sent = ctx.send.await_args.args[0]
    assert "1 awaiting removal" in sent and "5 minutes" in sent
    assert "<@&42> — expired" in sent and "no active temp roles" not in sent
    assert not ctx.send.await_args.kwargs["allowed_mentions"].roles


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["temp", "delete", "reaction"])
async def test_written_role_commands_refuse_duplicate_names_before_mutation(route):
    from cogs.role_cog import RoleCog

    roles = [SimpleNamespace(id=i, name="Game Night") for i in (10, 11)]
    ctx = _ctx(_author(5), SimpleNamespace(id=1, roles=roles))
    ctx.fetch_message = AsyncMock()
    with (
        patch("services.role_grants_service.grant_temp_role", new_callable=AsyncMock) as grant,
        patch("cogs.role_cog.launch_private", new_callable=AsyncMock) as launch,
        patch("services.reaction_role_service.bind_emoji", new_callable=AsyncMock) as bind,
    ):
        if route == "temp":
            await RoleGrantsCog.temprole.callback(None, ctx, MagicMock(), "1h", role="Game Night")
        elif route == "delete":
            await RoleCog.deleterole.callback(None, ctx, role="Game Night")
        else:
            await RoleCog.setup_reaction_roles.callback(None, ctx, 123, "⭐", role='"Game Night"')
    grant.assert_not_awaited()
    launch.assert_not_awaited()
    bind.assert_not_awaited()
    ctx.fetch_message.assert_not_awaited()
    assert "role ID" in ctx.send.await_args.args[0]
    assert not ctx.send.await_args.kwargs["allowed_mentions"].roles


@pytest.mark.asyncio
@pytest.mark.parametrize("argument", ["<@&222222222222222222>", "222222222222222222", "Other"])
async def test_temprole_resolves_exact_id_mention_or_unique_name(argument):
    first = SimpleNamespace(id=111111111111111111, name="Game Night")
    target = SimpleNamespace(id=222222222222222222, name="Game Night")
    if argument == "Other":
        target.name = argument
    guild = SimpleNamespace(
        id=1, me=MagicMock(), roles=[first, target],
        get_role={first.id: first, target.id: target}.get,
    )
    ctx = _ctx(_author(5), guild)
    member = MagicMock()
    with (
        patch("cogs.role_grants_cog.role_feasibility.evaluate_role", return_value=SimpleNamespace(ok=True)),
        patch("services.role_grants_service.grant_temp_role", new_callable=AsyncMock) as grant,
    ):
        grant.return_value = datetime(2030, 1, 1, tzinfo=timezone.utc)
        await RoleGrantsCog.temprole.callback(None, ctx, member, "1h", role=argument)
    grant.assert_awaited_once_with(guild, member, target, seconds=3600, actor_id=5)
    assert str(target.id) in ctx.send.await_args.args[0]
    assert not ctx.send.await_args.kwargs["allowed_mentions"].roles


@pytest.mark.asyncio
async def test_temprole_stale_id_does_not_match_a_numeric_name():
    named = SimpleNamespace(id=99, name="222222222222222222")
    guild = SimpleNamespace(id=1, roles=[named], get_role=lambda _rid: None)
    ctx = _ctx(_author(5), guild)
    with patch("services.role_grants_service.grant_temp_role", new_callable=AsyncMock) as grant:
        await RoleGrantsCog.temprole.callback(None, ctx, MagicMock(), "1h", role=named.name)
    grant.assert_not_awaited()
    assert "couldn't find" in ctx.send.await_args.args[0]


@pytest.mark.asyncio
async def test_quoted_name_cannot_disambiguate_different_targets():
    roles = [SimpleNamespace(id=1, name='"Game Night"'), SimpleNamespace(id=2, name="Game Night")]
    ctx = _ctx(_author(5), SimpleNamespace(id=1, roles=roles))
    with patch("services.role_grants_service.grant_temp_role", new_callable=AsyncMock) as grant:
        await RoleGrantsCog.temprole.callback(None, ctx, MagicMock(), "1h", role='"Game Night"')
    grant.assert_not_awaited()
    assert "role ID" in ctx.send.await_args.args[0]


@pytest.mark.asyncio
async def test_time_commands_refuse_normalized_collisions():
    from cogs.role_cog import RoleCog

    roles = [SimpleNamespace(id=1, name="Games"), SimpleNamespace(id=2, name="games")]
    ctx = _ctx(_author(5), SimpleNamespace(id=1, roles=roles))
    rows = [{"role_name": role.name} for role in roles]
    with (
        patch("cogs.role_cog.db.get_role_thresholds", AsyncMock(return_value=rows)),
        patch("services.role_automation.set_time_threshold", new_callable=AsyncMock) as set_rule,
        patch("services.role_automation.clear_time_threshold", new_callable=AsyncMock) as clear_rule,
    ):
        await RoleCog.setrole.callback(None, ctx, 1, role_name="Games")
        await RoleCog.unsetrole.callback(None, ctx, role_name="Games")
    set_rule.assert_not_awaited()
    clear_rule.assert_not_awaited()
    assert ctx.send.await_count == 2
