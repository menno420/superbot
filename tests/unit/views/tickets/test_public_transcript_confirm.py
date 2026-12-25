"""All three entry points protect private transcripts, even after a public selection."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs.ticket_cog import TicketCog
from views.setup import essential_setup as es
from views.tickets import TicketConfigLauncher, TicketConfigPanelView, is_ticket_staff
from tests.unit.services._ticket_fakes import private_text, ticket_guild

# ruff: noqa: S101

PUBLIC, PRIVATE = 10, 11
AUTHOR = SimpleNamespace(id=99)


def _guild() -> MagicMock:
    guild = ticket_guild(5)
    channels = {
        cid: private_text(guild, cid, 5, public=cid == PUBLIC)
        for cid in (PUBLIC, PRIVATE)
    }
    guild.get_channel.side_effect = channels.get
    return guild


def _interaction(guild) -> MagicMock:
    i = MagicMock()
    i.user, i.guild = AUTHOR, guild
    i.response.defer = AsyncMock()
    i.response.send_message = AsyncMock()
    i.response.edit_message = AsyncMock()
    i.response.is_done = MagicMock(return_value=False)
    i.original_response = AsyncMock()
    return i


async def _click(view: discord.ui.View, label: str, i) -> None:
    button = next(c for c in view.children if getattr(c, "label", None) == label)
    await button.callback(i)


@pytest.fixture
def update():
    with patch("services.ticket_mutation.update_config", new=AsyncMock()) as up:
        yield up


def _panel(guild, channel_id: int | None) -> TicketConfigPanelView:
    return TicketConfigPanelView(
        AUTHOR, guild=guild, staff_role_id=5, log_channel_id=channel_id
    )


# ---------------------------------------------------------------- config panel


@pytest.mark.asyncio
async def test_the_panel_warns_as_soon_as_a_public_channel_is_picked():
    guild = _guild()
    view = _panel(guild, PUBLIC)
    field = next(f for f in view.render().fields if "public" in f.name)
    assert "<#10>" in field.value and "everyone" in field.value
    assert "private ticket" in field.value
    assert not any("public" in f.name for f in _panel(guild, PRIVATE).render().fields)


@pytest.mark.asyncio
async def test_public_log_is_refused_and_the_manager_can_pick_a_private_one(update):
    guild = _guild()
    view = _panel(guild, PUBLIC)
    ask = _interaction(guild)
    await _click(view, "Enable tickets", ask)
    update.assert_not_awaited()
    assert ask.response.send_message.await_args.kwargs["ephemeral"]
    assert "private staff channel" in ask.response.send_message.await_args.args[0]
    assert view.log_channel_id == PUBLIC
    view.log_channel_id = PRIVATE
    await _click(view, "Enable tickets", _interaction(guild))
    assert update.await_args.kwargs["log_channel_id"] == PRIVATE


@pytest.mark.asyncio
@pytest.mark.parametrize("channel_id", [PRIVATE, None])
async def test_enable_saves_straight_away_when_nothing_is_public(update, channel_id):
    guild = _guild()
    await _click(_panel(guild, channel_id), "Enable tickets", _interaction(guild))
    update.assert_awaited_once()


# ---------------------------------------------------------------- !ticketsetup


def _ctx(guild) -> MagicMock:
    ctx = MagicMock()
    ctx.guild, ctx.author = guild, AUTHOR
    ctx.send = AsyncMock()
    return ctx


@pytest.mark.asyncio
async def test_typed_ticketsetup_refuses_a_public_channel(update):
    guild = _guild()
    ctx = _ctx(guild)
    role = SimpleNamespace(id=5, mention="@Staff")
    await TicketCog.ticket_setup.callback(
        TicketCog(MagicMock()), ctx, role, guild.get_channel(PUBLIC)
    )
    update.assert_not_awaited()
    assert "private staff channel" in ctx.send.await_args.args[0]
    assert "<#10>" not in ctx.send.await_args.args[0]


@pytest.mark.asyncio
async def test_typed_ticketsetup_with_a_private_channel_saves_at_once(update):
    guild = _guild()
    ctx = _ctx(guild)
    role = SimpleNamespace(id=5, mention="@Staff")
    await TicketCog.ticket_setup.callback(
        TicketCog(MagicMock()), ctx, role, guild.get_channel(PRIVATE)
    )
    update.assert_awaited_once()
    assert "Tickets enabled" in ctx.send.await_args.args[0]


# ---------------------------------------------------------------- setup wizard


@pytest.mark.asyncio
async def test_the_setup_wizard_refuses_a_public_channel_and_keeps_the_selection(
    update,
):
    guild = _guild()
    flow = es.EssentialFlow(AUTHOR, guild)
    flow.index = 6
    flow.persist_progress = AsyncMock()  # type: ignore[method-assign]
    step = es.HelpDeskStep(flow)
    step.staff_role_id, step.log_channel_id = 5, PUBLIC

    ask = _interaction(guild)
    await step.apply(ask)
    update.assert_not_awaited()
    assert flow.index == 6
    assert ask.response.send_message.await_args.kwargs["ephemeral"]
    assert step.log_channel_id == PUBLIC


@pytest.mark.asyncio
async def test_prefix_launcher_rechecks_manager_and_keeps_settings_private():
    guild = _guild()
    ctx = _ctx(guild)
    await TicketCog.ticket_setup.callback(TicketCog(MagicMock()), ctx)
    launch = ctx.send.await_args.kwargs["view"]
    assert isinstance(launch, TicketConfigLauncher)
    assert "embed" not in ctx.send.await_args.kwargs
    denied = _interaction(guild)
    assert not await launch.interaction_check(denied)
    assert denied.response.send_message.await_args.kwargs["ephemeral"]
    manager = _interaction(guild)
    manager.user = SimpleNamespace(
        id=99, guild_permissions=discord.Permissions(manage_guild=True)
    )
    assert await launch.interaction_check(manager)
    manager.response.is_done.side_effect = [False, True]
    manager.followup.send = AsyncMock()
    with patch("services.ticket_service.get_config", new=AsyncMock(return_value=None)):
        await _click(launch, "Open ticket settings", manager)
    manager.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    manager.response.edit_message.assert_not_awaited()
    reply = manager.followup.send.await_args.kwargs
    assert reply["ephemeral"]
    panel = reply["view"]
    assert await panel.interaction_check(manager)
    manager.user.guild_permissions.manage_guild = False
    assert not await panel.interaction_check(manager)


def test_legacy_everyone_role_never_grants_staff_access():
    guild = _guild()
    cfg = SimpleNamespace(guild_id=guild.id, staff_role_id=guild.id)
    member = SimpleNamespace(id=123, guild=guild, roles=[guild.default_role])
    assert not is_ticket_staff(member, cfg)
