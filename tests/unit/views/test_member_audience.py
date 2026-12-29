"""Cross-screen checks with synthetic guilds. No Discord or provider calls."""

from collections import defaultdict
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

import control_api
from cogs.utility_cog import _RemindModal
from services import ai_permission_service as limits
from services import change_history
from services.help_projection import HelpProjection
from views.profile import menu


def _press():
    guild = MagicMock(id=41)
    actor = MagicMock(spec=discord.Member, id=22, guild=guild, roles=[])
    return MagicMock(
        guild=guild,
        guild_id=guild.id,
        user=actor,
        channel=MagicMock(id=73),
        channel_id=73,
        message=SimpleNamespace(flags=SimpleNamespace(ephemeral=True)),
        response=AsyncMock(),
        edit_original_response=AsyncMock(),
    )


async def test_old_favorite_checks_again_and_an_adjacent_route_still_opens(monkeypatch):
    press = _press()
    available = HelpProjection.registry_defaults("user")
    restricted = replace(
        available,
        subsystems=tuple(d for d in available.subsystems if d.key != "fishing"),
    )
    project = AsyncMock(side_effect=[available, restricted, restricted, available])
    monkeypatch.setattr(menu, "project_help", project)
    monkeypatch.setattr(menu, "safe_defer", AsyncMock(return_value=True))
    notice = AsyncMock()
    monkeypatch.setattr(menu, "safe_followup", notice)
    # Load the Help facade before replacing its route dependency. It re-exports
    # the original callable for other journeys.
    from cogs import help_cog

    monkeypatch.setattr(help_cog, "_attach_back_to_help_button", MagicMock())
    route = AsyncMock(return_value=(discord.Embed(), discord.ui.View()))
    monkeypatch.setattr("cogs.help.route.open_route", route)
    picker = menu.Picker("open", "Favorites", await menu.catalog(press), 0)
    assert "game:fishing" in [o.value for o in picker.options]
    picker._values = ["game:fishing"]
    await picker.callback(press)
    assert notice.await_args.kwargs["ephemeral"]
    route.assert_not_awaited()
    press.edit_original_response.assert_not_awaited()
    picker._values = ["game:mining"]
    await picker.callback(press)
    assert route.await_args.args[0].target == "mining"
    picker._values = ["game:fishing"]
    await picker.callback(press)
    assert route.await_args.args[0].target == "fishing"
    assert press.edit_original_response.await_count == 2


async def test_cancel_reset_returns_to_editing_without_writing(monkeypatch):
    press = _press()
    view = menu.ConfirmReset(press.user)
    show = AsyncMock()
    save = AsyncMock()
    monkeypatch.setattr(menu, "show_menu", show)
    monkeypatch.setattr(menu, "save", save)
    assert await view.interaction_check(press)
    await view.no.callback(press)
    show.assert_awaited_once_with(press, editing=True)
    save.assert_not_awaited()
    press.guild_id = 42
    assert not await view.interaction_check(press)
    press.guild_id = 41
    press.message.flags.ephemeral = False
    assert not await view.interaction_check(press)


@pytest.mark.parametrize("changed", ["user", "channel", None])
async def test_reminder_form_explains_delivery_before_scheduling(monkeypatch, changed):
    press = _press()
    modal = _RemindModal(press.user, press.channel)
    assert "channel" in modal.message.label
    modal.minutes._value = "10"
    modal.message._value = "synthetic note"
    if changed == "user":
        press.user = MagicMock(id=23)
    elif changed == "channel":
        press.channel_id = 74
    add = AsyncMock(return_value=True)
    monkeypatch.setattr("services.reminder_service.reminders.add", add)
    await modal.on_submit(press)
    answer = press.response.send_message.await_args
    assert answer.kwargs["ephemeral"]
    assert "synthetic note" not in answer.args[0]
    if changed:
        add.assert_not_awaited()
    else:
        assert add.await_args.args[:3] == (41, 73, 22)
        assert "channel" in answer.args[0]
        assert "DM" in answer.args[0]


async def test_history_checks_current_server_and_member_on_every_read(monkeypatch):
    press = _press()
    admin = press.user
    admin.guild_permissions.administrator = True
    second = MagicMock(id=42)
    second.get_member.return_value = None
    press.guild.get_member.return_value = admin
    bot = MagicMock()
    bot.get_guild.side_effect = {41: press.guild, 42: second}.get
    request = SimpleNamespace(
        headers={"Authorization": "Bearer synthetic"},
        app={"bot": bot},
        query={"guild_id": "41", "user_id": "22"},
    )
    monkeypatch.setenv("CONTROL_API_TOKEN", "synthetic")
    entries = AsyncMock(return_value={"entries": []})
    monkeypatch.setattr(change_history, "entries", entries)
    read = control_api._history_get_handler
    assert (await read(request)).status == 200
    request.query["guild_id"] = "42"
    assert (await read(request)).status == 403
    request.query["guild_id"] = "41"
    admin.guild_permissions.administrator = False
    admin.guild_permissions.moderate_members = True
    assert (await read(request)).status == 403
    press.guild.get_member.return_value = None
    assert (await read(request)).status == 403
    press.guild.get_member.return_value = admin
    assert (await read(request)).status == 403
    entries.assert_awaited_once()
    admin.guild_permissions.administrator = True
    assert (await read(request)).status == 200
    assert entries.await_count == 2


def test_picture_allowances_are_per_member_with_a_shared_server_limit(monkeypatch):
    monkeypatch.setattr(limits, "_PICTURES_TODAY", defaultdict(int))
    monkeypatch.setattr(limits, "_pictures_day", "")
    monkeypatch.setattr(limits, "PICTURES_PER_MEMBER", 2)
    monkeypatch.setattr(limits, "PICTURES_PER_SERVER", 3)
    reservation = limits.reserve_pictures(41, 22, 2)
    assert limits.reserve_pictures(41, 22, 1).reason == "member_limit"
    assert limits.take_pictures(42, 22, 2) == 2
    assert limits.take_pictures(41, 23, 2) == 1
    assert limits.reserve_pictures(41, 24, 1).reason == "server_limit"
    reservation.settle(1)
    assert limits.take_pictures(41, 22, 2) == 1
    assert limits.take_pictures(42, 22, 1) == 0
