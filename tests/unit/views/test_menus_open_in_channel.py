"""By default a prefix command posts its menu in the channel."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from core.runtime import chat_panel_owners
from services import settings_resolution
from views import private_panel
from views.private_panel import PrivateExport, PrivateLauncher


@pytest.fixture(autouse=True)
def unset_server(monkeypatch):
    async def resolve(guild_id, subsystem, name, fallback):
        return fallback

    monkeypatch.setattr(settings_resolution, "resolve_value", resolve)
    chat_panel_owners.clear()


def member(actor=23, manage=True):
    return SimpleNamespace(
        id=actor, guild_permissions=discord.Permissions(manage_guild=manage)
    )


def context(manage=True):
    author = member(manage=manage)
    guild = SimpleNamespace(id=42, unavailable=False, get_member={23: author}.get)
    send = AsyncMock(return_value=SimpleNamespace(id=900, guild=None))
    return SimpleNamespace(guild=guild, author=author, send=send, channel=None)


def press(actor=23, message_id=900, ephemeral=False):
    it = MagicMock(spec=discord.Interaction)
    it.type = discord.InteractionType.component
    it.guild_id = 42
    it.user = member(actor)
    it.message = SimpleNamespace(
        id=message_id,
        flags=SimpleNamespace(ephemeral=ephemeral),
        attachments=[],
    )
    it.response.is_done.return_value = False
    it.response.send_message = AsyncMock()
    it.response.edit_message = AsyncMock()
    return it


async def test_the_menu_is_posted_for_everyone_without_a_button():
    ctx = context()
    panel = discord.ui.View()
    build = AsyncMock(return_value=(discord.Embed(title="Menu"), panel))
    await private_panel.launch_private(ctx, build, permission="manage_guild")
    sent = ctx.send.await_args.kwargs
    assert sent["embed"].title == "Menu" and sent["view"] is panel
    assert not isinstance(sent["view"], PrivateLauncher)
    assert "ephemeral" not in sent
    assert chat_panel_owners.owner_of(900) == 23
    assert build.await_args.args[0].user is ctx.author


async def test_without_the_permission_nothing_is_built():
    ctx = context(manage=False)
    build = AsyncMock()
    await private_panel.launch_private(ctx, build, permission="manage_guild")
    build.assert_not_awaited()
    assert "embed" not in ctx.send.await_args.kwargs


async def test_data_of_other_servers_stays_behind_the_button(monkeypatch):
    monkeypatch.setattr(private_panel, "is_platform_owner", lambda _: True)
    ctx = context()
    build = AsyncMock()
    await private_panel.launch_private(
        ctx, build, permission="platform_owner", always_private=True
    )
    build.assert_not_awaited()
    assert isinstance(ctx.send.await_args.kwargs["view"], PrivateLauncher)


async def test_an_export_is_attached_in_the_channel():
    ctx = context()
    build = AsyncMock(return_value=PrivateExport("here", "a.txt", b"x"))
    await private_panel.launch_private(ctx, build, permission="manage_guild")
    assert ctx.send.await_args.kwargs["file"].filename == "a.txt"


async def test_navigation_changes_the_owners_menu_in_place(monkeypatch):
    edit = AsyncMock()
    monkeypatch.setattr(private_panel, "safe_edit", edit)
    private_panel.remember_chat_panel(SimpleNamespace(id=900), 23)
    it = press()
    await private_panel.private_response(it, discord.Embed(), discord.ui.View())
    edit.assert_awaited_once()
    it.response.send_message.assert_not_awaited()


async def test_a_shared_or_foreign_post_is_never_changed(monkeypatch):
    from core.runtime import message_anchor_manager

    monkeypatch.setattr(
        message_anchor_manager, "get_by_message_id", AsyncMock(return_value=None)
    )
    private_panel.remember_chat_panel(SimpleNamespace(id=900), 23)
    assert not await private_panel.is_own_chat_panel(press(actor=24))
    assert not await private_panel.is_own_chat_panel(press(message_id=901))
    assert not await private_panel.is_own_chat_panel(press(ephemeral=True))


async def test_another_admin_cannot_redirect_a_channel_menu():
    from views.moderation.main_panel import ModPanelView
    from views.server_management.hub import ServerManagementHubView

    private_panel.remember_chat_panel(SimpleNamespace(id=900), 23)
    for view in (ServerManagementHubView, ModPanelView):
        it = press(actor=24)
        it.user.guild_permissions = discord.Permissions.all()
        assert not await view.interaction_check(MagicMock(), it)
        assert it.response.send_message.await_args.kwargs["ephemeral"]


async def test_an_earlier_menu_keeps_working_after_a_newer_one(monkeypatch):
    from core.runtime import message_anchor_manager
    from core.runtime.persistent_views import PersistentView

    monkeypatch.setattr(
        message_anchor_manager, "get_by_message_id", AsyncMock(return_value=None)
    )
    private_panel.remember_chat_panel(SimpleNamespace(id=900), 23)
    view = SimpleNamespace(FAIL_CLOSED_ON_MISSING_ANCHOR=True)
    assert await PersistentView.interaction_check(view, press())
    assert not await PersistentView.interaction_check(view, press(actor=24))


async def test_an_unreadable_setting_keeps_the_menu_private(monkeypatch):
    monkeypatch.setattr(
        settings_resolution, "resolve_value", AsyncMock(side_effect=OSError)
    )
    ctx = context()
    build = AsyncMock()
    await private_panel.launch_private(ctx, build, permission="manage_guild")
    build.assert_not_awaited()
    assert isinstance(ctx.send.await_args.kwargs["view"], PrivateLauncher)


async def test_later_pages_stop_when_access_is_lost():
    ctx = context()

    async def send(**_):
        ctx.guild.get_member = lambda _: None
        ctx.send.side_effect = None
        return SimpleNamespace(id=900, guild=None)

    ctx.send.side_effect = send
    build = AsyncMock(
        return_value=[(discord.Embed(title=t), None) for t in ("first", "secret")]
    )
    await private_panel.launch_private(ctx, build, permission="manage_guild")
    assert "secret" not in repr(ctx.send.await_args_list)


async def test_owner_diagnostics_do_not_replace_a_channel_menu(monkeypatch):
    from views.diagnostic import platform_panel

    monkeypatch.setattr(platform_panel, "is_platform_owner", lambda _: True)
    monkeypatch.setattr(
        platform_panel, "_dispatch", AsyncMock(return_value=discord.Embed())
    )
    edit = AsyncMock()
    monkeypatch.setattr(platform_panel, "safe_edit", edit)
    monkeypatch.setattr(platform_panel, "safe_defer", AsyncMock(return_value=True))
    select = SimpleNamespace(values=["findings"], view=None)
    it = press()
    it.followup.send = AsyncMock()
    await platform_panel._PlatformCategorySelect.callback(select, it)
    edit.assert_not_awaited()
    assert it.followup.send.await_args.kwargs["ephemeral"]


@pytest.mark.parametrize("command", ["platform_health", "platform_findings"])
async def test_the_owners_cross_server_report_keeps_the_button(monkeypatch, command):
    from cogs.diagnostic import platform_group
    from services import health_snapshot_service
    from services.health_contracts import HealthAudience

    monkeypatch.setattr(
        health_snapshot_service,
        "resolve_audience",
        AsyncMock(return_value=HealthAudience.PLATFORM_OWNER),
    )
    monkeypatch.setattr(
        health_snapshot_service, "collect_snapshot", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(platform_group, "build_health_embed", lambda _: discord.Embed())
    ctx = context()
    cog = SimpleNamespace(bot=None)
    await getattr(platform_group.PlatformCommandsMixin, command).callback(cog, ctx)
    assert isinstance(ctx.send.await_args.kwargs["view"], PrivateLauncher)
