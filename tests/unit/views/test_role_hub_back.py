"""Back from every page the Role Hub opens returns to the Role Hub.

Live, 2026-12-22: Back on the Self-Roles page always failed. The hub builds its
embed at once, the page awaited it, and nobody pressed Back in a test.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from views.navigation import back_to
from views.roles.hub_panel import RoleHubPanelView

# ruff: noqa: S101


def _press():
    i = MagicMock()
    i.user.id = 7
    i.user.guild_permissions = MagicMock(manage_roles=True, administrator=True)
    i.guild.id, i.guild.roles = 220499, []
    i.response.is_done = MagicMock(return_value=False)
    i.response.defer = AsyncMock(
        side_effect=lambda *_a, **_k: setattr(i.response.is_done, "return_value", True)
    )
    i.response.edit_message = AsyncMock()
    i.response.send_message = AsyncMock()
    i.original_response = AsyncMock()
    i.followup.send = AsyncMock()
    i.followup.edit_message = AsyncMock()
    return i


def _pages():
    return [
        c.custom_id
        for c in RoleHubPanelView().children
        if (c.custom_id or "").startswith("role:") and "help" not in c.custom_id
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("custom_id", _pages())
async def test_back_returns_to_the_hub(custom_id, monkeypatch):
    from utils.db import pool

    monkeypatch.setattr(pool, "fetchall", AsyncMock(return_value=[]))
    monkeypatch.setattr(pool, "fetchone", AsyncMock(return_value=None))
    hub = RoleHubPanelView()
    button = next(c for c in hub.children if c.custom_id == custom_id)
    opened = _press()
    await button.callback(opened)
    opened.response.edit_message.assert_not_awaited()
    call = opened.response.send_message.await_args
    if custom_id in {"role:create", "role:temp"}:
        assert call.kwargs["ephemeral"]
        return
    assert call.kwargs["ephemeral"]
    page = call.kwargs["view"]
    back = next(c for c in page.children if "Back" in (getattr(c, "label", "") or ""))
    pressed = _press()
    await back.callback(pressed)
    pressed.followup.send.assert_not_awaited()
    assert "Role Hub" in pressed.followup.edit_message.await_args.kwargs["embed"].title


@pytest.mark.asyncio
@pytest.mark.parametrize("build", [MagicMock, AsyncMock])
async def test_back_to_takes_either_kind_of_parent(build):
    parent = MagicMock(build_embed=build(return_value="page"))
    assert await back_to(parent)(MagicMock()) == ("page", parent)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("manage", "admin", "expected"),
    [(False, False, 0), (True, False, 5), (True, True, 9)],
)
async def test_hub_matches_current_access(manage, admin, expected):
    i = _press()
    i.user.guild_permissions.manage_roles = manage
    i.user.guild_permissions.administrator = admin
    view = RoleHubPanelView.for_actor(i.user)
    embed = view.build_embed()
    assert len(embed.fields) == expected
    assert {field.name for field in embed.fields} == {
        item.label for item in view.children if item.custom_id in _pages()
    }
    assert len(view.children) > expected  # Standard navigation survives.
    if not manage:
        assert "!roleinfo" in embed.description
        assert "delete" not in str(embed.to_dict()).lower()
    elif not admin:
        assert "role:manage" in {item.custom_id for item in view.children}
        assert "role:xp" not in {item.custom_id for item in view.children}
    assert len(_pages()) == 9


@pytest.mark.asyncio
async def test_management_rechecks_after_access_is_removed():
    i = _press()
    view = RoleHubPanelView.for_actor(i.user)
    i.user.guild_permissions.manage_roles = False
    i.user.guild_permissions.administrator = False
    await view.manage_btn.callback(i)
    refusal = i.response.send_message.await_args
    assert refusal.kwargs["ephemeral"]
    assert "!roles" in refusal.args[0]
