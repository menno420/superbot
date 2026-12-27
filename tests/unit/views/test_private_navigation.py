"""Exercise the transport boundary with real Discord views and fake I/O."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from views.base import BaseView
from views.private_panel import defer_private_panel, private_response


def press(private=True, *, kind=discord.InteractionType.component, done=False):
    interaction = MagicMock()
    interaction.user.id = 42
    interaction.type = kind
    interaction.message.id = 67891234
    interaction.message.flags.ephemeral = private
    interaction.message.attachments = []
    interaction.response.type = (
        discord.InteractionResponseType.deferred_message_update if done else None
    )
    interaction.response.is_done.return_value = done
    edited = MagicMock(spec=discord.InteractionMessage)
    edited.id = interaction.message.id
    edited.edit = AsyncMock()
    interaction.response.edit_message = AsyncMock(
        return_value=SimpleNamespace(resource=edited)
    )
    interaction.response.send_message = AsyncMock()
    interaction.original_response = AsyncMock(return_value=edited)
    interaction.edit_original_response = AsyncMock(return_value=edited)
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.followup.edit_message = AsyncMock()
    return interaction


@pytest.mark.parametrize("done", [True, False])
@pytest.mark.parametrize(
    "kind", [discord.InteractionType.component, discord.InteractionType.modal_submit]
)
async def test_private_navigation_replaces_and_retires_old_screen(done, kind):
    click = press(kind=kind, done=done)
    old = BaseView(click.user)
    old.message = click.message
    view = BaseView(click.user)
    embed = discord.Embed(title="New screen")
    await private_response(click, embed, view)
    edit = click.edit_original_response if done else click.response.edit_message
    edit.assert_awaited_once_with(content=None, embed=embed, view=view, attachments=[])
    click.followup.send.assert_not_awaited()
    click.response.send_message.assert_not_awaited()
    click.followup.edit_message.assert_not_awaited()
    assert view.message is click.edit_original_response.return_value
    assert old.lost_message(old.message)
    assert not view.lost_message(view.message)
    await old.on_timeout()
    click.message.edit.assert_not_called()


@pytest.mark.parametrize("private", [False, None, MagicMock()])
@pytest.mark.parametrize("done", [True, False])
async def test_shared_or_unknown_visibility_never_edited(private, done):
    click = press(private, done=done)
    view = BaseView(click.user)
    await private_response(click, discord.Embed(), view)
    send = click.followup.send if done else click.response.send_message
    assert send.await_args.kwargs["ephemeral"] is True
    assert view.message is not click.message
    click.response.edit_message.assert_not_awaited()
    click.edit_original_response.assert_not_awaited()


async def test_thinking_response_is_separate():
    click = press(done=True)
    click.response.type = discord.InteractionResponseType.deferred_channel_message
    await private_response(click, discord.Embed(), BaseView(click.user))
    click.followup.send.assert_awaited_once()
    click.followup.edit_message.assert_not_awaited()


@pytest.mark.parametrize("private", [True, False])
async def test_defer_chooses_update_before_building(private):
    click = press(private)
    assert await defer_private_panel(click)
    click.response.defer.assert_awaited_once_with(ephemeral=True, thinking=not private)


async def test_role_create_and_back_share_one_message(monkeypatch):
    from views.roles import hub_panel

    monkeypatch.setattr(hub_panel, "member_has_perms_or_owner", lambda *a, **k: True)
    click = press()
    hub = hub_panel.RoleHubPanelView.for_actor(click.user)
    await hub.create_btn.callback(click)
    panel = click.response.edit_message.await_args.kwargs["view"]
    back = next(i for i in panel.children if i.custom_id == "role:create:back")
    again = press(done=True)
    await back.callback(again)
    assert again.edit_original_response.await_args.kwargs["view"] is hub
    click.response.send_message.assert_not_awaited()
    again.followup.send.assert_not_awaited()


async def test_setup_template_cancel_returns_to_picker():
    from views.setup.template_picker import TemplatePickerView

    click = press()
    picker = TemplatePickerView(click.user)
    select = picker.children[0]
    select._values = [select.options[0].value]
    await select.callback(click)
    config = click.response.edit_message.await_args.kwargs["view"]
    again = press()
    await config._cancel.callback(again)
    assert isinstance(
        again.response.edit_message.await_args.kwargs["view"], TemplatePickerView
    )
    again.response.send_message.assert_not_awaited()


@pytest.mark.parametrize("private", [False, True])
async def test_games_farm_collect_shop_and_return(monkeypatch, private):
    from cogs import help_cog
    from services import governance_service
    from utils.farm import FarmState
    from views.farm import menu
    from views.games import hub, menu_picture

    click = press(private, done=True)
    click.message.webhook_id = None
    games = hub.GamesHubView(click.user)
    farm = next(i for i in games.children if i.custom_id == "games:open:farm")
    state = FarmState(3, 5, 0, 2)
    monkeypatch.setattr(
        menu, "_panel_data", AsyncMock(return_value=(state, 50, 20, None))
    )
    collect = AsyncMock(
        return_value=SimpleNamespace(success=True, message="Collected", xp_note=None)
    )
    monkeypatch.setattr(menu.farm_workflow, "collect", collect)
    monkeypatch.setattr(
        governance_service,
        "resolve_visibility",
        AsyncMock(return_value=SimpleNamespace(visible_subsystems={"farm"})),
    )
    monkeypatch.setattr(menu_picture, "put_above", AsyncMock())
    farm_cog = SimpleNamespace(
        build_help_menu_view=AsyncMock(
            return_value=await menu.open_farm_panel(click.user, 5)
        )
    )
    games_cog = SimpleNamespace(
        build_help_menu_view=AsyncMock(return_value=(discord.Embed(), games))
    )
    monkeypatch.setattr(
        help_cog,
        "_cog_for_subsystem",
        lambda _bot, key: {"farm": farm_cog, "games": games_cog}[key],
    )
    if not private:
        from core.runtime import message_anchor_manager

        projection = help_cog.HelpProjection.registry_defaults("user")
        home = help_cog.HelpCategoryView(projection=projection)
        monkeypatch.setattr(
            help_cog, "_resolve_projection", AsyncMock(return_value=projection)
        )
        monkeypatch.setattr(
            help_cog, "build_help_home", AsyncMock(return_value=(discord.Embed(), home))
        )
        monkeypatch.setattr(message_anchor_manager, "get", AsyncMock(return_value=None))
        monkeypatch.setattr(message_anchor_manager, "upsert", AsyncMock())
        ctx = MagicMock(
            author=click.user, prefix="!", send=AsyncMock(return_value=click.message)
        )
        await help_cog.HelpCog.help_command.callback(help_cog.HelpCog(ctx.bot), ctx)
        category = ctx.send.await_args.kwargs["view"]
        select = next(i for i in category.children if isinstance(i, discord.ui.Select))
        choose = press(False)
        choose.message = click.message
        choose.data = {"values": ["games"]}
        await select.callback(choose)
        assert choose.response.edit_message.await_args.kwargs["view"] is games
        choose.response.send_message.assert_not_awaited()
    await farm.callback(click)
    for action in ("collect_btn", "shop_btn", "back_btn", "nav:hub:games"):
        click.followup.send.assert_not_awaited()
        screen = click.edit_original_response.await_args.kwargs["view"]
        button = (
            getattr(screen, action)
            if ":" not in action
            else next(i for i in screen.children if i.custom_id == action)
        )
        click = press(private, done=True)
        click.message.webhook_id = None
        await button.callback(click)
    assert click.edit_original_response.await_args.kwargs["view"] is games
    collect.assert_awaited_once_with(42, 5)
