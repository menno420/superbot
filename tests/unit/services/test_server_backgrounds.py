"""Backgrounds a server had made: checked, limited, only its own, and never breaking a picture."""

from __future__ import annotations

import io
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from PIL import Image

from core.runtime.ai.image_contracts import GeneratedImage, ImageResult
from services import score_picture_service as pictures
from services import server_background_service as own
from utils import scenes
from utils.member_card import MemberFacts, render_member_card
from views import own_background as ui
from views import score_style


def _jpeg(colour=(200, 40, 40), side=1024):
    out = io.BytesIO()
    Image.new("RGB", (side, side), colour).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture(autouse=True)
def _clean():
    scenes.OWN.clear()
    yield
    scenes.OWN.clear()


@pytest.fixture
def table(monkeypatch):
    rows = {(1, 7): {"name": "Island", "image": _jpeg()}}
    get = AsyncMock(side_effect=lambda guild, number: rows.get((guild, number)))
    monkeypatch.setattr(own.db, "get", get)
    monkeypatch.setattr(own.db, "of_guild", AsyncMock(return_value=[{"background_id": 7, "name": "Island"}]))
    return get


@pytest.mark.parametrize("value", ["own:x", "own:", "own:1; drop", "sky", None, 7, "own:" + "9" * 30])
def test_other_words_are_not_a_key(value):
    assert not own.is_key(value)


async def test_only_the_server_that_has_it_can_use_it(table):
    assert await own.load(1, "own:7")
    assert await own.load(1, "own:7") and table.await_count == 1  # read once, then kept
    assert not await own.load(2, "own:7")  # in memory already, and still not theirs
    assert not await own.load(1, "own:8")


async def test_a_style_that_is_gone_counts_as_automatic(table, monkeypatch):
    saved = AsyncMock(return_value="own:7")
    monkeypatch.setattr("services.settings_resolution.resolve_value", saved)
    assert await pictures.load_style(1) == "own:7"
    assert pictures.scene_for("own:7", "sea") == "own:7"
    saved.return_value = "own:8"
    assert await pictures.load_style(1) == "auto"


async def test_a_card_is_really_drawn_on_it(table):
    await own.load(1, "own:7")
    data = render_member_card(MemberFacts("Sam"), "own:7")
    r, g, b = Image.open(io.BytesIO(data)).convert("RGB").getpixel((5, 5))
    assert r > 150 and g < 90 and b < 90


async def test_a_broken_picture_is_only_a_missing_one(monkeypatch):
    monkeypatch.setattr(own.db, "get", AsyncMock(return_value={"name": "x", "image": b"no picture"}))
    assert not await own.load(1, "own:7")
    monkeypatch.setattr(own.db, "get", AsyncMock(side_effect=RuntimeError))
    assert not await own.load(1, "own:7")


async def test_what_is_kept_is_small():
    with Image.open(io.BytesIO(await own.shrink(_jpeg()))) as kept:
        assert kept.size == (960, 960) and kept.format == "JPEG"


def test_every_scene_can_be_drawn_and_all_fit_one_menu():
    assert len(pictures.STYLES) + own.MOST <= 25
    assert 1 + len(scenes.SCENES) + own.MOST <= 25
    for key in scenes.SCENES:
        assert scenes.open_canvas(key, 200, 90).width == 200
    for key in ("village", "library", "harbour", "blossom", "dragon", "ruins", "swamp", "castle"):
        assert (scenes._FILES / f"{key}.jpg").is_file()


def test_the_wish_is_one_short_line_with_our_rules():
    text = own.prompt_for("a  castle\n\nin the sky. " + "x" * 900)
    assert text.startswith("a castle in the sky.") and "No people, no text" in text
    assert "\n" not in text and len(text) < 700
    assert own.clean_name("   ") == "Our background" and len(own.clean_name("y" * 99)) == own.MAX_NAME


# ------------------------------------------------------------ the pages


def _press():
    press = MagicMock(spec=discord.Interaction)
    press.id, press.guild = 99, SimpleNamespace(id=1)
    press.user = SimpleNamespace(id=5)
    press.message = None
    return press


@pytest.fixture
def page(monkeypatch, table):
    seen = SimpleNamespace(
        may=AsyncMock(return_value=True), ask=AsyncMock(return_value=ImageResult("success", GeneratedImage(_jpeg(), "image/jpeg", "m"))),
        told=AsyncMock(), shown=AsyncMock(), save=AsyncMock(), keep=AsyncMock(return_value="own:9"), remove=AsyncMock(return_value=True),
    )
    monkeypatch.setattr(pictures, "may_choose", seen.may)
    monkeypatch.setattr(ui.ai_gateway, "execute_image", seen.ask)
    monkeypatch.setattr(own, "keep", seen.keep)
    monkeypatch.setattr(own, "remove", seen.remove)
    for module in (ui, score_style):
        monkeypatch.setattr(module, "safe_defer", AsyncMock(return_value=True))
        monkeypatch.setattr(module, "safe_followup", seen.told)
        monkeypatch.setattr(module, "safe_edit", seen.shown)
    monkeypatch.setattr("services.settings_mutation.SettingsMutationPipeline.set_value", seen.save)
    return seen


async def test_making_one_saves_nothing_until_use_this(page):
    await ui.make(_press(), "a castle in the sky", "Sky castle")
    request = page.ask.await_args.args[0]
    assert (request.request_id, request.guild_id, request.user_id) == (99, 1, 5)
    page.keep.assert_not_awaited()
    view = page.told.await_args.kwargs["view"]
    await view.use.callback(_press())
    assert page.keep.await_args.args[:2] == (1, "Sky castle")
    assert page.save.await_args.args[1:4] == ("leaderboard", "picture_style", "own:9")


async def test_no_right_or_no_room_costs_no_picture(page, monkeypatch):
    page.may.return_value = False
    await ui.make(_press(), "a castle", "x")
    page.may.return_value = True
    monkeypatch.setattr(own, "of_server", AsyncMock(return_value=[("own:1", "a")] * own.MOST))
    await ui.make(_press(), "a castle", "x")
    page.ask.assert_not_awaited()
    assert "Remove" in page.told.await_args.args[1]


async def test_the_right_is_asked_again_at_use_this(page):
    await ui.make(_press(), "a castle", "x")
    view = page.told.await_args.kwargs["view"]
    page.may.return_value = False
    await view.use.callback(_press())
    page.keep.assert_not_awaited()


async def test_a_refused_picture_says_why(page):
    page.ask.return_value = ImageResult("blocked", refused="description")
    await ui.make(_press(), "something bad", "x")
    assert "safety check" in page.told.await_args.args[1]


async def test_a_style_that_was_not_saved_leaves_no_picture_behind(page):
    from services.settings_mutation import SettingsMutationError

    await ui.make(_press(), "a castle", "x")
    page.save.side_effect = SettingsMutationError("no")
    await page.told.await_args.kwargs["view"].use.callback(_press())
    page.remove.assert_awaited_once_with(1, "own:9")


def _labels(view):
    return [item.label for item in view.children if isinstance(item, discord.ui.Button)]


async def test_the_style_page_shows_only_what_makes_sense(table):
    await own.load(1, "own:7")
    user = SimpleNamespace(id=5)
    assert _labels(score_style.ScoreStyleView(user, "sky", "auto")) == ["Use this style"]
    assert _labels(score_style.ScoreStyleView(user, "sky", "auto", ai=True)) == ["Use this style", "Have one made"]
    view = score_style.ScoreStyleView(user, "own:7", "auto", [("own:7", "Island")], ai=True)
    assert _labels(view) == ["Use this style", "Have one made", "Remove"]
    assert score_style.style_label("own:7") == "🖼️ Island"
    assert score_style.style_label("own:8") == "🖼️ Our background"


async def test_removing_the_one_in_use_goes_back_to_automatic(page):
    await own.load(1, "own:7")
    view = score_style.ScoreStyleView(SimpleNamespace(id=5), "own:7", "own:7", [("own:7", "Island")])
    await view.remove.callback(_press())
    assert page.save.await_args.args[3] == "auto"
    page.remove.assert_awaited_once_with(1, "own:7")


@pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="needs a real database")
async def test_on_a_real_database():
    import asyncio

    from utils import db as bot_db
    from utils.db import server_backgrounds as table_

    await bot_db.init()
    guild = 990_131
    try:
        await table_.delete_backgrounds_of_guild(guild)
        made = await asyncio.gather(*(own.keep(guild, f"n{i}", _jpeg(side=8), 5) for i in range(6)))
        kept = [key for key in made if key]
        assert len(kept) == own.MOST  # six at once do not pass the limit
        assert await own.load(guild, kept[0]) and not await own.load(guild + 1, kept[1])
        assert await own.remove(guild, kept[0]) and not await own.load(guild, kept[0])
        assert await own.forget_guild(guild) == own.MOST - 1
    finally:
        await table_.delete_backgrounds_of_guild(guild)
        await bot_db.close()
