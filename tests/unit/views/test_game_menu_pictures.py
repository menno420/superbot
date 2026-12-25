"""Every game menu has a picture above it, and a game never fails to open over one."""

from __future__ import annotations

import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from PIL import Image

from core.runtime import panel_manager
from services import score_picture_service as pictures
from utils.scenes import SCENES
from utils.score_pictures import render_menu_banner
from utils.subsystem_registry import SUBSYSTEMS
from views import base
from views.games.menu_picture import MENUS, put_above


def test_every_game_has_one():
    games = {
        key for key, meta in SUBSYSTEMS.items() if meta.get("parent_hub") == "games"
    }
    assert games - {"quiz"} <= set(MENUS)  # the quiz draws its own, with the topic
    assert set(MENUS) - {"world"} <= set(SUBSYSTEMS)


@pytest.mark.parametrize("game", list(MENUS))
def test_it_can_be_drawn_and_nothing_is_cut_off(game):
    from utils.card_render import load_font, get_theme

    title, line, scene = MENUS[game]
    assert scene in SCENES
    assert Image.open(io.BytesIO(render_menu_banner(title, line, scene))).size == (
        860,
        220,
    )
    theme = get_theme(None)
    assert load_font(theme.font_bold, 56).getlength(title) <= 700
    assert load_font(theme.font_regular, 28).getlength(line) <= 720


def _source():
    guild = MagicMock(id=1)
    return SimpleNamespace(guild=guild, channel=MagicMock())


@pytest.fixture
def banner(monkeypatch):
    made = AsyncMock(return_value=b"picture")
    monkeypatch.setattr(pictures, "menu_banner", made)
    return made


async def test_the_view_carries_it(banner):
    view, embed = discord.ui.View(), discord.Embed(title="x")
    await put_above(view, embed, "farm", _source())
    assert view.help_nav_card.filename == "farm.jpg" and embed.image.url is None


async def test_no_second_picture_and_none_for_other_menus(banner):
    view, embed = discord.ui.View(), discord.Embed()
    await put_above(view, embed, "moderation", _source())
    await put_above(None, embed, "farm", _source())
    await put_above(view, embed, "farm", SimpleNamespace(guild=None))
    embed.set_image(url="attachment://own.png")
    await put_above(view, embed, "farm", _source())
    banner.assert_not_awaited()
    assert getattr(view, "help_nav_card", None) is None


async def test_a_game_opens_without_it_when_drawing_fails(monkeypatch):
    monkeypatch.setattr(pictures, "menu_banner", AsyncMock(side_effect=RuntimeError))
    view = discord.ui.View()
    await put_above(view, discord.Embed(), "farm", _source())
    assert getattr(view, "help_nav_card", None) is None


async def test_the_style_of_the_server_wins_and_none_means_none(monkeypatch):
    drawn = []
    monkeypatch.setattr(
        pictures,
        "render_menu_banner",
        lambda _t, _l, scene: drawn.append(scene) or b"x",
    )
    monkeypatch.setattr(pictures, "may_attach", lambda *_a: True)
    style = AsyncMock(return_value="auto")
    monkeypatch.setattr(pictures, "load_style", style)
    pictures._banners.clear()
    guild = SimpleNamespace(id=1)
    for value in ("auto", "castle", "castle", "none"):
        style.return_value = value
        got = await pictures.menu_banner(guild, None, "Farm", "hens", "fields")
    pictures._banners.clear()
    assert drawn == ["fields", "castle"] and got is None  # and drawn once each


async def test_both_ways_to_send_a_menu_pass_it_on(monkeypatch):
    view = SimpleNamespace(help_nav_card=discord.File(io.BytesIO(b"x"), "farm.jpg"))
    ctx = MagicMock(send=AsyncMock(return_value=SimpleNamespace(id=9)))
    await base.send_panel(ctx, embed=discord.Embed(), view=view)
    assert ctx.send.await_args.kwargs["file"].filename == "farm.jpg"
    monkeypatch.setattr(
        panel_manager.message_anchor_manager, "get", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(panel_manager.message_anchor_manager, "upsert", AsyncMock())
    await panel_manager.get_or_render_panel(ctx, "mining", discord.Embed(), view)
    assert ctx.send.await_args.kwargs["file"].filename == "farm.jpg"


@pytest.mark.parametrize(
    ("shown", "kept"),
    [("adventure.jpg", True), ("fishing.jpg", False), ("card.png", False)],
)
async def test_back_to_a_menu_keeps_its_own_picture(shown, kept):
    """Back used to throw the picture away: the page is built anew without it."""
    from views.navigation import attach_back_button

    class Menu(discord.ui.View):
        SUBSYSTEM = "adventure"

    async def build(_interaction):
        return discord.Embed(title="Adventures"), Menu()

    page = discord.ui.View()
    attach_back_button(page, label="Back", custom_id="x:back", parent_builder=build)
    picture = SimpleNamespace(filename=shown)
    press = MagicMock(message=SimpleNamespace(id=5, flags=None, attachments=[picture]))
    press.response.is_done = MagicMock(return_value=True)
    press.followup.edit_message = AsyncMock()
    await page.children[0].callback(press)
    sent = press.followup.edit_message.await_args.kwargs["attachments"]
    assert sent == ([picture] if kept else [])
