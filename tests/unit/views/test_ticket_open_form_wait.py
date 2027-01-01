"""The ticket button answers even when Discord is slow about an old ticket."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from views.tickets import _shared


@pytest.mark.asyncio
async def test_slow_vanished_ticket_check_does_not_hold_the_form(monkeypatch):
    release = asyncio.Event()
    finished = []
    done = asyncio.Event()

    async def slow(guild, user_id):
        await release.wait()
        finished.append(user_id)
        done.set()

    monkeypatch.setattr(_shared.ticket_mutation, "release_vanished_tickets", slow)
    monkeypatch.setattr(
        _shared.ticket_service,
        "check_open_eligibility",
        AsyncMock(return_value=MagicMock(allowed=True)),
    )
    monkeypatch.setattr(_shared, "_RELEASE_WAIT", 0.01)
    interaction = MagicMock()
    interaction.response.send_modal = AsyncMock()

    await asyncio.wait_for(_shared.show_open_form(interaction, source="panel"), 1)

    interaction.response.send_modal.assert_awaited_once()
    release.set()
    await asyncio.wait_for(done.wait(), 1)
    assert finished, "the close was left to finish, not cancelled"
