"""Permissions that change after a panel opens, and refusals from Discord."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from discord.ext import commands

import bot1
from core.runtime import refusals
from views.base import handle_view_error


def _interaction(**perms):
    values = dict.fromkeys(("administrator", "manage_guild"), False)
    values.update(perms)
    interaction = MagicMock()
    interaction.user = SimpleNamespace(
        id=7, guild_permissions=SimpleNamespace(**values)
    )
    interaction.response.send_message = AsyncMock()
    interaction.response.is_done.return_value = False
    interaction.followup.send = AsyncMock()
    return interaction


def _channel_views():
    from views.channels.delete_panel import _DeleteConfirmView
    from views.channels.main_panel import _ChannelManagerView

    ctx = MagicMock()
    ctx.author.id = 7
    return [
        _ChannelManagerView(ctx),
        _DeleteConfirmView(ctx, channels=[(1, "general")], manager_message=None),
    ]


@pytest.mark.asyncio
async def test_channel_controls_stop_working_after_admin_is_removed() -> None:
    for view in _channel_views():
        demoted = _interaction()
        assert await view.interaction_check(demoted) is False
        assert "nothing was done" in demoted.response.send_message.call_args.args[0]
        assert await view.interaction_check(_interaction(administrator=True))


def _modals():
    from cogs.chain_cog import (
        _ClearLimitModal,
        _CreateChainModal,
        _DeleteChainModal,
        _SetLimitModal,
    )
    from views.starboard.config_panel import _ThresholdModal
    from views.xp.modals import _GiveXpModal, _ResetXpModal

    return [
        _CreateChainModal(MagicMock()),
        _DeleteChainModal(MagicMock()),
        _SetLimitModal(MagicMock()),
        _ClearLimitModal(MagicMock()),
        _GiveXpModal(MagicMock()),
        _ResetXpModal(MagicMock()),
        _ThresholdModal(
            MagicMock(), {"threshold": 3, "channel_id": 1, "emoji": "x"}
        ),
    ]


@pytest.mark.asyncio
async def test_open_form_is_refused_after_access_is_removed() -> None:
    for modal in _modals():
        assert await modal.interaction_check(_interaction()) is False, modal
        assert await modal.interaction_check(
            _interaction(administrator=True, manage_guild=True)
        )


def _forbidden() -> discord.Forbidden:
    response = SimpleNamespace(status=403, reason="Forbidden")
    return discord.Forbidden(response, {"code": 50013, "message": "no"})


def _channel(**denied):
    channel = MagicMock(spec=discord.TextChannel)
    channel.mention = "#games"
    allowed = dict.fromkeys(refusals._CHANNEL_BASICS, True)
    allowed.update(denied)
    channel.permissions_for.return_value = SimpleNamespace(**allowed)
    return channel


def test_missing_permission_is_named_without_recommending_administrator() -> None:
    text = refusals.forbidden_text(_channel(embed_links=False), object())
    assert "Embed Links" in text
    assert "Administrator" not in text


def _ctx(channel, *, send):
    ctx = MagicMock()
    ctx.channel = channel
    ctx.send = send
    ctx.author.send = AsyncMock()
    ctx.command.qualified_name = "profile"
    ctx.cog = None
    ctx.extras = {}
    return ctx


@pytest.mark.asyncio
async def test_prefix_reply_names_the_permission(monkeypatch) -> None:
    monkeypatch.setattr(bot1, "reporter", None)
    ctx = _ctx(_channel(embed_links=False), send=AsyncMock())
    error = commands.CommandInvokeError(_forbidden())
    await bot1.on_command_error(ctx, error)
    assert "Embed Links" in ctx.send.call_args.args[0]
    ctx.author.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_closed_channel_falls_back_to_a_private_message(monkeypatch) -> None:
    monkeypatch.setattr(bot1, "reporter", None)
    ctx = _ctx(_channel(send_messages=False), send=AsyncMock(side_effect=_forbidden()))
    error = commands.CommandInvokeError(_forbidden())
    await bot1.on_command_error(ctx, error)
    sent = ctx.author.send.call_args.args[0]
    assert "Send Messages" in sent and "#games" in sent


@pytest.mark.asyncio
async def test_button_that_deferred_still_answers_on_refusal() -> None:
    interaction = _interaction()
    interaction.response.is_done.return_value = True
    interaction.channel = _channel(attach_files=False)
    await handle_view_error(MagicMock(), interaction, _forbidden(), MagicMock())
    assert "Attach Files" in interaction.followup.send.call_args.args[0]


@pytest.mark.asyncio
async def test_a_form_without_its_own_handler_still_answers(monkeypatch) -> None:
    from views.base import install_default_error_handlers

    monkeypatch.setattr(discord.ui.Modal, "on_error", discord.ui.Modal.on_error)
    monkeypatch.setattr(discord.ui.View, "on_error", discord.ui.View.on_error)
    install_default_error_handlers()
    interaction = _interaction()
    interaction.response.is_done.return_value = True
    interaction.channel = _channel(send_messages=False)

    class Form(discord.ui.Modal, title="x"):
        pass

    await Form().on_error(interaction, _forbidden())
    assert "Send Messages" in interaction.followup.send.call_args.args[0]


@pytest.mark.asyncio
async def test_a_poll_nobody_could_vote_on_is_not_posted() -> None:
    from cogs.utility_cog import _PollModal

    channel = _channel(add_reactions=False)
    channel.guild = SimpleNamespace(me=object())
    form = _PollModal(channel)
    form.question._value, form.options._value = "Q?", "a\nb"
    event = _interaction()
    event.response.defer = AsyncMock()
    await form.on_submit(event)
    channel.send.assert_not_called()
    assert "Add Reactions" in event.followup.send.call_args.args[0]
