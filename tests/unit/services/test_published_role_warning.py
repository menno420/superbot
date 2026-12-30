"""Private advisories only. A warning must never mutate a posted role choice."""

from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import reaction_role_service as service
from services import server_logging as logs
from views.roles import diagnostics_panel as diagnostics


@pytest.fixture
def published(monkeypatch):
    guild = NS(
        id=1,
        owner_id=3,
        me=NS(id=2, guild_permissions=discord.Permissions(administrator=True)),
        default_role=NS(id=1),
    )
    channel = MagicMock(spec=discord.TextChannel)
    channel.guild = guild
    channel.id = 42
    channel.permissions_for.return_value.view_channel = False
    channel.overwrites_for.return_value.view_channel = False
    channel.overwrites = {}
    channel.send = AsyncMock()
    guild.get_channel = lambda cid: channel if cid == channel.id else None
    before = NS(id=7, guild=guild, name="Staff", permissions=discord.Permissions(manage_roles=True))
    after = NS(
        id=7, guild=guild, name="Staff",
        permissions=discord.Permissions(manage_roles=True, ban_members=True),
    )
    guild.get_role = lambda rid: after if rid == 7 else None
    monkeypatch.setattr(logs, "_COUNTERS", {})
    monkeypatch.setattr(logs, "is_enabled", AsyncMock(return_value=True))
    monkeypatch.setattr(logs, "resolve_log_channel", AsyncMock(return_value=channel))
    monkeypatch.setattr(service.menus_db, "posted_role_ids", AsyncMock(return_value={7}))
    monkeypatch.setattr(service, "list_bindings", AsyncMock(return_value=[{"role_id": 7}] * 2))
    return before, after, channel


@pytest.mark.parametrize("source", ["both", "menus", "reactions"])
async def test_one_notice_per_change_even_if_strongest_power_unchanged(published, source):
    from cogs.role_cog import RoleCog

    before, after, channel = published
    if source == "menus":
        service.list_bindings.return_value = []
    if source == "reactions":
        service.menus_db.posted_role_ids.return_value = set()
    await RoleCog.on_guild_role_update(NS(bot=NS(get_guild=lambda _: after.guild)), before, after)
    logs.resolve_log_channel.assert_awaited_once_with(after.guild, "audit")
    channel.send.assert_awaited_once()
    kwargs = channel.send.await_args.kwargs
    body = kwargs["embed"].description
    assert "can ban members" in body and "can manage roles" not in body
    assert "remains active" in body and "ID 7" in body
    assert kwargs["allowed_mentions"].to_dict() == discord.AllowedMentions.none().to_dict()


async def test_losses_names_and_ordinary_permissions_do_not_read_posts(published):
    before, after, channel = published
    await service.warn_staff_gain(NS(get_guild=lambda _: after.guild), after, before)
    before.permissions = discord.Permissions.none()
    after.permissions = discord.Permissions(send_messages=True)
    after.name = "Admin"
    await service.warn_staff_gain(NS(get_guild=lambda _: after.guild), before, after)
    service.menus_db.posted_role_ids.assert_not_awaited()
    channel.send.assert_not_awaited()


@pytest.mark.parametrize(
    "reason", ["disabled", "shared", "moderator", "missing", "stale", "gone",
               "unpublished", "reverted", "db"]
)
async def test_no_delivery_when_unproven(published, reason):
    before, after, channel = published
    guild = after.guild
    if reason == "disabled":
        logs.is_enabled.return_value = False
    elif reason == "shared":
        channel.permissions_for.return_value.view_channel = True
    elif reason == "moderator":
        target = MagicMock(id=83, permissions=discord.Permissions(manage_roles=True))
        target.guild_permissions = None
        channel.overwrites = {target: discord.PermissionOverwrite(view_channel=True)}
    elif reason == "missing":
        logs.resolve_log_channel.return_value = None
    elif reason == "stale":
        guild.get_channel = lambda _: None
    elif reason == "gone":
        guild.get_role = lambda _: None
    elif reason == "unpublished":
        service.list_bindings.return_value = []
        service.menus_db.posted_role_ids.return_value = {8}
    elif reason == "reverted":
        guild.get_role = lambda _: before
    elif reason == "db":
        service.menus_db.posted_role_ids.side_effect = RuntimeError("offline")
    await service.warn_staff_gain(NS(get_guild=lambda _: after.guild), before, after)
    channel.send.assert_not_awaited()


async def test_current_private_warning_admin_only_and_deduplicated(published):
    before, after, _ = published
    guild = after.guild
    bindings = [{"role_id": 7}] * 2
    actor = NS(guild_permissions=discord.Permissions(manage_roles=True))
    guild.get_member = lambda _: actor
    assert not await diagnostics._published_warning(guild, 4, bindings)
    actor.guild_permissions.administrator = True
    text = await diagnostics._published_warning(guild, 4, bindings)
    assert text.count("ID 7") == 1 and "can manage roles" in text
    service.list_bindings.assert_not_awaited()

    async def lose_admin(_guild_id):
        actor.guild_permissions.administrator = False
        return {7}

    service.menus_db.posted_role_ids.side_effect = lose_admin
    assert not await diagnostics._published_warning(guild, 4, bindings)
    service.menus_db.posted_role_ids.side_effect = None
    actor.guild_permissions.administrator = True
    after.permissions = discord.Permissions.none()
    assert not await diagnostics._published_warning(guild, 4, bindings)
    service.menus_db.posted_role_ids.side_effect = RuntimeError("offline")
    assert "try again" in await diagnostics._published_warning(guild, 4, bindings)
    guild.get_member = lambda _: None
    assert not await diagnostics._published_warning(guild, 4, bindings)


async def test_old_hub_diagnostics_use_private_navigation(monkeypatch):
    from views.roles import main_panel

    ctx = NS(author=NS(id=4))
    panel = NS(build_embed=AsyncMock(return_value=discord.Embed()))
    monkeypatch.setattr(diagnostics, "DiagnosticsPanel", lambda ctx, parent: panel)
    monkeypatch.setattr(main_panel, "interaction_is_admin", lambda interaction: True)
    monkeypatch.setattr(main_panel, "private_response", AsyncMock())
    interaction = NS(response=NS(edit_message=AsyncMock()))
    await main_panel.RoleHubView.diagnostics_btn(NS(ctx=ctx), interaction, None)
    main_panel.private_response.assert_awaited_once_with(interaction, panel.build_embed.return_value, panel)
    interaction.response.edit_message.assert_not_awaited()


@pytest.mark.parametrize("flag", [
    "view_audit_log", "manage_events", "manage_expressions",
    "view_guild_insights", "view_creator_monetization_analytics", "pin_messages",
])
async def test_sensitive_role_needs_consent_and_a_private_warning(published, flag):
    from utils.role_menu_draft import DraftRole
    from views.roles.role_menu_publish import staff_approval

    before, after, channel = published
    before.permissions = discord.Permissions.none()
    after.permissions = discord.Permissions(**{flag: True})
    after.name = "Blue"
    approval = staff_approval(after.guild, DraftRole(after.name, after.id))
    assert approval and approval.permissions == after.permissions.value
    await service.warn_staff_gain(NS(get_guild=lambda _: after.guild), before, after)
    assert approval.warning in channel.send.await_args.kwargs["embed"].description


async def test_reconnect_during_destination_lookup_discards_stale_channel(published):
    from cogs.role_cog import RoleCog

    before, after, channel = published
    bot = NS(get_guild=MagicMock(return_value=after.guild))

    async def reconnect(guild, kind):
        # Both guild.get_channel and channel.guild still reference the old cache.
        bot.get_guild.return_value = NS(id=guild.id)
        return channel

    logs.resolve_log_channel.side_effect = reconnect
    await RoleCog.on_guild_role_update(NS(bot=bot), before, after)
    logs.resolve_log_channel.assert_awaited_once()
    channel.send.assert_not_awaited()


async def test_gateway_replay_and_later_regain(published):
    before, after, channel = published
    bot = NS(get_guild=lambda _: after.guild)
    await service.warn_staff_gain(bot, before, after)
    # discord.py copies the cached role before applying each update.
    await service.warn_staff_gain(bot, after, after)
    channel.send.assert_awaited_once()
    after.guild.get_role = lambda _: before
    await service.warn_staff_gain(bot, after, before)
    after.guild.get_role = lambda _: after
    await service.warn_staff_gain(bot, before, after)
    assert channel.send.await_count == 2
