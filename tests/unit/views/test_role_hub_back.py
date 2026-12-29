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
        if (c.custom_id or "").startswith("role:")
        and "help" not in c.custom_id
        and c.custom_id != "role:choose"  # Read-only links have no child editor.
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
    if custom_id in {"role:selfroles", "role:reaction"}:
        opened.response.send_message.assert_not_awaited()
        opened.followup.send.assert_not_awaited()
        page = opened.followup.edit_message.await_args.kwargs["view"]
    else:
        opened.response.edit_message.assert_not_awaited()
        call = opened.response.send_message.await_args
        assert call.kwargs["ephemeral"]
        if custom_id in {"role:create", "role:temp"}:
            return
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
    assert ("role:choose" in {item.custom_id for item in view.children}) == (not manage)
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


@pytest.mark.asyncio
async def test_rolemenu_opens_one_anchored_editor_and_rejects_another_user(monkeypatch):
    from cogs import role_cog
    from services import reaction_role_service

    ctx = MagicMock()
    ctx.author = _press().user
    render = AsyncMock()
    monkeypatch.setattr(role_cog.panel_manager, "get_or_render_panel", render)
    monkeypatch.setattr(reaction_role_service, "list_menus", AsyncMock(return_value=[]))
    await role_cog.RoleCog.rolemenu.callback(MagicMock(), ctx)
    render.assert_awaited_once()
    context, subsystem, embed, page = render.await_args.args
    assert context is ctx and subsystem == "role"
    assert page.message is render.return_value
    assert "New menu" in embed.description
    other = _press()
    other.user.id = 8
    assert not await page.interaction_check(other)
    other.response.send_message.assert_awaited_once()


def _member_click():
    import discord

    i = _press()
    i.channel_id = 10
    i.user = MagicMock(spec=discord.Member, id=7)
    i.user.guild = i.guild
    i.user.guild_permissions = discord.Permissions.none()
    i.permissions = discord.Permissions.all()
    i.guild.get_member.return_value = i.user
    channel = i.guild.get_channel.return_value
    channel.permissions_for.return_value = discord.Permissions.all()
    return i


@pytest.mark.asyncio
async def test_member_gets_only_posted_links_here_in_a_private_reply(monkeypatch):
    from services import reaction_role_service

    i = _member_click()
    menu = dict(guild_id=i.guild.id, channel_id=10, message_id=100, title="Game Roles")
    rows = [
        menu,
        dict(menu, message_id=None, title="Unpublished"),
        dict(menu, message_id=101, channel_id=11, title="Elsewhere"),
        dict(menu, message_id=102, guild_id=999, title="Other server"),
        dict(menu, message_id=103, title="Team](@everyone)\n<#12>"),
    ]
    listed = AsyncMock(return_value=rows)
    monkeypatch.setattr(reaction_role_service, "list_menus", listed)
    view = RoleHubPanelView.for_actor(i.user)
    public = view.build_embed()
    assert "Choose roles" in public.description
    assert "Game Roles" not in public.description
    assert not public.fields
    await view.choose_btn.callback(i)
    listed.assert_awaited_once_with(i.guild.id)
    i.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    i.response.edit_message.assert_not_awaited()
    reply = i.followup.send.await_args.kwargs
    assert reply["ephemeral"] and "view" not in reply
    assert not reply["allowed_mentions"].everyone
    text = reply["embed"].description
    assert "[Game Roles](https://discord.com/channels/220499/10/100)" in text
    assert text.count("https://discord.com/channels/") == 2
    for hidden in ("Unpublished", "Elsewhere", "Other server", "@everyone", "<#12>"):
        assert hidden not in text


@pytest.mark.asyncio
@pytest.mark.parametrize("loss", ["member", "channel", "history", "view", "click", "dm"])
async def test_member_does_not_get_a_link_when_access_changes(monkeypatch, loss):
    from services import reaction_role_service

    i = _member_click()
    view = RoleHubPanelView.for_actor(i.user)
    menu = dict(guild_id=i.guild.id, channel_id=10, message_id=100, title="Hidden")

    async def load(_guild_id):
        channel = i.guild.get_channel.return_value
        if loss == "member":
            i.guild.get_member.return_value = None
        elif loss == "channel":
            i.guild.get_channel.return_value = None
        elif loss == "history":
            channel.permissions_for.return_value.read_message_history = False
        elif loss == "view":
            channel.permissions_for.return_value.view_channel = False
        elif loss == "click":
            i.permissions.read_message_history = False
        return [menu]

    if loss == "dm":
        i.guild = None
    monkeypatch.setattr(reaction_role_service, "list_menus", load)
    await view.choose_btn.callback(i)
    reply = i.followup.send.await_args.kwargs
    assert reply["ephemeral"]
    text = reply["embed"].description
    assert "Hidden" not in text and "https://" not in text
