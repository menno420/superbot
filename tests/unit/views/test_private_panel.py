"""Integration at the Discord command, access and delivery boundaries."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from cogs.automod_cog import Automod
from cogs.image_moderation_cog import ImageModeration
from views.private_panel import PrivateLauncher, privileged


def click(actor=23, guild=42, allowed=True):
    it = MagicMock(spec=discord.Interaction, id=707, guild_id=guild)
    it.user = SimpleNamespace(
        id=actor, guild_permissions=discord.Permissions(manage_guild=allowed)
    )
    it.guild = SimpleNamespace(
        id=guild, unavailable=False, get_member={actor: it.user}.get
    )
    it.response.is_done.return_value = False
    it.response.defer = AsyncMock()
    it.response.send_message = AsyncMock()
    it.response.edit_message = AsyncMock()
    it.edit_original_response = AsyncMock()
    return it


@pytest.mark.usefixtures("hidden_menus")
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "command", [Automod.automod_status, ImageModeration.imagemod_status]
)
async def test_prefix_reads_nothing_until_authorized_private_click(command):
    it = click()
    ctx = SimpleNamespace(guild=it.guild, author=it.user, send=AsyncMock())
    panel = MagicMock(spec=discord.ui.View)
    panel.message = None
    build = AsyncMock(return_value=(discord.Embed(title="sensitive"), panel))
    cog = SimpleNamespace(build_help_menu_view=build)
    await command.callback(cog, ctx)
    launch = ctx.send.await_args.kwargs["view"]
    assert isinstance(launch, PrivateLauncher)
    assert set(ctx.send.await_args.kwargs) == {"view"}
    assert "sensitive" not in repr(ctx.send.await_args)
    for denied in [click(actor=24), click(guild=43), click(allowed=False)]:
        await launch.open_panel.callback(denied)
        assert denied.response.send_message.await_args.kwargs["ephemeral"]
    expired = click()
    expired.response.is_done.return_value = True
    await launch.open_panel.callback(expired)
    build.assert_not_awaited()
    await launch.open_panel.callback(it)
    it.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    build.assert_awaited_once_with(it)
    assert it.edit_original_response.await_args.kwargs["embed"].title == "sensitive"
    assert panel.message == it.edit_original_response.return_value
    it.response.edit_message.assert_not_awaited()
    ctx.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_failure_after_defer_never_replaces_public_launcher():
    it = click()
    ctx = SimpleNamespace(guild=it.guild, author=it.user, send=AsyncMock())
    view = PrivateLauncher(
        ctx, AsyncMock(side_effect=RuntimeError("private")), "manage_guild"
    )
    with pytest.raises(RuntimeError):
        await view.open_panel.callback(it)
    it.response.edit_message.assert_not_awaited()
    assert it.edit_original_response.await_args.kwargs == {
        "content": "Could not open this panel. Please try again."
    }
    ctx.send.assert_not_awaited()


def test_help_privacy_uses_registered_access_tiers():
    for key in (
        "admin",
        "automod",
        "image_moderation",
        "security",
        "settings",
        "cleanup",
        "server_management",
    ):
        assert privileged(key), key
    for key in ("economy", "games", "utility"):
        assert not privileged(key), key


async def test_back_to_admin_checks_current_access_before_build_and_sends_privately(
    monkeypatch,
):
    from cogs import help_cog
    from views import navigation

    it = click()
    it.message.flags.ephemeral = False
    it.followup.send = AsyncMock()
    projection = MagicMock()
    projection.is_hub_advertised.side_effect = [False, True]
    monkeypatch.setattr(
        help_cog, "_resolve_projection", AsyncMock(return_value=projection)
    )
    panel = discord.ui.View()
    builder = AsyncMock(return_value=(discord.Embed(title="only for admin"), panel))
    monkeypatch.setattr(
        help_cog,
        "_cog_for_subsystem",
        lambda *_: SimpleNamespace(build_help_menu_view=builder),
    )
    source = discord.ui.View()
    navigation.attach_back_button(
        source,
        label="Admin",
        custom_id="nav:hub:admin",
        parent_builder=navigation._make_hub_opener("admin"),
    )
    await source.children[0].callback(it)
    builder.assert_not_awaited()
    assert it.followup.send.await_args.kwargs["ephemeral"]
    it.response.is_done.side_effect = [False, True]
    await source.children[0].callback(it)
    builder.assert_awaited_once()
    assert it.followup.send.await_args.kwargs["view"] is panel
    assert it.followup.send.await_args.kwargs["ephemeral"]
    it.edit_original_response.assert_not_awaited()


@pytest.mark.usefixtures("hidden_menus")
@pytest.mark.parametrize("name", ["word_cmd", "word_list", "word_menu"])
async def test_word_list_never_sent_to_the_channel(name):
    from cogs.cleanup_cog import Cleanup

    it = click()
    ctx = SimpleNamespace(guild=it.guild, author=it.user, send=AsyncMock())
    cog = SimpleNamespace(
        build_word_menu=AsyncMock(), _word_cache={it.guild_id: ["confidential"]}
    )
    await getattr(Cleanup, name).callback(cog, ctx)
    launch = ctx.send.await_args.kwargs["view"]
    assert isinstance(launch, PrivateLauncher)
    assert "confidential" not in repr(ctx.send.await_args)
    await launch.open_panel.callback(it)
    cog.build_word_menu.assert_not_awaited()
    assert it.response.send_message.await_args.kwargs["ephemeral"]


async def test_public_ai_anchor_cannot_edit_via_live_view_or_restart_router():
    from views.ai.panel import AIPanelView, handle_ai_interaction

    it = click()
    it.user.guild_permissions.administrator = True
    it.message.flags.ephemeral = False
    assert not await AIPanelView().interaction_check(it)
    assert it.response.send_message.await_args.kwargs["ephemeral"]
    it.response.send_message.reset_mock()
    await handle_ai_interaction(it, "settings", None, "qa")
    assert it.response.send_message.await_args.kwargs["ephemeral"]
    it.response.edit_message.assert_not_awaited()


async def test_worker_buffer_is_owner_only_on_all_entry_paths(monkeypatch):
    from cogs import diagnostic_cog
    from views import private_panel
    from views.diagnostic import hub_panel

    raw = AsyncMock(return_value=discord.Embed(title="restricted"))
    for module in (hub_panel, diagnostic_cog):
        monkeypatch.setattr(module, "build_query_logs_embed", raw)
    for module in (hub_panel, private_panel):
        monkeypatch.setattr(module, "is_platform_owner", lambda actor: actor == 99)
    cog = diagnostic_cog.DiagnosticCog(MagicMock())
    for actor in [23, 99]:
        it = click(actor=actor)
        it.user.guild_permissions.administrator = True
        ctx = SimpleNamespace(guild=it.guild, author=it.user, send=AsyncMock())
        for cmd in (cog.query_logs, cog.recent_errors):
            await cmd.callback(cog, ctx)
            assert "embed" not in ctx.send.await_args.kwargs
            launch = ctx.send.await_args.kwargs["view"]
            await launch.open_panel.callback(it)
        await hub_panel._DiagnosticsHubView(it.user).btn_errors.callback(it)
        it.response.edit_message.assert_not_awaited()
        if actor == 23:
            raw.assert_not_awaited()
            assert it.response.send_message.await_args.kwargs["ephemeral"]
        else:
            assert raw.await_count == 3
            assert it.response.defer.await_count == 3
            assert all(
                c.kwargs == dict(ephemeral=True, thinking=True)
                for c in it.response.defer.await_args_list
            )
            assert it.edit_original_response.await_count == 3


@pytest.mark.usefixtures("hidden_menus")
async def test_pending_drafts_use_private_followups_only_after_authorization(
    monkeypatch,
):
    from cogs.btd6 import _builders, _unified

    it = click()
    ctx = SimpleNamespace(guild=it.guild, author=it.user, send=AsyncMock())
    panels = [
        (discord.Embed(title=name), discord.ui.View()) for name in ("first", "second")
    ]
    builder = AsyncMock(return_value=panels)
    monkeypatch.setattr(_builders, "build_pending_review_payload", builder)
    await _unified.strat_pending_prefix.callback(ctx, 5)
    launch = ctx.send.await_args.kwargs["view"]
    await launch.open_panel.callback(click(allowed=False))
    builder.assert_not_awaited()
    it.followup.send = AsyncMock()
    await launch.open_panel.callback(it)
    assert it.edit_original_response.await_args.kwargs["embed"].title == "first"
    assert it.followup.send.await_args.kwargs["embed"].title == "second"
    assert it.followup.send.await_args.kwargs["ephemeral"]
    ctx.send.assert_awaited_once()


@pytest.mark.usefixtures("hidden_menus")
@pytest.mark.asyncio
async def test_private_export_reauthorizes_before_query_and_sends_only_to_clicker(
    monkeypatch,
):
    from cogs import ai_review_cog as ai

    it = click()
    ctx = SimpleNamespace(guild=it.guild, author=it.user, send=AsyncMock())
    query = AsyncMock(return_value=[{"question": "private sample"}])
    monkeypatch.setattr(ai.review, "export", query)
    await ai.AIReviewCog.aireview_export.callback(None, ctx)
    launch = ctx.send.await_args.kwargs["view"]
    assert set(ctx.send.await_args.kwargs) == {"view"}
    for denied in (click(actor=24), click(allowed=False), click(guild=10)):
        await launch.open_panel.callback(denied)
    query.assert_not_awaited()
    await launch.open_panel.callback(it)
    it.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    file = it.edit_original_response.await_args.kwargs["attachments"][0]
    assert b"private sample" in file.fp.read()
    assert "private sample" not in repr(ctx.send.await_args)
    ctx.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_review_poster_rechecks_overrides_before_each_post(monkeypatch):
    from cogs import ai_review_cog as ai

    guild = SimpleNamespace(
        id=42, me=SimpleNamespace(id=4), owner_id=2, roles=[], default_role=object()
    )
    channel = MagicMock(spec=discord.TextChannel)
    channel.guild = guild
    channel.send = AsyncMock()
    channel.permissions_for.return_value.view_channel = False
    channel.overwrites_for.return_value.view_channel = False
    channel.overwrites = {}
    monkeypatch.setattr(ai, "resolve_settings_channel", AsyncMock(return_value=channel))
    monkeypatch.setattr(
        ai, "_build_entry_embed", lambda payload: discord.Embed(title="sensitive")
    )
    cog = SimpleNamespace(bot=SimpleNamespace(get_guild=lambda i: guild))
    post = ai.AIReviewCog._on_review_logged
    await post(cog, guild_id=42)
    channel.send.assert_awaited_once()
    channel.permissions_for.return_value.view_channel = True
    await post(cog, guild_id=42)
    channel.permissions_for.return_value.view_channel = False
    channel.overwrites = {
        MagicMock(id=9): discord.PermissionOverwrite(view_channel=True)
    }
    await post(cog, guild_id=42)
    channel.send.assert_awaited_once()


@pytest.mark.usefixtures("hidden_menus")
@pytest.mark.asyncio
async def test_modlogs_requires_current_capability_before_read(monkeypatch):
    from cogs import moderation_cog as mod

    it = click()
    ctx = SimpleNamespace(guild=it.guild, author=it.user, send=AsyncMock())
    logs = AsyncMock(
        return_value=[
            dict(
                action="warn",
                timestamp="today",
                moderator_id=12,
                reason="private sample",
            )
        ]
    )
    monkeypatch.setattr("utils.db.get_mod_logs", logs)
    monkeypatch.setattr(
        "core.runtime.ui_permissions.can_reopen_moderation",
        AsyncMock(side_effect=[False, True, True]),
    )
    await mod.ModerationCog.modlogs.callback(
        None, ctx, SimpleNamespace(id=17, display_name="example")
    )
    launcher = ctx.send.await_args.kwargs["view"]
    await launcher.open_panel.callback(click())
    logs.assert_not_awaited()
    await launcher.open_panel.callback(it)
    logs.assert_awaited_once_with(17, 42, limit=10)
    assert (
        "private sample"
        in it.edit_original_response.await_args.kwargs["embed"].fields[0].value
    )
    assert "private sample" not in repr(ctx.send.await_args)
    ctx.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_worker_logging_cannot_be_changed_by_server_admin(monkeypatch):
    from cogs import admin_cog
    from cogs.admin import cog_manager

    it = click()
    it.user.guild_permissions.administrator = True
    ctx = SimpleNamespace(author=it.user, send=AsyncMock())
    for module in (admin_cog, cog_manager):
        monkeypatch.setattr(module, "is_platform_owner", lambda uid: False)
    logger = MagicMock()
    monkeypatch.setattr(
        admin_cog, "logging", SimpleNamespace(DEBUG=10, getLogger=lambda: logger)
    )
    await admin_cog.AdminCog.set_log_level.callback(None, ctx, "DEBUG")
    assert "owner" in ctx.send.await_args.args[0]
    await cog_manager._LogLevelModal(None).on_submit(it)
    assert it.response.send_message.await_args.kwargs["ephemeral"]
    logger.setLevel.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["panel", "export", "removed"])
async def test_report_access_lost_while_loading(kind):
    from views.private_panel import PrivateExport

    it = click()
    ctx = SimpleNamespace(guild=it.guild, author=it.user, send=AsyncMock())
    current = {23: it.user}
    it.guild.get_member = current.get
    it.followup.send = AsyncMock()

    async def build(_):
        if kind == "removed":
            current.clear()
        else:
            current[23] = click(allowed=False).user
        if kind == "export":
            return PrivateExport("secret", "private.txt", b"secret")
        return discord.Embed(title="secret"), None

    await PrivateLauncher(ctx, build, "manage_guild").open_panel.callback(it)
    it.edit_original_response.assert_awaited_once()
    assert set(it.edit_original_response.await_args.kwargs) == {"content"}
    assert "secret" not in repr(it.edit_original_response.await_args)
    it.followup.send.assert_not_awaited()
    ctx.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_permission_lost_after_first_private_page_stops_remaining_pages():
    it = click()
    ctx = SimpleNamespace(guild=it.guild, author=it.user, send=AsyncMock())
    current = {23: it.user}
    it.guild.get_member = current.get
    it.followup.send = AsyncMock()

    async def first_page(**kwargs):
        assert kwargs["embed"].title == "first"
        current[23] = click(allowed=False).user

    it.edit_original_response.side_effect = first_page
    build = AsyncMock(
        return_value=[
            (discord.Embed(title="first"), None),
            (discord.Embed(title="secret"), None),
        ]
    )
    await PrivateLauncher(ctx, build, "manage_guild").open_panel.callback(it)
    it.edit_original_response.assert_awaited_once()
    assert "embed" not in it.followup.send.await_args.kwargs
    it.followup.send.assert_awaited_once()
    assert it.followup.send.await_args.kwargs["ephemeral"]
    ctx.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_failed_panel_delivery_resolves_private_defer_without_public_retry():
    it = click()
    ctx = SimpleNamespace(guild=it.guild, author=it.user, send=AsyncMock())
    it.edit_original_response.side_effect = [RuntimeError("delivery"), None]
    build = AsyncMock(return_value=(discord.Embed(title="secret"), None))
    with pytest.raises(RuntimeError, match="delivery"):
        await PrivateLauncher(ctx, build, "manage_guild").open_panel.callback(it)
    build.assert_awaited_once()
    assert it.edit_original_response.await_count == 2
    assert it.edit_original_response.await_args.kwargs == {
        "content": "Could not open this panel. Please try again."
    }
    ctx.send.assert_not_awaited()
    it.response.edit_message.assert_not_awaited()


async def test_inventory_back_checks_mining_as_a_subsystem(monkeypatch):
    from cogs import help_cog
    from views import navigation

    it = click()
    projection = MagicMock()
    projection.is_hub_advertised.return_value = False
    projection.is_subsystem_advertised.side_effect = [True, False]
    resolve = AsyncMock(return_value=projection)
    monkeypatch.setattr(help_cog, "_resolve_projection", resolve)
    panel = discord.ui.View()
    builder = AsyncMock(return_value=(discord.Embed(title="Mining"), panel))
    monkeypatch.setattr(
        help_cog,
        "_cog_for_subsystem",
        lambda *_: SimpleNamespace(build_help_menu_view=builder),
    )
    back = navigation._make_hub_opener("mining")
    assert (await back(it))[1] is panel
    with pytest.raises(PermissionError):
        await back(it)
    assert resolve.await_count == 2
    projection.is_subsystem_advertised.assert_called_with("mining")
    projection.is_hub_advertised.assert_not_called()
    builder.assert_awaited_once_with(it)


@pytest.mark.usefixtures("hidden_menus")
@pytest.mark.asyncio
@pytest.mark.parametrize("surface", ["prefix", "modal"])
@pytest.mark.parametrize("change", ["native", "delegated", "left", "unchanged"])
async def test_history_rechecks_current_roles_after_loading(
    monkeypatch, surface, change
):
    from cogs import moderation_cog as mod
    from services import governance_service
    from views.moderation import modals

    it = click()
    actor = it.user
    actor.roles = [SimpleNamespace(id=12)]
    actor.guild_permissions.manage_roles = change == "native"
    subject = SimpleNamespace(id=17, display_name="Test member")

    async def resolve(context, capability):
        assert capability == "moderation.log.view"
        allowed = change != "native" and 12 in context.role_ids
        return SimpleNamespace(allowed=allowed, reason="test")

    async def lookup(*args, **kwargs):
        if change != "unchanged":
            replacement = SimpleNamespace(
                id=actor.id, guild_permissions=discord.Permissions.none(), roles=[]
            )
            it.guild.get_member = lambda _: None if change == "left" else replacement
        return [
            dict(action="warn", timestamp="today", moderator_id=7, reason="private")
        ]

    monkeypatch.setattr(governance_service, "resolve_execution", resolve)
    read = AsyncMock(side_effect=lookup)
    monkeypatch.setattr("utils.db.get_mod_logs", read)
    if surface == "prefix":
        ctx = SimpleNamespace(guild=it.guild, author=it.user, send=AsyncMock())
        await mod.ModerationCog.modlogs.callback(None, ctx, subject)
        await ctx.send.await_args.kwargs["view"].open_panel.callback(it)
        sent = it.edit_original_response
    else:
        sent = AsyncMock()
        monkeypatch.setattr(modals, "safe_followup", sent)
        monkeypatch.setattr(modals, "_parse_member", lambda *_: subject)
        await modals._ModLogsModal().on_submit(it)
        assert sent.await_args.kwargs["ephemeral"]
    read.assert_awaited_once()
    sent.assert_awaited_once()
    embed = sent.await_args.kwargs.get("embed")
    assert bool(embed and embed.fields) == (change == "unchanged")
