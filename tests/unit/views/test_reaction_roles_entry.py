"""Reaction roles without typing a message ID (2026-12-20 fresh-server test report).

The report found: ``!reactionroles`` unknown; ``!reactroles`` alone erroring with
"Missing argument: message_id"; no visible shortcut to pick a target message;
and the ticket transcript's first line showing a raw role mention. Pins:

- ``reactionroles`` is an alias of ``!reactroles``;
- ``!reactroles`` with missing arguments opens the Reaction Roles panel (which
  has the message pickers) instead of erroring;
- a message context action "Add reaction role" opens the emote → role flow on
  the clicked message, for Manage Roles holders only;
- ticket transcripts render mentions as names.
"""

from __future__ import annotations

import datetime
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

import cogs.role_cog as role_cog_mod
from cogs.role_cog import RoleCog
from services import ticket_service
from views.roles import reaction_panel


def _ctx() -> MagicMock:
    ctx = MagicMock()
    ctx.guild.id = 1
    ctx.send = AsyncMock()
    ctx.fetch_message = AsyncMock()
    return ctx


def _cog(bot: object | None = None) -> RoleCog:
    """A RoleCog without starting its daily role_check loop."""
    cog = RoleCog.__new__(RoleCog)
    cog.bot = bot if bot is not None else MagicMock()
    return cog


def test_reactionroles_is_an_alias():
    assert "reactionroles" in RoleCog.setup_reaction_roles.aliases


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("args", "partial"),
    [
        ((), False),
        ((123,), True),
        ((123, "⭐"), True),
        ((None, "⭐"), False),
    ],
)
async def test_reactroles_without_full_args_opens_panel(monkeypatch, args, partial):
    opened = AsyncMock()
    monkeypatch.setattr(role_cog_mod, "open_reaction_roles_panel", opened)
    cog = _cog()
    ctx = _ctx()
    await cog.setup_reaction_roles.callback(cog, ctx, *args)
    if partial:
        opened.assert_awaited_once_with(ctx, partial=True, message_id=args[0], emoji=args[1] if len(args) > 1 else None)
    else:
        opened.assert_awaited_once_with(ctx, partial=False)
    ctx.fetch_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_reactroles_with_full_args_still_binds(monkeypatch):
    opened = AsyncMock()
    bind = AsyncMock()
    monkeypatch.setattr(role_cog_mod, "open_reaction_roles_panel", opened)
    monkeypatch.setattr(role_cog_mod.reaction_role_service, "bind_emoji", bind)
    cog = _cog()
    ctx = _ctx()
    role = MagicMock(spec=discord.Role)
    monkeypatch.setattr(reaction_panel, "can_bind", lambda *_: True)
    role.id = 77
    role.name = "Events"
    ctx.fetch_message.return_value.add_reaction = AsyncMock()
    ctx.guild.roles = [role]
    ctx.author.id = 5
    ctx.guild.get_member.return_value = ctx.author
    ctx.author.guild_permissions.manage_roles = True
    ctx.guild.get_role.return_value = role
    await cog.setup_reaction_roles.callback(cog, ctx, 123, "⭐", role=role.name)
    opened.assert_not_awaited()
    bind.assert_awaited_once()
    assert bind.await_args.args[:4] == (1, 123, "⭐", 77)


@pytest.mark.asyncio
async def test_open_panel_sends_panel_and_note():
    ctx = _ctx()
    ctx.author = MagicMock()
    ctx.guild.roles = []
    from services import reaction_role_service as rrs

    orig = (rrs.list_bindings, rrs.list_message_modes, rrs.list_menus)
    rrs.list_bindings = AsyncMock(return_value=[])
    rrs.list_message_modes = AsyncMock(return_value={})
    rrs.list_menus = AsyncMock(return_value=[])
    try:
        await reaction_panel.open_reaction_roles_panel(ctx)
        kwargs = ctx.send.await_args.kwargs
        assert kwargs["content"] is None
        assert isinstance(kwargs["view"], reaction_panel.ReactionRolesPanel)
        assert kwargs["embed"].title == "💬 Reaction Roles"

        await reaction_panel.open_reaction_roles_panel(ctx, partial=True)
        assert ctx.send.await_args.kwargs["content"] == reaction_panel.PARTIAL_ARGS_NOTE
    finally:
        rrs.list_bindings, rrs.list_message_modes, rrs.list_menus = orig


def test_context_menu_shape():
    menu = reaction_panel.build_reaction_role_menu()
    assert menu.name == "Add reaction role"
    assert menu.type is discord.AppCommandType.message
    assert menu.guild_only is True
    assert menu.default_permissions is not None
    assert menu.default_permissions.manage_roles is True


def _interaction(*, guild: bool = True) -> MagicMock:
    inter = MagicMock()
    inter.guild = MagicMock() if guild else None
    inter.response.send_message = AsyncMock()
    inter.response.send_modal = AsyncMock()
    return inter


@pytest.mark.asyncio
async def test_context_menu_opens_emote_modal_on_clicked_message(monkeypatch):
    monkeypatch.setattr(reaction_panel, "_can_manage", lambda _i: True)
    inter = _interaction()
    message = MagicMock()
    message.id = 4242
    await reaction_panel.add_reaction_role_from_message(inter, message)
    modal = inter.response.send_modal.await_args.args[0]
    assert isinstance(modal, reaction_panel._EmotesModal)
    assert modal.message_id == 4242


@pytest.mark.asyncio
async def test_context_menu_refuses_without_manage_roles(monkeypatch):
    monkeypatch.setattr(reaction_panel, "_can_manage", lambda _i: False)
    inter = _interaction()
    await reaction_panel.add_reaction_role_from_message(inter, MagicMock())
    inter.response.send_modal.assert_not_awaited()
    assert "Manage Roles" in inter.response.send_message.await_args.args[0]


@pytest.mark.asyncio
async def test_context_menu_outside_server():
    inter = _interaction(guild=False)
    await reaction_panel.add_reaction_role_from_message(inter, MagicMock())
    inter.response.send_modal.assert_not_awaited()
    assert "server" in inter.response.send_message.await_args.args[0]


@pytest.mark.asyncio
async def test_cog_load_registers_and_unload_removes_context_menu():
    bot = MagicMock()
    cog = _cog(bot)
    await cog.cog_load()
    menu = bot.tree.add_command.call_args.args[0]
    assert isinstance(menu, discord.app_commands.ContextMenu)
    cog.cog_unload()
    bot.tree.remove_command.assert_called_once_with(
        "Add reaction role", type=discord.AppCommandType.message
    )


@pytest.mark.asyncio
async def test_transcript_renders_mentions_as_names():
    class _Msg:
        created_at = datetime.datetime(2026, 12, 20, 12, 0)
        author = type("A", (), {"display_name": "SuperBot"})()
        content = "<@&999> new ticket from <@123>"
        clean_content = "@Staff new ticket from @menno"
        attachments: list = []
        embeds: list = []

    class _Channel:
        name = "ticket-1"
        id = 5

        def history(self, *, limit, oldest_first):  # noqa: ARG002
            async def _gen():
                yield _Msg()

            return _gen()

    out = (await ticket_service.build_transcript(_Channel())).text
    assert "@Staff new ticket from @menno" in out
    assert "<@&" not in out


@pytest.mark.asyncio
async def test_hub_reaction_summary_and_menu_return(monkeypatch):
    from services import reaction_role_service as rrs
    from views.roles import hub_panel

    i = MagicMock()
    i.response.edit_message = AsyncMock()
    monkeypatch.setattr(rrs, "list_menus", AsyncMock(return_value=[]))
    monkeypatch.setattr(rrs, "list_message_modes", AsyncMock(return_value={99999: "secret"}))
    rows = [{"message_id": 99999, "role_id": 55555, "emoji": "hidden"}]
    monkeypatch.setattr(rrs, "list_bindings", AsyncMock(return_value=rows))
    monkeypatch.setattr(hub_panel, "member_has_perms_or_owner", lambda *a, **k: True)
    monkeypatch.setattr(hub_panel, "safe_defer", AsyncMock(return_value=True))
    edit = AsyncMock()
    monkeypatch.setattr(hub_panel, "safe_edit", edit)
    hub = hub_panel.RoleHubPanelView()
    await hub.reaction_btn.callback(i)
    sent = edit.await_args.kwargs
    assert sent["replace_panel"]
    text = str(sent["embed"].to_dict())
    assert "Emoji choices set up: 1" in text
    assert not any(word in text for word in ("99999", "55555", "hidden", "secret"))
    panel = sent["view"]
    monkeypatch.setattr(reaction_panel, "_can_manage", lambda _: True)
    await panel.menus_btn.callback(i)
    menu = i.response.edit_message.await_args.kwargs["view"]
    assert any(getattr(b, "label", None) == "↩ Back to Reaction Roles" for b in menu.children)


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["_do_remove", "_pick_mode", "_apply_mode"])
async def test_reaction_picker_rechecks_permission_before_action(monkeypatch, method):
    from services import reaction_role_service as rrs

    monkeypatch.setattr(reaction_panel, "_can_manage", lambda _: False)
    monkeypatch.setattr(rrs, "unbind_emoji", AsyncMock())
    monkeypatch.setattr(rrs, "set_message_mode", AsyncMock())
    panel = reaction_panel.ReactionRolesPanel(_ctx())
    i = MagicMock()
    i.response.send_message = AsyncMock()
    await getattr(panel, method)(i, [])
    assert i.response.send_message.await_args.kwargs["ephemeral"]
    rrs.unbind_emoji.assert_not_awaited()
    rrs.set_message_mode.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("button", ["menus_btn", "refresh_btn"])
async def test_reaction_navigation_rechecks_before_showing_data(monkeypatch, button):
    monkeypatch.setattr(reaction_panel, "_can_manage", lambda _: False)
    panel = reaction_panel.ReactionRolesPanel(_ctx())
    i = MagicMock()
    i.response.send_message = AsyncMock()
    i.response.edit_message = AsyncMock()
    await getattr(panel, button).callback(i)
    assert i.response.send_message.await_args.kwargs["ephemeral"]
    i.response.edit_message.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("lost", ["actor", "role", "permission"])
async def test_reaction_binding_rechecks_target_after_message_read(monkeypatch, lost):
    ctx = _ctx()
    ctx.author.id = 5
    ctx.author.guild_permissions.manage_roles = True
    role = MagicMock(spec=discord.Role, id=77)
    role.name = "Events"
    ctx.guild.roles = [role]
    ctx.guild.get_role.return_value = role
    ctx.guild.get_member.return_value = ctx.author

    async def fetch(_message_id):
        if lost == "actor":
            ctx.guild.get_member.return_value = None
        elif lost == "role":
            ctx.guild.get_role.return_value = None
        else:
            ctx.author.guild_permissions.manage_roles = False
        return MagicMock()

    ctx.fetch_message.side_effect = fetch
    bind = AsyncMock()
    monkeypatch.setattr(role_cog_mod.reaction_role_service, "bind_emoji", bind)
    monkeypatch.setattr(reaction_panel, "can_bind", lambda *_: True)
    await RoleCog.setup_reaction_roles.callback(None, ctx, 123, "⭐", role="Events")
    ctx.fetch_message.assert_awaited_once()
    bind.assert_not_awaited()
    ctx.send.assert_awaited_once()
