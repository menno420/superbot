"""The member card shows what may be shown, and staff facts only to staff."""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import member_card_service as cards
from utils.member_card import HEIGHT, WIDTH, MemberFacts, render_member_card
from utils.scenes import SCENES
from views.members import card as ui

NOW = datetime(2026, 12, 25, tzinfo=timezone.utc)


@pytest.mark.parametrize("days,said", [
    (0, "today"), (1, "1 day"), (4, "4 days"), (30, "1 month"), (95, "3 months"), (365, "1 year"), (2200, "6 years"),
])
def test_how_long(days, said):
    assert cards.how_long(NOW - timedelta(days=days), NOW) == said


@pytest.mark.parametrize("scene", list(SCENES))
@pytest.mark.parametrize("member", [
    MemberFacts("Sam", "Story Seeker", 4, 83, 300, (("Server rank", "#2"), ("Here for", "4 days"), ("On Discord", "since 2019"))),
    MemberFacts("Bartholomew the Extremely Long Name " * 3, None, 9999, 0, 0, (("Server rank", "#1,204,331"),)),
    MemberFacts("🦊", facts=()),
])
def test_every_card_can_be_drawn(scene, member):
    from PIL import Image

    data = render_member_card(member, scene, b"not a picture")
    assert Image.open(io.BytesIO(data)).size == (WIDTH, HEIGHT)
    assert len(data) < 400_000


def _member(ident=5, *, bot=False):
    member = MagicMock(spec=discord.Member)
    member.configure_mock(
        id=ident, bot=bot, display_name="Sam", mention=f"<@{ident}>", joined_at=NOW, created_at=NOW,
        guild=MagicMock(id=1), roles=[], timed_out_until=None,
    )
    member.is_timed_out.return_value = False
    return member


@pytest.fixture
def data(monkeypatch):
    monkeypatch.setattr("services.xp_helpers.build_rank_card_data", AsyncMock(return_value=SimpleNamespace(
        level=4, current=83, needed=300, xp_rank=2,
    )))
    monkeypatch.setattr("services.title_service.equipped_title", AsyncMock(return_value=SimpleNamespace(name="Story Seeker")))
    hidden = AsyncMock(return_value=set())
    monkeypatch.setattr("services.score_service.hidden_members", hidden)
    return hidden


async def test_a_hidden_member_shows_no_level_rank_or_title_to_others(data):
    data.return_value = {5}
    about, hidden = await cards.facts(_member(), _member(6))
    assert hidden and about.level is None and about.title is None
    assert [label for label, _ in about.facts] == ["Here for", "Discord since"]
    about, hidden = await cards.facts(_member(), _member())
    assert hidden and about.level is None
    about, hidden = await cards.facts(_member(), _member(), private=True)
    assert not hidden and about.level == 4 and about.facts[0] == ("Server rank", "#2")


async def test_a_bot_has_no_level(data):
    about, _ = await cards.facts(_member(bot=True), _member(6))
    assert about.level is None


async def _labels(monkeypatch, viewer, staff):
    monkeypatch.setattr(cards, "may_see_more", AsyncMock(return_value=staff))
    monkeypatch.setattr(ui, "may_attach", lambda *_a: False)
    embed, file, view = await ui.build_card(_member(), viewer, MagicMock())
    assert file is None and "Level 4" in embed.description
    assert "`5`" not in str(embed.to_dict())  # the user ID is for staff only
    return [button.label for button in view.children] if view else []


async def test_buttons_fit_who_looks(data, monkeypatch):
    assert await _labels(monkeypatch, _member(), False) == ["My SuperBot", "My character"]  # no pictures here, so no background either
    assert await _labels(monkeypatch, _member(6), False) == []
    assert await _labels(monkeypatch, _member(6), True) == ["Staff view"]


async def test_the_staff_view_asks_again_at_the_press(monkeypatch):
    told, read = AsyncMock(), AsyncMock(return_value=[("Warnings", "3")])
    monkeypatch.setattr(ui, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(ui, "safe_followup", told)
    monkeypatch.setattr(cards, "staff_facts", read)
    view = ui.MemberCardView(_member(6), _member(), staff=True)
    monkeypatch.setattr(cards, "may_see_more", AsyncMock(return_value=False))
    await view.staff_view.callback(MagicMock())
    read.assert_not_awaited()
    assert "only for staff" in told.await_args.args[1]
    monkeypatch.setattr(cards, "may_see_more", AsyncMock(return_value=True))
    viewer = _member(6)
    guild = viewer.guild
    guild.unavailable = False
    guild.get_member.return_value = viewer
    await view.staff_view.callback(SimpleNamespace(guild=guild, user=viewer))
    assert told.await_args.kwargs["ephemeral"] is True
    assert told.await_args.kwargs["embed"].fields[0].value == "3"


async def test_staff_facts(monkeypatch):
    monkeypatch.setattr("utils.db.get_mod_logs", AsyncMock(return_value=[{"action": "warn", "reason": None}]))
    monkeypatch.setattr("utils.db.get_warnings", AsyncMock(return_value=1))
    monkeypatch.setattr("utils.db.tickets.ticket_count_open_for_user", AsyncMock(return_value=0))
    got = dict(await cards.staff_facts(_member()))
    assert got["User ID"] == "`5`" and got["Warnings"] == "1" and got["Last actions"] == "Warned: no reason"
    assert all(got.values())


async def test_the_own_background_wins_unless_the_server_has_no_pictures(monkeypatch):
    drawn = []
    monkeypatch.setattr(cards, "render_member_card", lambda _about, scene, _face: drawn.append(scene) or b"x")
    monkeypatch.setattr("services.score_picture_service.avatar", AsyncMock(return_value=None))
    style, own = AsyncMock(return_value="city"), AsyncMock(return_value="server")
    monkeypatch.setattr("services.score_picture_service.load_style", style)
    monkeypatch.setattr(cards, "background_of", own)
    member, about = _member(), MemberFacts("Sam")
    await cards.picture(member, about)
    own.return_value = "sea"
    await cards.picture(member, about)
    await cards.picture(member, about, background="forest")
    await cards.picture(member, about, background="server")
    assert drawn == ["city", "sea", "forest", "city"]
    style.return_value = "none"
    assert await cards.picture(member, about) is None


async def test_a_background_is_kept_only_after_use_this(monkeypatch):
    from views.members import background as bg

    kept, shown = AsyncMock(return_value=True), AsyncMock()
    monkeypatch.setattr(cards, "choose_background", kept)
    monkeypatch.setattr(cards, "picture", AsyncMock(return_value=b"x"))
    monkeypatch.setattr(bg, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(bg, "safe_edit", shown)
    view = bg.BackgroundView(_member(), MemberFacts("Sam"), "server")
    assert view.use.disabled
    pick = next(c for c in view.children if isinstance(c, discord.ui.Select))
    pick._values = ["sea"]
    await pick.callback(MagicMock())
    assert view.background == "sea" and not view.use.disabled
    kept.assert_not_awaited()
    await view.use.callback(MagicMock())
    assert kept.await_args.args[1] == "sea" and view.use.disabled
    assert len([c for c in view.children if isinstance(c, discord.ui.Select)]) == 1


async def test_an_unknown_background_is_not_saved():
    assert await cards.choose_background(_member(), "../../etc") is False


@pytest.mark.parametrize("change", ["revoked", "left", "role", "unavailable"])
async def test_staff_access_lost_while_loading_a_portrait(monkeypatch, change):
    subject, viewer = _member(), _member(6)
    guild = subject.guild
    guild.unavailable = False
    guild.get_member.return_value = viewer
    send = AsyncMock()
    monkeypatch.setattr(ui, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(ui, "safe_followup", send)
    monkeypatch.setattr(cards, "staff_facts", AsyncMock(return_value=[("Warnings", "3")]))
    checks = []

    async def allowed(*args):
        checks.append(args)
        if len(checks) == 2:
            if change == "left":
                guild.get_member.return_value = None
            if change == "role":
                viewer.roles = [SimpleNamespace(id=12)]
            if change == "unavailable":
                guild.unavailable = True
            return change != "revoked"
        return True

    monkeypatch.setattr(cards, "may_see_more", allowed)
    monkeypatch.setattr(
        ui.portrait_service, "of",
        AsyncMock(return_value=SimpleNamespace(image=b"private", reported=True)),
    )
    view = ui.MemberCardView(viewer, subject, staff=True)
    await view.staff_view.callback(SimpleNamespace(guild=guild, user=viewer))
    send.assert_awaited_once()
    assert send.await_args.kwargs == {"ephemeral": True}
