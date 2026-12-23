"""Contract tests for ``views.base`` helpers."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from views.base import BaseView, HubView, handle_view_error, send_panel


@pytest.mark.asyncio
async def test_send_panel_sends_and_binds_message():
    """send_panel must call ctx.send(embed, view), assign view.message, return msg."""
    ctx = MagicMock()
    sent = MagicMock(spec=discord.Message)
    ctx.send = AsyncMock(return_value=sent)

    author = MagicMock(id=42)
    view = BaseView(author)
    embed = discord.Embed(title="hello")

    returned = await send_panel(ctx, embed=embed, view=view)

    ctx.send.assert_awaited_once_with(embed=embed, view=view)
    assert view.message is sent
    assert returned is sent


@pytest.mark.asyncio
async def test_send_panel_propagates_send_exception():
    """If ctx.send raises, send_panel must re-raise and not silently bind."""
    ctx = MagicMock()
    ctx.send = AsyncMock(side_effect=discord.HTTPException(MagicMock(status=500), "x"))

    author = MagicMock(id=42)
    view = BaseView(author)

    with pytest.raises(discord.HTTPException):
        await send_panel(ctx, embed=discord.Embed(), view=view)

    assert view.message is None


def test_hub_view_defaults_to_180s_timeout():
    """HubView freezes the 180s timeout so cog hubs stop repeating it."""
    author = MagicMock(id=42)
    view = HubView(author)
    assert view.timeout == 180
    assert view._author is author
    assert view._public is False


def test_hub_view_accepts_public_flag():
    """HubView passes through public=True for shared panels like Utility."""
    author = MagicMock(id=42)
    view = HubView(author, public=True)
    assert view.timeout == 180
    assert view._public is True


@pytest.mark.asyncio
async def test_handle_view_error_logs_and_sends_generic_ephemeral():
    """The shared error handler logs with context and sends a generic ephemeral."""
    view = MagicMock(spec=discord.ui.View)
    item = MagicMock(custom_id="cid", label="Click me")
    interaction = MagicMock()
    interaction.user = MagicMock(id=42)
    interaction.guild_id = 99
    interaction.channel_id = 100
    interaction.message = MagicMock(id=200)
    interaction.response.is_done.return_value = False
    interaction.response.send_message = AsyncMock()

    await handle_view_error(view, interaction, ValueError("boom"), item)

    interaction.response.send_message.assert_awaited_once()
    args, kwargs = interaction.response.send_message.call_args
    assert "An error occurred" in args[0]
    assert kwargs.get("ephemeral") is True


@pytest.mark.asyncio
async def test_handle_view_error_skips_send_when_response_done():
    """If the interaction was already responded to, don't double-send."""
    view = MagicMock(spec=discord.ui.View)
    item = MagicMock(custom_id="cid", label=None)
    interaction = MagicMock()
    interaction.response.is_done.return_value = True
    interaction.response.send_message = AsyncMock()

    await handle_view_error(view, interaction, RuntimeError("x"), item)

    interaction.response.send_message.assert_not_called()


@pytest.mark.asyncio
async def test_a_replaced_view_leaves_the_message_alone_when_it_times_out():
    """An old menu must not paint its dead buttons over the screen that followed."""
    from core.runtime.interaction_helpers import safe_edit

    message = MagicMock(id=770_001)
    message.edit = AsyncMock()
    old, new = BaseView(MagicMock(id=1)), BaseView(MagicMock(id=1))
    old.message = new.message = message
    interaction = MagicMock(message=message)
    interaction.response.is_done = lambda: False
    interaction.response.edit_message = AsyncMock()
    assert await safe_edit(interaction, view=new)

    await old.on_timeout()
    message.edit.assert_not_awaited()
    await new.on_timeout()
    message.edit.assert_awaited_once_with(view=new)


@pytest.mark.asyncio
async def test_a_view_that_was_replaced_without_safe_edit_leaves_it_alone_too():
    """Seen live: the panel's old buttons came over a fight that was going on."""
    from discord.ui.view import ViewStore

    store = ViewStore(MagicMock())
    message = MagicMock(id=770_002, edit=AsyncMock())
    message._state._view_store = store

    def _panel() -> BaseView:
        view = BaseView(MagicMock(id=1))
        view.add_item(discord.ui.Button(label="x"))
        view.message = message
        store.add_view(view, message.id)
        return view

    old, new = _panel(), _panel()
    for view in (old, new):
        view._dispatch_timeout()  # as discord.py does it
        for _ in range(5):
            await asyncio.sleep(0)
    message.edit.assert_awaited_once_with(view=new)
