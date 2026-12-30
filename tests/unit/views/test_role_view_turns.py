"""Role editor turns cover the wait for Discord and reject late events."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import reaction_role_service
from views.roles import reaction_panel as reactions
from views.roles import role_menu_builder as menus


def _press(item=None):
    return SimpleNamespace(
        user=SimpleNamespace(id=42),
        guild_id=1,
        channel=MagicMock(spec=discord.TextChannel),
        type=discord.InteractionType.component,
        data={"custom_id": getattr(item, "custom_id", None)},
        response=SimpleNamespace(send_message=AsyncMock(), edit_message=AsyncMock()),
    )


@pytest.mark.asyncio
async def test_one_binding_per_prompt_even_during_fetch_and_after_redraw(monkeypatch):
    actor = SimpleNamespace(id=42, guild_permissions=discord.Permissions(manage_roles=True))
    guild = SimpleNamespace(id=1, roles=[], unavailable=False, me=object(), get_member=lambda uid: actor)
    client = SimpleNamespace(get_guild=lambda gid: guild)
    panel = SimpleNamespace(
        ctx=SimpleNamespace(author=_press().user, guild=guild),
        _rerender=AsyncMock(),
    )
    picks = []
    monkeypatch.setattr(
        reactions, "attach_role_select",
        lambda view, roles, pick, **kw: picks.append(pick),
    )
    monkeypatch.setattr(reactions, "_can_manage", lambda interaction: True)
    monkeypatch.setattr(reactions, "can_bind", lambda *args: True)
    monkeypatch.setattr(
        reactions.resources, "resolve_role",
        lambda guild, role_id: SimpleNamespace(name=str(role_id)),
    )
    bind = AsyncMock()
    monkeypatch.setattr(reaction_role_service, "bind_emoji", bind)
    view = reactions._BindEmotesView(panel, 555, ["💀", "❤️"])
    monkeypatch.setattr(view, "_add_reactions", AsyncMock(return_value=""))
    first = _press()
    first.client = client
    entered, release = asyncio.Event(), asyncio.Event()

    async def fetch(message_id):
        entered.set()
        await release.wait()

    first.channel.fetch_message = fetch
    task = asyncio.create_task(picks[0](first, 10))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        duplicate = _press()
        await picks[0](duplicate, 20)
        assert duplicate.response.send_message.await_args.kwargs["ephemeral"]
        bind.assert_not_awaited()
    finally:
        release.set()
        await task
    assert view.index == 1
    late = _press()
    await picks[0](late, 20)
    assert late.response.send_message.await_args.kwargs["ephemeral"]
    assert view.index == 1
    second = _press()
    second.client = client
    await picks[1](second, 30)
    await picks[1](_press(), 40)
    assert [call.args for call in bind.await_args_list] == [
        (1, 555, "💀", 10), (1, 555, "❤️", 30)
    ]
    assert view.index == 2


def _editor(monkeypatch):
    monkeypatch.setattr(menus, "member_has_perms_or_owner", lambda *a, **k: True)
    view = menus.RoleMenuBuilder(
        _press().user, SimpleNamespace(id=1, roles=[], features=[]), None,
        draft=menus.RoleMenuDraft(),
    )
    monkeypatch.setattr(view, "build_message", lambda: (discord.Embed(), []))
    monkeypatch.setattr(view, "content", lambda note: "")
    return view


def _button(view, label):
    return next(item for item in view.children if getattr(item, "label", "") == label)


async def _dispatch(view, button, interaction):
    if await view.interaction_check(interaction):
        await button.callback(interaction)
        return True
    return False


@pytest.mark.asyncio
async def test_editor_rejects_overlapping_turn_and_replayed_button(monkeypatch):
    view = _editor(monkeypatch)
    entered, release = asyncio.Event(), asyncio.Event()

    async def edit(interaction, **kwargs):
        entered.set()
        await release.wait()
        return True

    monkeypatch.setattr(menus, "safe_edit", edit)
    guide = _button(view, "Guide")
    first = asyncio.create_task(_dispatch(view, guide, _press(guide)))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        back = _button(view, "Back to editor")
        early = _press(back)
        assert not await view.interaction_check(early)
        assert early.response.send_message.await_args.kwargs["ephemeral"]
        assert view.screen == "guide"
    finally:
        release.set()
        assert await first
    late = _press(guide)
    assert not await _dispatch(view, guide, late)
    assert late.response.send_message.await_args.kwargs["ephemeral"]
    assert await _dispatch(view, back, _press(back))
    assert view.screen == "main"


@pytest.mark.asyncio
async def test_failed_edit_reports_uncertainty_and_releases_turn(monkeypatch):
    view = _editor(monkeypatch)
    monkeypatch.setattr(menus, "safe_edit", AsyncMock(return_value=False))
    warn = AsyncMock()
    monkeypatch.setattr(menus, "safe_followup", warn)
    guide = _button(view, "Guide")
    assert await asyncio.create_task(_dispatch(view, guide, _press(guide)))
    assert warn.await_args.kwargs["ephemeral"]
    assert "!rolemenu" in warn.await_args.args[1]
    back = _button(view, "Back to editor")
    assert await view.interaction_check(_press(back))


@pytest.mark.asyncio
async def test_cancelled_turn_releases_editor_and_blocks_modal_during_redraw(monkeypatch):
    view = _editor(monkeypatch)
    entered = asyncio.Event()

    async def edit(interaction, **kwargs):
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(menus, "safe_edit", edit)
    guide = _button(view, "Guide")
    task = asyncio.create_task(_dispatch(view, guide, _press(guide)))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        modal = menus._WordsModal(view)
        submit = _press()
        submit.type = discord.InteractionType.modal_submit
        assert not await modal.interaction_check(submit)
        assert submit.response.send_message.await_args.kwargs["ephemeral"]
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    retry = _press()
    retry.type = discord.InteractionType.modal_submit
    assert await modal.interaction_check(retry)


@pytest.mark.asyncio
async def test_editor_ignores_leftover_listeners_only_for_visible_controls(monkeypatch):
    view = _editor(monkeypatch)
    guide = _button(view, "Guide")
    other = discord.ui.View()
    listeners = {765: {"old": SimpleNamespace(view=other)}}
    view.message = SimpleNamespace(
        id=765,
        _state=SimpleNamespace(_view_store=SimpleNamespace(_views=listeners)),
    )
    press = _press(guide)
    press.message = SimpleNamespace(
        id=765,
        flags=SimpleNamespace(ephemeral=True),
        components=[SimpleNamespace(children=list(view.children))],
    )
    assert view.lost_message(view.message)
    assert await view.interaction_check(press)
    form = menus._WordsModal(view)
    press.type = discord.InteractionType.modal_submit
    assert await form.interaction_check(press)
    press.message.flags.ephemeral = False
    assert await form.interaction_check(press)
    press.message.components = [SimpleNamespace(children=[guide])]
    assert not await form.interaction_check(press)
    press.message.components = [SimpleNamespace(children=list(view.children))]
    press.message.id = 766
    assert not await form.interaction_check(press)
    press.message.id = 765
    press.message.components = []
    assert not await form.interaction_check(press)
    press.message.components = [SimpleNamespace(children=list(view.children))]
    monkeypatch.setattr(menus, "was_replaced", lambda *args: True)
    assert not await form.interaction_check(press)
