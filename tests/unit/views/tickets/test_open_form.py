"""Someone who can't open a ticket hears it before typing their question."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services import ticket_service
from views.tickets._shared import TicketOpenModal, show_open_form

# ruff: noqa: S101


async def _press(eligible, tickets=()):
    i = MagicMock(spec=discord.Interaction)
    i.guild.id, i.user.id = 1, 2
    i.response = MagicMock(send_message=AsyncMock(), send_modal=AsyncMock())
    with (
        patch.object(ticket_service, "check_open_eligibility", new=eligible),
        patch.object(
            ticket_service, "list_user_open", new=AsyncMock(return_value=list(tickets))
        ),
    ):
        await show_open_form(i, source="panel")
    return i.response


@pytest.mark.asyncio
async def test_at_the_limit_no_form_and_a_link_to_the_open_ticket():
    full = ticket_service.OpenEligibility(
        False, ticket_service.REASON_LIMIT_REACHED, open_count=1, max_open=1
    )
    response = await _press(AsyncMock(return_value=full), [{"channel_id": 77}])
    response.send_modal.assert_not_awaited()
    text = response.send_message.await_args.args[0]
    assert "already have an open ticket" in text
    assert "<#77>" in text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "eligible",
    [
        AsyncMock(
            return_value=ticket_service.OpenEligibility(True, ticket_service.REASON_OK)
        ),
        AsyncMock(side_effect=RuntimeError("database away")),
    ],
)
async def test_otherwise_the_form_opens(eligible):
    response = await _press(eligible)
    assert isinstance(response.send_modal.await_args.args[0], TicketOpenModal)
