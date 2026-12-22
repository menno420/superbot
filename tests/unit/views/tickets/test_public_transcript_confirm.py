"""A public ticket-transcript channel is never saved without a yes.

ChatGPT's third live test (2026-12-21, P1) picked a channel @everyone can read
as the transcript log and got no warning. The Settings page warned about public
*logging* channels; none of the three places that set the transcript log did.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs.ticket_cog import TicketCog
from views.setup import essential_setup as es
from views.tickets import PublicTranscriptConfirmView, TicketConfigPanelView

# ruff: noqa: S101

PUBLIC, PRIVATE = 10, 11
AUTHOR = SimpleNamespace(id=99)


def _guild() -> MagicMock:
    guild = MagicMock()
    guild.id = 1
    channels = {}
    for cid, visible in ((PUBLIC, True), (PRIVATE, False)):
        ch = MagicMock(spec=discord.TextChannel)
        ch.id, ch.mention, ch.guild = cid, f"<#{cid}>", guild
        ch.permissions_for = MagicMock(
            return_value=SimpleNamespace(view_channel=visible)
        )
        channels[cid] = ch
    guild.get_channel = channels.get
    return guild


def _interaction(guild) -> MagicMock:
    i = MagicMock()
    i.user, i.guild = AUTHOR, guild
    i.response.defer = AsyncMock()
    i.response.send_message = AsyncMock()
    i.response.edit_message = AsyncMock()
    i.response.is_done = MagicMock(return_value=False)
    return i


def _shown(i) -> dict:
    return i.response.edit_message.await_args.kwargs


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
async def test_enable_asks_before_saving_a_public_transcript_channel(update):
    guild = _guild()
    view = _panel(guild, PUBLIC)
    ask = _interaction(guild)
    await _click(view, "Enable tickets", ask)
    update.assert_not_awaited()
    confirm = _shown(ask)["view"]
    assert isinstance(confirm, PublicTranscriptConfirmView)
    assert "Nothing has been saved" in _shown(ask)["embed"].description

    back = _interaction(guild)
    await _click(confirm, "Go back", back)
    update.assert_not_awaited()
    assert _shown(back)["view"] is view

    yes = _interaction(guild)
    await _click(confirm, "Use it anyway", yes)
    update.assert_awaited_once()
    assert update.await_args.kwargs["log_channel_id"] == PUBLIC
    assert _shown(yes)["view"] is view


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
async def test_typed_ticketsetup_asks_before_saving_a_public_channel(update):
    guild = _guild()
    ctx = _ctx(guild)
    role = SimpleNamespace(id=5, mention="@Staff")
    await TicketCog.ticket_setup.callback(
        TicketCog(MagicMock()), ctx, role, guild.get_channel(PUBLIC)
    )
    update.assert_not_awaited()
    confirm = ctx.send.await_args.kwargs["view"]

    back = _interaction(guild)
    await _click(confirm, "Go back", back)
    update.assert_not_awaited()
    assert "Nothing was changed" in _shown(back)["content"]

    yes = _interaction(guild)
    await _click(confirm, "Use it anyway", yes)
    assert update.await_args.kwargs["log_channel_id"] == PUBLIC
    assert "Tickets enabled" in _shown(yes)["content"]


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
async def test_the_setup_wizard_asks_too(update):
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
    confirm = _shown(ask)["view"]

    back = _interaction(guild)
    await _click(confirm, "Go back", back)
    assert _shown(back)["view"] is step  # the picks are kept
    assert step.log_channel_id == PUBLIC

    await _click(confirm, "Use it anyway", _interaction(guild))
    assert update.await_args.kwargs["log_channel_id"] == PUBLIC
    assert flow.index == 7
    assert "readable by everyone" in flow.applied[-1]
