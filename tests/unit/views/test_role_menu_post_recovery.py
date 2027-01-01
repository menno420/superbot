"""A role menu survives a missing post without advertising a broken link."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

import control_api
from cogs.role_cog import RoleCog
from services import reaction_role_service as service
from utils.role_menu_draft import RoleMenuDraft
from views.roles import role_menu_publish as publishing
from views.roles.role_menu_builder import RoleMenuListView
from views.roles.role_places import role_places_embed


@pytest.mark.asyncio
async def test_raw_deletes_use_one_scoped_update_and_skip_dms(monkeypatch):
    clear = AsyncMock(return_value=1)
    monkeypatch.setattr(service.menus_db, "clear_deleted_menu_posts", clear)
    payload = SimpleNamespace(guild_id=1, channel_id=2, message_id=3, message_ids={3, 4})
    await RoleCog.on_raw_message_delete(None, payload)
    clear.assert_awaited_once_with(1, 2, [3])
    clear.reset_mock()
    await RoleCog.on_raw_bulk_message_delete(None, payload)
    clear.assert_awaited_once()
    guild, channel, ids = clear.await_args.args
    assert (guild, channel, set(ids)) == (1, 2, {3, 4})
    clear.reset_mock()
    payload.message_ids = set()
    await RoleCog.on_raw_bulk_message_delete(None, payload)
    payload.guild_id = None
    payload.message_ids = {3, 4}
    await RoleCog.on_raw_message_delete(None, payload)
    await RoleCog.on_raw_bulk_message_delete(None, payload)
    clear.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["fetch", "edit"])
@pytest.mark.parametrize("status, code", [(404, 10008), (404, 10003), (403, 50013), (503, 0)])
async def test_only_confirmed_missing_message_repairs_a_missed_event(
    monkeypatch, stage, status, code
):
    guild = MagicMock(id=42)
    channel = MagicMock(spec=discord.TextChannel, id=43)
    menu = dict(menu_id=1, guild_id=42, channel_id=43, message_id=44, title="Games")
    monkeypatch.setattr(service, "get_menu", AsyncMock(return_value=menu))
    monkeypatch.setattr(service, "get_menu_options", AsyncMock(return_value=[]))
    monkeypatch.setattr(service, "update_menu", AsyncMock())
    clear = AsyncMock()
    monkeypatch.setattr(service, "menu_posts_deleted", clear)
    monkeypatch.setattr(publishing.resources, "resolve_channel", lambda *a, **k: channel)
    monkeypatch.setattr(publishing, "RoleMenuView", MagicMock())
    monkeypatch.setattr(publishing, "build_menu_message", lambda *a: (MagicMock(), []))
    error = discord.NotFound if status == 404 else discord.HTTPException
    failure = error(MagicMock(status=status, reason="test"), {"code": code, "message": "test"})
    message = SimpleNamespace(edit=AsyncMock(side_effect=failure))
    channel.fetch_message = AsyncMock(return_value=message)
    if stage == "fetch":
        channel.fetch_message.side_effect = failure
    result = await publishing._save(
        MagicMock(), guild, MagicMock(id=5), RoleMenuDraft.from_menu(menu, []), 1, "", lambda: None
    )
    assert result.kind == "unreached" and not result.url
    if code == 10008:
        clear.assert_awaited_once_with(42, 43, [44])
    else:
        clear.assert_not_awaited()


@pytest.mark.asyncio
async def test_all_surfaces_keep_the_draft_but_drop_the_link(monkeypatch):
    guild = MagicMock(id=42, roles=[], features=[])
    guild.by_category.return_value = []
    member = MagicMock(spec=discord.Member, id=9)
    member.guild = guild
    guild.get_member.return_value = member
    channel = MagicMock(id=43)
    channel.name = "games"
    channel.permissions_for.return_value = discord.Permissions.all()
    guild.get_channel.return_value = channel
    interaction = SimpleNamespace(
        guild=guild, channel_id=43, user=member, permissions=discord.Permissions.all()
    )
    menu = dict(menu_id=1, guild_id=42, channel_id=43, message_id=44, title="Games")
    monkeypatch.setattr(service, "list_menus", AsyncMock(return_value=[menu]))
    monkeypatch.setattr(service, "get_menu_options", AsyncMock(return_value=[]))
    view = RoleMenuListView(member, guild, channel)
    for post in (44, None, 45):
        menu["message_id"] = post
        directory = await role_places_embed(interaction, here_only=True)
        help_text = directory.fields[0].value
        assert "timer" in help_text and "moderator" in help_text
        assert "verification" in help_text and "https://" not in help_text
        listing = await view.build_embed()
        page = await control_api._role_menus_state(guild, member)
        [saved] = page["menus"]
        assert saved["draft"]["title"] == "Games"
        assert "Games" in listing.description
        if post:
            url = f"https://discord.com/channels/42/43/{post}"
            assert saved["url"] == url and url in directory.description
            assert "<#43>" in listing.description
        else:
            assert not saved["url"] and "https://" not in directory.description
            assert "not posted" in listing.description


@pytest.mark.asyncio
async def test_two_tabs_and_lost_create_reply(monkeypatch):
    import asyncio

    entered, finish = asyncio.Event(), asyncio.Event()
    rows = [{"channel_id": 88, "menu_id": 1}]
    monkeypatch.setattr(service, "list_menus", AsyncMock(return_value=rows))

    async def write(*args):
        entered.set()
        if writer.await_count == 1:
            await finish.wait()
        rows.append({"channel_id": 42, "menu_id": 2})
        return publishing.Published("posted", menu_id=2)

    writer = AsyncMock(side_effect=write)
    monkeypatch.setattr(publishing, "_publish", writer)

    def send(seen):
        return publishing.publish(
            None,
            SimpleNamespace(id=1),
            None,
            RoleMenuDraft(),
            channel=SimpleNamespace(id=42),
            require_admin=True,
            seen_menus=seen,
        )

    first = asyncio.create_task(send([]))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        assert (await send([])).kind == "refused"
    finally:
        finish.set()
        await first  # Simulate the client never receiving this response.
    assert (await send([])).kind == "refused"
    assert (await send(None)).kind == "refused"
    writer.assert_awaited_once()
    assert (await send(["2"])).kind == "posted"


def test_menu_thread_access_is_checked_again_after_permissions_change():
    channel = MagicMock(spec=discord.Thread)
    me = SimpleNamespace(guild_permissions=discord.Permissions.all_channel())
    channel.guild = SimpleNamespace(id=1, me=me)
    channel.permissions_for.return_value = discord.Permissions.all_channel()
    channel.archived = channel.locked = False
    channel.is_private.return_value = True
    channel.me = None

    def problem():
        return publishing.cannot_post(channel, me, picture=True)

    assert "membership" in problem()
    channel.me = object()
    assert problem() is None
    for attr in ("archived", "locked"):
        setattr(channel, attr, True)
        assert "open thread" in problem()
        setattr(channel, attr, False)
    channel.permissions_for.return_value.send_messages_in_threads = False
    assert "Send Messages in Threads" in problem()
    channel.permissions_for.return_value.send_messages_in_threads = True
    assert problem() is None
    assert publishing.cannot_post(channel, None, picture=False)
