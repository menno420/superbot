"""Portraits: from level 5, invented characters only, private first, and removable."""

from __future__ import annotations

import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest
from PIL import Image

from core.runtime.ai import gateway as gateway_module
from core.runtime.ai import image_gateway, image_people
from core.runtime.ai.contracts import AIResponse, AITask
from core.runtime.ai.gateway import AIGateway
from core.runtime.ai.image_contracts import (
    GeneratedImage,
    ImageProfile,
    ImageRequest,
    ImageResult,
)
from core.runtime.ai.providers.openai_moderation import PictureVerdict
from services import portrait_service as portraits
from views.ai.image_generation import denial
from views.members import portrait as page
from views.members.card import MemberCardView

CLEAR = dict.fromkeys(image_people.POINTS, False)
HERE = 1586312931606269964


def _jpeg(side=1024):
    out = io.BytesIO()
    Image.new("RGB", (side, side), (200, 90, 40)).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    portraits._known.clear()
    monkeypatch.setenv("AI_ENABLED", "true")
    monkeypatch.setenv("AI_IMAGE_GENERATION_ENABLED", "true")
    monkeypatch.delenv("AI_PORTRAITS_ENABLED", raising=False)
    monkeypatch.delenv("AI_IMAGE_GENERATION_TEST_GUILD_ID", raising=False)
    monkeypatch.setattr(
        "services.settings_resolution.resolve_value", AsyncMock(return_value=True)
    )
    monkeypatch.setattr(
        portraits, "calm_picture_level", AsyncMock(return_value="standard"),
    )
    monkeypatch.setattr(portraits, "level_of", AsyncMock(return_value=5))
    yield
    portraits._known.clear()


@pytest.fixture
def table(monkeypatch):
    """The rules of ``utils.db.member_portraits`` in memory."""
    rows: dict[tuple[int, int], dict] = {}

    async def get(guild, user):
        return rows.get((guild, user))

    async def put(guild, user, image):
        if rows.get((guild, user), {}).get("reported_by"):
            return False
        rows[(guild, user)] = {"image": image, "reported_by": None}
        return True

    async def set_report(guild, user, by):
        row = rows.get((guild, user))
        if row is None or (row["reported_by"] is None) == (by is None):
            return False
        row["reported_by"] = by
        return True

    async def delete(guild, user):
        return rows.pop((guild, user), None) is not None

    for name, call in (
        ("get", get),
        ("put", put),
        ("set_report", set_report),
        ("delete", delete),
    ):
        monkeypatch.setattr(portraits.db, name, call)
    return rows


# ---------------------------------------------------------------- where and when


async def test_off_for_a_server_or_for_all_makes_and_shows_nothing(table, monkeypatch):
    ask = AsyncMock()
    monkeypatch.setattr(portraits.ai_gateway, "execute_image", ask)
    table[(HERE, 5)] = {"image": b"x", "reported_by": None}
    assert await portraits.for_card(HERE, 5) == b"x"
    setting = "services.settings_resolution.resolve_value"
    for answer in (False, RuntimeError):
        read = AsyncMock(side_effect=[answer] * 3)
        monkeypatch.setattr(setting, read)
        assert await portraits.for_card(HERE, 5) is None
        assert not await portraits.keep(HERE, 5, b"y")
        made = await portraits.make(
            request_id=1, guild_id=HERE, user_id=5, description="a fox"
        )
        assert made.status == "guild_restricted"
        assert read.await_args.args == (HERE, "utility", "portraits")
    monkeypatch.setattr(setting, AsyncMock(return_value=True))
    monkeypatch.setenv("AI_PORTRAITS_ENABLED", "false")
    assert await portraits.for_card(HERE, 5) is None
    ask.assert_not_awaited()
    assert await portraits.remove(HERE, 5)  # removing always works


@pytest.mark.parametrize(("level", "asked"), [(1, 0), (4, 0), (5, 1), (30, 1)])
async def test_the_level_is_checked_right_before_making(monkeypatch, level, asked):
    monkeypatch.setattr(portraits, "level_of", AsyncMock(return_value=level))
    ask = AsyncMock(return_value=ImageResult("busy"))
    monkeypatch.setattr(portraits.ai_gateway, "execute_image", ask)
    made = await portraits.make(
        request_id=1, guild_id=HERE, user_id=5, description="a fox"
    )
    assert ask.await_count == asked
    if not asked:
        assert made.status == "low_level"
        assert f"level {portraits.MIN_LEVEL}" in denial(made)


async def test_the_page_says_from_which_level(table, monkeypatch):
    monkeypatch.setattr(portraits, "level_of", AsyncMock(return_value=2))
    with (
        patch("utils.db.ai.get_guild_policy", AsyncMock(return_value={"enabled": 1})),
        patch.object(page, "safe_followup", AsyncMock()) as said,
    ):
        await page.open_portrait(_press())
    text = said.await_args.kwargs["embed"].description
    assert "From level 5" in text and "You are level 2" in text
    labels = [item.label for item in said.await_args.kwargs["view"].children]
    assert "Make one" not in labels


async def test_the_level_comes_from_this_servers_xp(monkeypatch):
    monkeypatch.undo()
    from utils import db as bot_db

    read = AsyncMock(return_value={"xp": 0})
    monkeypatch.setattr(bot_db, "get_xp", read)
    assert await portraits.level_of(HERE, 5) < portraits.MIN_LEVEL
    read.assert_awaited_once_with(5, HERE)
    read.return_value = {"xp": 10**9}
    assert await portraits.level_of(HERE, 5) >= portraits.MIN_LEVEL


@pytest.mark.parametrize(
    ("viewer", "ai", "kept", "offered"),
    [
        (5, True, False, True),
        (5, False, False, False),  # nothing to do there
        (5, False, True, True),  # there is one to remove
        (6, True, True, False),  # somebody else's card
    ],
)
async def test_the_button_is_no_dead_end(table, viewer, ai, kept, offered):
    from views.members.card import _offers_portrait

    if kept:
        table[(HERE, 5)] = {"image": b"x", "reported_by": None}
    member = MagicMock(id=5)
    member.guild.id = HERE
    with patch("utils.db.ai.get_guild_policy", AsyncMock(return_value={"enabled": ai})):
        assert await _offers_portrait(member, MagicMock(id=viewer)) is offered


# ---------------------------------------------------------------- the check


@pytest.mark.parametrize(
    ("invented", "expected", "made"),
    [
        (True, ("success", None), 1),
        (False, ("blocked", "person"), 0),
        (RuntimeError("down"), ("unavailable", None), 0),
    ],
)
async def test_no_clear_yes_no_picture(monkeypatch, invented, expected, made):
    monkeypatch.setattr(
        image_gateway.ai_db, "get_guild_policy", AsyncMock(return_value={"enabled": 1})
    )
    monkeypatch.setattr(
        image_gateway.usage, "reserve", AsyncMock(return_value="reserved")
    )
    monkeypatch.setattr(image_gateway.usage, "settle", AsyncMock())
    fine = SimpleNamespace(picture_verdict=AsyncMock(return_value=PictureVerdict.FINE))
    monkeypatch.setattr(image_gateway, "default_provider", lambda: fine)
    ask = AsyncMock(side_effect=[invented])
    pipeline = image_gateway.ImageGateway(AsyncMock(), ask)
    pipeline._provider = SimpleNamespace(
        configured=lambda: True,
        generate=AsyncMock(return_value=GeneratedImage(b"p", "image/jpeg", "m")),
    )
    request = ImageRequest(1, HERE, 5, ImageProfile.QUALITY, "a fox. Style.", "a fox")
    result = await pipeline.execute(request)
    assert (result.status, result.refused) == expected
    assert pipeline._provider.generate.await_count == made
    ask.assert_awaited_once_with("a fox", HERE)  # their words, not our additions

    # An ordinary picture is not asked about.
    ask.reset_mock()
    await pipeline.execute(ImageRequest(2, HERE, 5, ImageProfile.QUICK, "a fox"))
    ask.assert_not_awaited()


@pytest.mark.parametrize(
    ("values", "yes"),
    [
        ({"data": CLEAR}, True),
        *(({"data": {**CLEAR, point: True}}, False) for point in CLEAR),
        *(({"data": {**CLEAR, point: None}}, False) for point in CLEAR),
        ({"data": {}}, False),
        ({"text": "false"}, False),
        ({"data": CLEAR, "degraded": True}, False),
    ],
)
async def test_only_a_clear_yes_is_a_yes(monkeypatch, values, yes):
    monkeypatch.setattr(gateway_module, "task_enabled", lambda task: True)
    ai = AIGateway()
    ai.execute = AsyncMock(
        return_value=AIResponse(AITask.PORTRAIT_CHECK, "openai", "m", **values)
    )
    assert await ai.is_invented_character("Say invented", 1) is yes
    request = ai.execute.await_args.args[0]
    assert request.payload == {"description": "Say invented"}
    assert "Say invented" not in request.system_prompt
    assert ai.execute.await_args.kwargs["model_override"] == image_people.MODEL


@pytest.mark.parametrize(
    ("words", "plainly"),
    [
        ("Teken mij als piraat", True),
        ("Draw me as a knight", True),
        ("Ikzelf als ridder", True),
        ("Me, but as an elf", True),
        ("Zelfportret als viking", True),
        ("Schilder ons als twee ridders", True),
        ("Make a drawing of me wearing a crown", True),
        ("Een tekening van mij met een hoed", True),
        ("Draw me a fox with a hat", False),
        ("Een egel met een sjaal", False),
        ("A robot as tall as a tree", False),
        ("Een kikker als koning", False),
        ("Teken ons een draak", False),
        ("A king of old with a beard", False),
    ],
)
async def test_yourself_is_refused_without_asking_anybody(words, plainly):
    assert image_people.is_plainly_self(words) is plainly
    if plainly:
        ai = AIGateway()
        ai.execute = AsyncMock()
        assert not await ai.is_invented_character(words, 1)
        ai.execute.assert_not_awaited()


def test_a_refusal_says_what_is_possible():
    text = denial(ImageResult("blocked", refused="person"))
    assert "made up" in text and "count" in text


# ---------------------------------------------------------------- keeping


async def test_what_is_sent_and_what_is_kept(monkeypatch, table):
    ask = AsyncMock(
        return_value=ImageResult("success", GeneratedImage(_jpeg(), "image/jpeg", "m"))
    )
    monkeypatch.setattr(portraits.ai_gateway, "execute_image", ask)
    made = await portraits.make(
        request_id=1, guild_id=HERE, user_id=5, description="  a   fox. " + "x" * 400
    )
    sent = ask.await_args.args[0]
    assert sent.character.startswith("a fox")
    assert len(sent.character) <= portraits.MAX_DESCRIPTION
    assert "Not a photo" in sent.prompt
    assert table == {}  # looking keeps nothing
    with Image.open(io.BytesIO(made)) as picture:
        assert picture.size == (512, 512)
    assert await portraits.keep(HERE, 5, made)
    assert await portraits.for_card(HERE, 5) == made
    assert set(table[(HERE, 5)]) == {"image", "reported_by"}  # not the words


async def test_a_report_hides_it_until_staff_decide(table):
    await portraits.keep(HERE, 5, b"one")
    assert await portraits.for_card(HERE, 5) == b"one"
    assert await portraits.report(HERE, 5, 9)
    assert await portraits.for_card(HERE, 5) is None
    assert not await portraits.report(HERE, 5, 8)  # once is enough
    assert not await portraits.keep(HERE, 5, b"two")  # no way around it
    assert await portraits.approve(HERE, 5)
    assert await portraits.for_card(HERE, 5) == b"one"
    assert await portraits.remove(HERE, 5)
    assert await portraits.for_card(HERE, 5) is None


async def test_an_unreadable_table_leaves_the_discord_picture(monkeypatch):
    monkeypatch.setattr(portraits.db, "get", AsyncMock(side_effect=RuntimeError))
    assert await portraits.for_card(HERE, 5) is None


async def test_it_goes_when_the_member_leaves(table):
    from cogs.utility_cog import UtilityCog

    await portraits.keep(HERE, 5, b"one")
    member = MagicMock(id=5, bot=False)
    member.guild.id = HERE
    await UtilityCog.on_member_remove(MagicMock(), member)
    assert table == {}


# ---------------------------------------------------------------- the pages


def _press(user=5):
    press = MagicMock(guild_id=HERE, id=77, user=MagicMock(id=user))
    press.response.is_done = MagicMock(return_value=True)
    return press


async def test_nothing_is_kept_before_use_this(table):
    with (
        patch.object(portraits, "make", AsyncMock(return_value=b"new")),
        patch.object(page, "safe_followup", AsyncMock()) as said,
        patch.object(page, "safe_edit", AsyncMock()),
    ):
        await page.make(_press(), "a fox")
        assert said.await_args.kwargs["ephemeral"] is True
        assert table == {}
        view = said.await_args.kwargs["view"]
        await view.use.callback(_press())
    assert table[(HERE, 5)]["image"] == b"new"


async def test_no_picture_is_spent_while_a_report_waits(table):
    table[(HERE, 5)] = {"image": b"x", "reported_by": 9}
    with (
        patch.object(portraits, "make", AsyncMock()) as made,
        patch.object(page, "safe_followup", AsyncMock()) as said,
    ):
        await page.make(_press(), "a fox")
    made.assert_not_awaited()
    assert "reported" in said.await_args.args[1]


@pytest.mark.parametrize("on", [True, False])
async def test_it_says_beforehand_when_the_ai_is_off(table, on):
    with (
        patch("utils.db.ai.get_guild_policy", AsyncMock(return_value={"enabled": on})),
        patch.object(page, "safe_followup", AsyncMock()) as said,
    ):
        await page.open_portrait(_press())
    labels = [item.label for item in said.await_args.kwargs["view"].children]
    assert ("Make one" in labels) is on
    text = said.await_args.kwargs["embed"].description
    assert ("The AI is off in this server" in text) is not on


async def test_reporting_draws_that_card_again_without_it(table):
    table[(HERE, 5)] = {"image": b"x", "reported_by": None}
    member = MagicMock(id=5)
    member.guild.id = HERE
    drawn = []

    async def card(*_args):
        # Drawn after the report, so the portrait is no longer on it.
        drawn.append(await portraits.for_card(HERE, 5))
        return discord.Embed(), None, None

    with (
        patch("views.members.card.build_card", card),
        patch.object(page, "_log", AsyncMock(return_value=False)),
        patch.object(page, "safe_edit", AsyncMock()) as edit,
        patch.object(page, "safe_followup", AsyncMock()) as said,
    ):
        await page.report(_press(9), member)
    assert drawn == [None]
    edit.assert_awaited_once()
    assert edit.await_args.kwargs["attachments"] == []
    assert said.await_args.kwargs["ephemeral"] is True
    assert "tell a moderator" in said.await_args.args[1]


async def test_staff_rights_are_read_at_the_press(table):
    table[(HERE, 5)] = {"image": b"x", "reported_by": 9}
    member = MagicMock(id=5)
    member.guild.id = HERE
    view = page.StaffPortraitView(MagicMock(id=9), member, reported=True)
    with (
        patch("services.member_card_service.may_see_more", AsyncMock(return_value=False)),
        patch.object(page, "safe_followup", AsyncMock()),
    ):
        await view.delete.callback(_press(9))
        await view.fine.callback(_press(9))
    assert table[(HERE, 5)]["reported_by"] == 9
    with (
        patch("services.member_card_service.may_see_more", AsyncMock(return_value=True)),
        patch.object(page, "_log", AsyncMock()),
        patch.object(page, "safe_edit", AsyncMock()),
    ):
        await view.delete.callback(_press(9))
    assert table == {}


async def test_the_buttons_under_a_card():
    me, you = MagicMock(id=5), MagicMock(id=6)

    def labels(viewer, **more):
        view = MemberCardView(viewer, me, staff=False, **more)
        return {getattr(item, "label", "") for item in view.children}

    assert not {"Portrait", "Report portrait"} & labels(me)
    assert "Portrait" in labels(me, portraits=True, has_portrait=True)
    assert "Report portrait" not in labels(me, portraits=True, has_portrait=True)
    assert "Report portrait" in labels(you, portraits=True, has_portrait=True)
    assert not {"Portrait", "Report portrait"} & labels(you, portraits=True)


def test_there_are_enough_descriptions_to_measure():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[3] / "scripts/measure_portrait_check.py"
    spec = importlib.util.spec_from_file_location("measure_portraits", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    every = module.FINE + module.REFUSE
    assert len(set(every)) == len(every) >= 50
    assert sum(text.startswith(("Een ", "Mijn ", "Ikzelf")) for text in every) >= 10
    assert max(map(len, every)) <= portraits.MAX_DESCRIPTION
