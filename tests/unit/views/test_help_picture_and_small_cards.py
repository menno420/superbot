"""The picture above Help and the small member cards on rankings."""

from __future__ import annotations

import io
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from PIL import Image

from cogs import help_cog
from services import score_picture_service as pictures
from utils.scenes import SCENES
from utils.score_pictures import PictureRow, render_menu_banner, render_ranking

_DISBOT = Path(__file__).resolve().parents[3] / "disbot"


def test_the_painted_ones_come_first():
    assert list(SCENES)[:2] == ["village", "library"] and list(SCENES)[-1] == "plain"


@pytest.mark.parametrize("scene", list(SCENES))
@pytest.mark.parametrize("name", ["Test", "The Extremely Long Name Of A Server " * 4, "🎉🎉", ""])
def test_the_banner_can_be_drawn(scene, name):
    data = render_menu_banner(name, "What would you like to do?", scene)
    assert Image.open(io.BytesIO(data)).size == (860, 220) and len(data) < 200_000


def test_a_ranking_with_and_without_levels():
    for level in (None, 3, 123_456):
        rows = [PictureRow(n, "A Very Long Member Name Indeed", "1,234,567 XP", level=level, own=n == 5) for n in range(1, 6)]
        assert Image.open(io.BytesIO(render_ranking("T", rows, "blossom"))).height == 318 + 22 + 2 * 72


async def test_a_hidden_level_stays_hidden(monkeypatch):
    monkeypatch.setattr("services.score_service.hidden_members", AsyncMock(return_value={2}))
    monkeypatch.setattr("utils.db.get_xp", AsyncMock(return_value={"xp": 1000}))
    got = await pictures.levels(1, [1, 2, 3])
    assert set(got) == {1, 3} and all(isinstance(level, int) for level in got.values())
    monkeypatch.setattr("utils.db.get_xp", AsyncMock(side_effect=RuntimeError))
    assert await pictures.levels(1, [1]) == {}


def _place(may=True):
    guild = MagicMock(id=1)
    guild.name = "Test"
    channel = MagicMock()
    channel.permissions_for.return_value = SimpleNamespace(attach_files=may)
    guild.get_channel_or_thread.return_value = channel
    return guild, channel


async def test_no_banner_without_the_right_or_when_pictures_are_off(monkeypatch):
    style = AsyncMock(return_value="auto")
    monkeypatch.setattr(pictures, "load_style", style)
    guild, channel = _place()
    assert await pictures.help_banner(guild, channel)
    style.return_value = "none"
    assert await pictures.help_banner(guild, channel) is None
    style.return_value = "auto"
    assert await pictures.help_banner(*_place(False)) is None


async def test_help_shows_it_except_in_the_short_look(monkeypatch):
    monkeypatch.setattr(pictures, "help_banner", AsyncMock(return_value=b"picture"))
    look = AsyncMock(return_value="guided")
    monkeypatch.setattr("utils.user_config_accessors.get_choice", look)
    guild, _ = _place()
    gctx = SimpleNamespace(member=SimpleNamespace(id=5, guild=guild), guild_id=1, channel_id=2, thread_id=None)
    projection = help_cog.HelpProjection.registry_defaults("user")
    embed, view = await help_cog.build_help_home(gctx, projection)
    assert isinstance(view.help_nav_card, discord.File)
    assert embed.image.url is None  # not named, so Discord puts it above the text
    _, view = await help_cog.build_help_home(
        gctx, projection, app_permissions=discord.Permissions(send_messages=True, attach_files=False)
    )
    assert view.help_nav_card is None
    assert view.children
    look.return_value = "compact"
    _, view = await help_cog.build_help_home(gctx, projection)
    assert view.help_nav_card is None
    look.return_value = "guided"
    monkeypatch.setattr(pictures, "help_banner", AsyncMock(side_effect=RuntimeError))
    _, view = await help_cog.build_help_home(gctx, projection)
    assert view.help_nav_card is None


def test_everybody_who_opens_help_sends_its_picture_along():
    # Without it an older picture stays, or Help comes without one.
    for path in _DISBOT.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for call in re.finditer(r"= await resolve_help_panel_state\(interaction\)", text):
            assert "help_nav_" in text[call.end() : call.end() + 420], path


def test_an_ordinary_name_is_not_cut_off_on_the_podium():
    # "MennoTest420" became "MennoTest…" when the letters grew (seen live).
    from utils.scenes import open_canvas
    from utils.score_pictures import _that_fits

    canvas = open_canvas("sky", 760, 400)
    size = _that_fits(canvas, "MennoTest420", 184, (24, 21, 18))
    assert canvas.draw.textlength("MennoTest420", canvas.font(size, bold=True)) <= 184
    assert _that_fits(canvas, "Sam", 184, (24, 21, 18)) == 24
