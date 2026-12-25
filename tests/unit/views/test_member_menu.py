"""Member journeys exercise the production picker and the audited write boundary."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import member_menu as menus
from services.help_projection import HelpProjection
from views.profile import menu


@pytest.fixture
def rows(monkeypatch):
    state = {}

    async def read(user_id, guild_id, key):
        await asyncio.sleep(0)
        return state.get((user_id, guild_id, key))

    async def write(*, user_id, guild_id, actor_id, key, value=None):
        assert actor_id == user_id
        if value is None:
            state.pop((user_id, guild_id, key), None)
        else:
            state[user_id, guild_id, key] = {"value":value}

    pipe = MagicMock(set_preference=write, clear_preference=write)
    monkeypatch.setattr(menus.storage, "get_preference", read)
    monkeypatch.setattr(menus, "ParticipationMutationPipeline", lambda: pipe)
    return state


def options(page):
    return [opt.value for item in page.children if isinstance(item, discord.ui.Select) for opt in item.options]


async def test_live_registry_includes_member_games_and_no_admin():
    choices = menus.available(HelpProjection.registry_defaults("user"))
    assert "hub:btd6" in choices
    assert "hub:admin" not in choices
    assert "game:rps_tournament" in choices
    assert "hub:moderation" not in menus.available(HelpProjection.registry_defaults("administrator"))


async def test_play_hide_restore_and_isolation(rows):
    member = MagicMock(id=42)
    names = menus.available(HelpProjection.registry_defaults("user"))
    key = "game:rps_tournament"
    def page(saved, **kwargs):
        return menu.MenuPage(member, names, saved, **kwargs)

    assert key in options(page(await menus.choices(42,1), games=True))
    assert await menus.change(42,1,"hide",key,names)
    assert not await menus.change(42,1,"hide",key,names)
    stored = await menus.choices(42,1)
    assert key not in options(page(stored, games=True))
    assert key in options(page(stored, editing=True))
    assert not (await menus.choices(42,2)).hidden
    assert not (await menus.choices(43,1)).hidden
    assert await menus.change(42,1,"restore",key,names)
    assert key in options(page(await menus.choices(42,1), games=True))
    assert not rows


async def test_concurrent_pin_hide_and_reset(rows):
    names = {"hub:btd6":"BTD6","game:fishing":"Fishing"}
    await asyncio.gather(menus.change(7,1,"pin","hub:btd6",names),
                         menus.change(7,1,"hide","game:fishing",names))
    saved = await menus.choices(7,1)
    assert saved.pins == ("hub:btd6",)
    assert saved.hidden == ("game:fishing",)
    assert await menus.change(7,1,"reset","",names)
    assert not rows


async def test_removed_features_and_page_limits(rows):
    names = {f"game:{i}":str(i) for i in range(54)}
    saved = menus.Choices.parse({"pins":["missing", 4], "hidden":list(names)})
    for editing in (False,True):
        page = menu.MenuPage(MagicMock(id=1), names, saved, editing=editing, games=True)
        assert "missing" not in options(page)
        assert len(page.to_components()) <= 5
        assert all(len(item.options)<=25 for item in page.children if isinstance(item,discord.ui.Select))
        assert page.all_features in page.children
    with pytest.raises(ValueError):
        await menus.change(7,1,"pin","missing",names)
    assert not rows


async def test_challenges_fail_closed_and_respect_target(rows,monkeypatch):
    rows[42,1,"help.rps_invites"]={"value":"stop"}
    assert not await menus.shares_wallet(42,1)
    rows[42,1,"help.share_wallet"]={"value":"share"}
    assert await menus.shares_wallet(42,1)
    assert not await menus.shares_wallet(42,2)
    rows[42,1,"help.share_wallet"]={"value":"retired"}
    assert not await menus.shares_wallet(42,1)
    assert not await menus.allows_challenges(42,1)
    assert await menus.allows_challenges(42,2)
    assert await menus.allows_challenges(43,1)
    monkeypatch.setattr(menus.storage,"get_preference",AsyncMock(side_effect=RuntimeError))
    assert not await menus.allows_challenges(42,1)
    assert not await menus.shares_wallet(42,1)


async def test_failed_save_has_no_success_event(monkeypatch):
    interaction=MagicMock(id=2,guild_id=1,user=MagicMock(id=42))
    monkeypatch.setattr(menu,"safe_defer",AsyncMock(return_value=True))
    reply=AsyncMock()
    monkeypatch.setattr(menu,"safe_followup",reply)
    monkeypatch.setattr(menu,"catalog",AsyncMock(return_value={"hub:games":"Games"}))
    monkeypatch.setattr(menus,"change",AsyncMock(side_effect=RuntimeError("private")))
    commit=MagicMock()
    monkeypatch.setattr(menu.usage,"committed",commit)
    await menu.save(interaction,"pin","hub:games")
    commit.assert_not_called()
    assert reply.await_args.kwargs["ephemeral"]
    assert "private" not in reply.await_args.args[1]


async def test_customize_links_to_layout_without_an_extra_row_or_write(rows, monkeypatch):
    from views import private_panel
    from views.settings import destinations

    member = MagicMock(id=42)
    names = {f"game:{i}": str(i) for i in range(54)}
    saved = menus.Choices.parse({"pins": ["game:1"], "hidden": ["game:2"]})
    normal = menu.MenuPage(member, names, saved)
    page = menu.MenuPage(member, names, saved, editing=True)
    assert normal.customize.label == "Customize"
    assert page.customize.label == "Help layout"
    assert len(page.to_components()) == 5
    assert page.next_page in page.children and page.reset in page.children
    interaction = MagicMock(user=member, guild_id=1)
    panel = (discord.Embed(), discord.ui.View())
    opener = AsyncMock(return_value=panel)
    deliver = AsyncMock()
    monkeypatch.setattr(menu, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(destinations, "open_destination", opener)
    monkeypatch.setattr(private_panel, "private_response", deliver)
    await page.customize.callback(interaction)
    opener.assert_awaited_once_with(interaction, "member:help.home_look")
    deliver.assert_awaited_once_with(interaction, *panel)
    assert not rows
