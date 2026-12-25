"""A change shows on the settings page, also on a private one, and can be undone."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from core.runtime.interaction_helpers import SourcePanel
from core.runtime.panel_recovery import restore_parent_or_send_fresh
from views.settings.refresh import refresh_parent

# ruff: noqa: S101


def _press(*, private: bool):
    press = MagicMock()
    press.message = SimpleNamespace(
        id=10, flags=SimpleNamespace(ephemeral=private), edit=AsyncMock()
    )
    press.followup = MagicMock(edit_message=AsyncMock(), send=AsyncMock())
    return press


@pytest.mark.parametrize("private", [True, False])
async def test_the_page_is_redrawn_with_fresh_menus(monkeypatch, private):
    embed = object()
    monkeypatch.setattr(
        "views.settings.subsystem_view.build_subsystem_embed",
        AsyncMock(return_value=embed),
    )
    press = _press(private=private)
    await refresh_parent(MagicMock(), "adventure", SourcePanel(press))
    used, other = press.followup.edit_message, press.message.edit
    if not private:
        used, other = other, used
    used.assert_awaited_once()
    other.assert_not_awaited()
    assert used.await_args.kwargs["embed"] is embed
    assert used.await_args.kwargs["view"].subsystem == "adventure"


async def test_a_private_panel_never_comes_back_in_public():
    press = _press(private=True)
    press.response = MagicMock(is_done=MagicMock(return_value=False))
    press.response.edit_message = AsyncMock()
    channel = MagicMock(send=AsyncMock())
    shown = await restore_parent_or_send_fresh(
        parent_message=None,
        channel=channel,
        embed=MagicMock(),
        view=MagicMock(),
        interaction=press,
    )
    assert shown is press.message
    channel.send.assert_not_awaited()
