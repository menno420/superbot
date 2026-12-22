"""Give a mocked interaction Discord's own order: answer once, then follow up."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock


def one_answer(interaction: Any) -> Any:
    """After ``defer`` the response is used up; edits and sends go via followup.

    Both routes are the same mock, so a test can ask *what* was shown without
    caring which route showed it.
    """
    done = False

    async def defer(**_kwargs: object) -> None:
        nonlocal done
        assert not done, "a second first answer"  # noqa: S101
        done = True

    interaction.response.defer = AsyncMock(side_effect=defer)
    interaction.response.is_done = MagicMock(side_effect=lambda: done)
    interaction.followup = MagicMock(
        edit_message=interaction.response.edit_message,
        send=interaction.response.send_message,
    )
    return interaction
