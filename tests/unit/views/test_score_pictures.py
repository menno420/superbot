"""Pictures with a background: drawing them, a server's style, the style page,
and that a quiz or a board without one still says everything.
"""

from __future__ import annotations

import asyncio
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs import leaderboard_cog
from cogs.leaderboard.schemas import LEADERBOARD_SETTINGS
from services import score_picture_service as pictures
from services.quiz import topics
from services.quiz.match import MODES, Match
from services.quiz.questions import Question, RoundQuestion
from services.rank_providers import Standing, get_provider, provider_names
from utils.card_render import CardCanvas
from utils.scenes import SCENES, open_canvas
from utils.score_pictures import (
    PictureRow,
    render_quiz_banner,
    render_quiz_result,
    render_ranking,
)
from views import score_style
from views.quiz import group, solo
from views.quiz.pictures import edit_fields

# ruff: noqa: S101


def _size(data: bytes | None) -> tuple[int, int]:
    from PIL import Image

    assert data is not None
    return Image.open(io.BytesIO(data)).size


def _questions(count: int) -> list[RoundQuestion]:
    return [
        RoundQuestion(
            Question(f"q{n}", "norse", "k", 1, f"Q{n}?", "yes", ("a", "b", "c"), ""),
            ("yes", "a", "b", "c"),
            0,
        )
        for n in range(count)
    ]


def _user(uid: int = 1) -> MagicMock:
    user = MagicMock(spec=discord.Member)
    user.id = uid
    user.display_name = f"Member {uid}"
    user.display_avatar = MagicMock(url=f"https://cdn/{uid}.png")
    user.mention = f"<@{uid}>"
    return user


# ------------------------------------------------------------------- drawing


@pytest.mark.parametrize("scene", list(SCENES))
def test_every_scene_can_carry_every_picture(scene):
    rows = [PictureRow(n, f"Name {n}", f"{n} right", own=n == 5) for n in range(1, 6)]
    assert _size(render_quiz_banner("T", "Question 1", "0 right", scene)) == (760, 190)
    assert _size(render_quiz_result("N", "1 of 2 right", "x", scene))[0] == 760
    assert _size(render_ranking("T", rows, scene))[0] == 760


def test_odd_input_never_breaks_a_picture():
    assert render_ranking("T", [], "sky") is None
    one = PictureRow(1, "🎉", "1,234,567,890 🪙" * 5, avatar=b"not a picture")
    assert render_ranking("x" * 300, [one], "no-such-scene")
    assert render_quiz_result("n", "h", "d", "sky", marks=[True, False] * 40)
    assert render_quiz_banner("t", "p", "s", "sky", marks=[None], total=20)


@pytest.mark.parametrize("level", [None, 12])
def test_no_score_is_cut_off_on_any_board(monkeypatch, level):
    """A name may be shortened, a score never: not on the podium, not below it."""
    cut = []
    fit = CardCanvas.fit

    def look(self, text, font, room):
        short = fit(self, text, font, room)
        if short != text:
            cut.append(text)
        return short

    monkeypatch.setattr(CardCanvas, "fit", look)
    values = [get_provider(name).amount(234_567) for name in provider_names()]
    for value in [*values, "Lv 48 · 234,567 XP"]:
        rows = [PictureRow(n, "N", value, level=level) for n in range(1, 5)]
        assert render_ranking("T", rows, "sky")
    assert cut == []


def test_a_painted_scene_is_copied_not_shared():
    first = open_canvas("sky", 60, 40)
    first.draw.rectangle((0, 0, 60, 40), fill=(255, 0, 0))
    second = open_canvas("sky", 60, 40)
    assert first.to_png() != second.to_png()


def test_every_topic_and_board_names_a_real_scene():
    for topic in topics.TOPICS.values():
        assert topic.scene in SCENES
    assert topics.scene(topics.MIXED) in SCENES
    for name in provider_names():
        assert get_provider(name).scene_of(None) in SCENES
    assert get_provider("quiz").scene_of("norse") == topics.scene("norse")


# ----------------------------------------------------------------- the style


def test_the_style_decides_the_scene():
    assert pictures.scene_for("auto", "sea") == "sea"
    assert pictures.scene_for("forest", "sea") == "forest"
    assert pictures.scene_for("bars", "sea") == "plain"
    assert pictures.scene_for("none", "sea") is None


@pytest.mark.asyncio
async def test_an_unknown_stored_style_is_automatic():
    with patch(
        "services.settings_resolution.resolve_value",
        AsyncMock(return_value="long gone"),
    ):
        assert await pictures.load_style(1) == "auto"


def test_the_setting_accepts_only_known_styles():
    check = LEADERBOARD_SETTINGS[0].validator
    check("aurora")
    with pytest.raises(ValueError, match="choose from"):
        check("glitter")
    assert len(pictures.STYLES) <= 25  # one Discord menu


@pytest.mark.asyncio
async def test_a_slow_or_missing_avatar_does_not_hold_up_a_board():
    async def _slow(_member):
        await asyncio.sleep(5)

    with (
        patch.object(pictures, "fetch_avatar_png", _slow),
        patch.object(pictures, "AVATAR_SECONDS", 0.01),
    ):
        assert await pictures.avatar(_user(77)) is None
    assert await pictures.avatar(None) is None


@pytest.mark.asyncio
async def test_an_avatar_is_fetched_once():
    fetch = AsyncMock(return_value=b"png")
    with patch.object(pictures, "fetch_avatar_png", fetch):
        assert await pictures.avatar(_user(88)) == b"png"
        assert await pictures.avatar(_user(88)) == b"png"
    fetch.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_failed_drawing_is_only_a_missing_picture():
    def _broken():
        raise RuntimeError("no")

    assert await pictures.draw(_broken) is None


# ------------------------------------------------------------- the leaderboard


@pytest.mark.asyncio
@pytest.mark.parametrize(("style", "drawn"), [("auto", "cave"), ("sea", "sea")])
async def test_the_board_shows_the_member_who_opened_it(style, drawn):
    provider = get_provider("mining")
    rows = [Standing(n, 100 - n, "t", f"{100 - n} ore") for n in range(1, 13)]
    guild = MagicMock(spec=discord.Guild)
    guild.id = 1
    ranking = AsyncMock(return_value=b"jpeg")
    with (
        patch.object(provider, "standings", AsyncMock(return_value=rows)),
        patch.object(pictures, "ranking", ranking),
    ):
        embed, card = await leaderboard_cog._build_provider_response(
            provider,
            guild,
            viewer=_user(12),
            style=style,
        )
    shown, scene = ranking.await_args.args[2:]
    assert [row.place for _, row in shown] == [1, 2, 3, 4, 5, 12]
    assert [row.own for _, row in shown] == [False] * 5 + [True]
    assert scene == drawn
    assert card is not None and embed.image.url


@pytest.mark.asyncio
async def test_no_pictures_means_no_pictures():
    provider = get_provider("mining")
    rows = [Standing(1, 5, "5 ore", "5 ore")]
    with patch.object(provider, "standings", AsyncMock(return_value=rows)):
        embed, card = await leaderboard_cog._build_provider_response(
            provider,
            MagicMock(spec=discord.Guild, id=1),
            style="none",
        )
    assert card is None
    assert embed.image.url is None
    assert "5 ore" in embed.description


# -------------------------------------------------------------------- the quiz


def _solo(mode: str = "classic", style: str = "auto") -> solo.SoloQuizView:
    return solo.SoloQuizView(
        _user(),
        guild_id=1,
        topic="norse",
        mode=MODES[mode],
        length=3,
        seconds=20,
        questions=_questions(6),
        style=style,
    )


@pytest.mark.asyncio
async def test_a_question_has_its_picture_and_all_its_text():
    view = _solo()
    embed = view.first_screen()
    fields = edit_fields(embed, view.picture)
    assert fields["embeds"][0].image.url == "attachment://quiz.jpg"
    assert "Q" in fields["embeds"][1].description
    again = edit_fields(embed, view.picture)  # a retry needs a file of its own
    assert again["attachments"][0] is not fields["attachments"][0]
    view._stop_clock()


@pytest.mark.asyncio
@pytest.mark.parametrize(("mode", "style"), [("sprint", "auto"), ("classic", "none")])
async def test_a_sprint_or_a_server_without_pictures_has_none(mode, style):
    view = _solo(mode, style)
    fields = edit_fields(view.first_screen(), view.picture)
    assert fields["attachments"] == []
    assert "embeds" not in fields
    view._stop_clock()


@pytest.mark.asyncio
async def test_the_solo_marks_follow_the_answers():
    view = _solo()
    view.message = MagicMock(edit=AsyncMock())
    view.first_screen()
    def _last_row() -> list[str]:
        last = max(item.row for item in view.children)
        return [item.label for item in view.children if item.row == last]

    assert _last_row() == ["Stop"]
    await view._settle(None)
    # A double click on Next must not land on Stop in the next screen.
    assert _last_row() == ["Stop", "Next"]
    assert view._marks == [False]
    assert view.message.edit.await_args.kwargs["attachments"]


@pytest.mark.asyncio
async def test_the_answer_count_keeps_the_picture_without_sending_it_again():
    guild = MagicMock(id=1)
    quiz = group.GroupQuiz(
        MagicMock(quizzes={}),
        MagicMock(id=5),
        guild,
        _user(),
        topic="norse",
        mode=MODES["classic"],
        length=3,
    )
    quiz.style = "auto"
    quiz.message = MagicMock(edit=AsyncMock())
    match = quiz.match = Match(MODES["classic"], _questions(6), [1, 2], length=3)
    match.open_round()
    await quiz._show(quiz._question_embed(match), MagicMock(), quiz._banner(match))
    assert quiz.message.edit.await_args.kwargs["attachments"]
    with patch.object(group, "_COUNT_DELAY_SECONDS", 0):
        quiz._update_count_soon()
        await asyncio.sleep(0.05)
    count = quiz.message.edit.await_args.kwargs
    assert "attachments" not in count
    assert count["embeds"][0].image.url == "attachment://quiz.jpg"
    # The next screen has no picture: the old one goes away with it.
    await quiz._show(discord.Embed(), MagicMock())
    assert quiz.message.edit.await_args.kwargs["attachments"] == []


# --------------------------------------------------------------- the style page


def _press(*, admin: bool) -> MagicMock:
    interaction = MagicMock(spec=discord.Interaction)
    interaction.user = _user()
    interaction.guild = MagicMock(id=1)
    interaction.message = MagicMock(id=9)
    interaction.response = MagicMock(is_done=lambda: True)
    interaction.followup = MagicMock(send=AsyncMock(), edit_message=AsyncMock())
    interaction.allowed = admin
    return interaction


@pytest.mark.asyncio
@pytest.mark.parametrize("admin", [True, False])
async def test_only_an_admin_gets_the_style_page(admin):
    press = _press(admin=admin)
    decision = SimpleNamespace(allowed=admin)
    with (
        patch.object(score_style, "safe_defer", AsyncMock(return_value=True)),
        patch(
            "governance.capability.actor_holds_capability",
            AsyncMock(return_value=decision),
        ),
        patch.object(pictures, "load_style", AsyncMock(return_value="auto")),
    ):
        await score_style.open_style(press)
    sent = press.followup.send.await_args.kwargs
    assert sent["ephemeral"] is True
    assert ("view" in sent) is admin


@pytest.mark.asyncio
async def test_choosing_shows_an_example_and_only_the_button_saves():
    press = _press(admin=True)
    view = score_style.ScoreStyleView(_user(), "auto", "auto")
    assert view.save.disabled
    write = AsyncMock()
    with (
        patch.object(score_style, "safe_defer", AsyncMock(return_value=True)),
        patch.object(score_style.SettingsMutationPipeline, "set_value", write),
    ):
        await view.show(press, "sea", "auto")
        shown = press.followup.edit_message.await_args.kwargs
        assert shown["attachments"]
        assert "Not saved yet" in shown["embed"].description
        write.assert_not_awaited()
        await shown["view"].save.callback(press)
    assert write.await_args.args[1:4] == ("leaderboard", "picture_style", "sea")
    assert "Not saved" not in press.followup.edit_message.await_args.kwargs["embed"].description


@pytest.mark.parametrize("style", pictures.STYLES)
def test_every_style_has_a_name_and_an_example(style):
    assert score_style.style_label(style)
    assert (score_style._example(style) is None) is (style == "none")
