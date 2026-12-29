"""The quiz with Discord mocked: a solo quiz, a duel, a channel quiz, the
menus and the admin page; and the rows against a real Postgres.
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import replace
from pathlib import Path
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import discord
import pytest
import pytest_asyncio

from cogs.quiz_cog import QuizCog
from services import quiz_plan_service, quiz_service
from services.quiz import config, topics
from services.quiz.levels import EASY, HARD, NORMAL
from services.quiz.match import MODES, Match
from services.quiz.questions import Question, RoundQuestion
from services.quiz_service import QuizError
from views.quiz import admin, group, menu, solo

# ruff: noqa: S101

RIGHT, WRONG = 0, 1


def _questions(count: int) -> list[RoundQuestion]:
    return [
        RoundQuestion(
            Question(
                f"q{n}",
                "general",
                "k",
                1,
                f"Question {n}?",
                "yes",
                ("a", "b", "c"),
                "Because.",
            ),
            ("yes", "a", "b", "c"),
            RIGHT,
        )
        for n in range(count)
    ]


def _norse() -> RoundQuestion:
    asked = Question(
        "n1",
        "norse",
        "k",
        1,
        "Who avenges Óðinn?",
        "Víðarr",
        ("Þórr", "Loki", "Baldr"),
        "He is a son of Óðinn.",
    )
    return RoundQuestion(asked, ("Víðarr", "Þórr", "Loki", "Baldr"), RIGHT)


def _member(uid: int, *, staff: bool = False, bot: bool = False) -> MagicMock:
    member = MagicMock(spec=discord.Member)
    member.id = uid
    member.bot = bot
    member.mention = f"<@{uid}>"
    member.display_name = f"Member {uid}"
    member.guild_permissions = discord.Permissions(manage_channels=staff)
    return member


def _press(user, guild=None, cog=None) -> MagicMock:
    interaction = MagicMock(spec=discord.Interaction)
    interaction.user = user
    interaction.guild = guild
    interaction.guild_id = getattr(guild, "id", None)
    interaction.message = MagicMock(id=900)
    interaction.client = SimpleNamespace(get_cog=lambda _name: cog)
    done = {"value": False}

    async def _respond(*_args, **_kwargs):
        done["value"] = True

    interaction.response = MagicMock()
    interaction.response.is_done = lambda: done["value"]
    for name in ("defer", "send_message", "edit_message", "send_modal"):
        setattr(interaction.response, name, AsyncMock(side_effect=_respond))
    interaction.followup = MagicMock(send=AsyncMock(), edit_message=AsyncMock())
    interaction.edit_original_response = AsyncMock()
    interaction.original_response = AsyncMock()
    return interaction


def _said(interaction) -> str:
    calls = [
        *interaction.response.send_message.await_args_list,
        *interaction.followup.send.await_args_list,
    ]
    return " ".join(str(c.kwargs.get("content") or "") for c in calls)


@pytest.fixture
def stored():
    """The database calls, recorded instead of made."""
    with (
        patch.object(quiz_service, "start_group", AsyncMock(return_value=7)) as start,
        patch.object(quiz_service, "attach_message", AsyncMock()),
        patch.object(quiz_service, "cancel", AsyncMock(return_value=True)) as cancel,
        patch.object(
            quiz_service, "record_group", AsyncMock(return_value=[])
        ) as record,
        patch.object(quiz_service, "record_solo", AsyncMock(return_value=[])) as alone,
        patch.object(
            quiz_service,
            "prepare",
            AsyncMock(
                side_effect=lambda *_a, mode, length, **_k: _questions(
                    config.questions_needed(mode, length),
                )
            ),
        ) as prepare,
    ):
        yield SimpleNamespace(
            start=start, cancel=cancel, record=record, alone=alone, prepare=prepare
        )


@pytest.fixture
def fast():
    with (
        patch.object(group, "REVEAL_SECONDS", 0.01),
        patch.object(group, "_COUNT_DELAY_SECONDS", 0.01),
        patch.object(group, "GRACE_SECONDS", 0),
        patch.object(solo, "GRACE_SECONDS", 0),
    ):
        yield


def _cog(**policy) -> QuizCog:
    cog = QuizCog(MagicMock())
    policy.setdefault("style", "none")  # the pictures have their own tests
    cog.policy = AsyncMock(return_value=config.QuizPolicy(**policy))
    return cog


def _channel(guild=None, channel_id: int = 100) -> MagicMock:
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = channel_id
    channel.name = "games"
    channel.mention = f"<#{channel_id}>"
    channel.permissions_for = lambda _me: discord.Permissions.all()
    message = MagicMock(id=900, jump_url="https://discord.com/x")
    message.edit = AsyncMock()
    channel.send = AsyncMock(return_value=message)
    channel.guild = guild
    return channel


def _guild(guild_id: int = 42) -> SimpleNamespace:
    return SimpleNamespace(
        id=guild_id, me=SimpleNamespace(guild_permissions=discord.Permissions.all()),
        get_member=lambda _uid: None,
    )


# ------------------------------------------------------------------ playing solo


def _solo(mode="classic", length=2, seconds=20, level=NORMAL) -> solo.SoloQuizView:
    rules = MODES[mode]
    view = solo.SoloQuizView(
        _member(1),
        guild_id=42,
        topic="general",
        mode=rules,
        length=length,
        level=level,
        seconds=seconds,
        questions=_questions(config.questions_needed(rules, length)),
    )
    view.message = MagicMock(edit=AsyncMock())
    return view


def _buttons(view) -> dict[str, discord.ui.Button]:
    return {c.label: c for c in view.children if isinstance(c, discord.ui.Button)}


async def _click(view, label, user=None):
    press = _press(user or _member(1))
    await _buttons(view)[label].callback(press)
    return press


@pytest.mark.asyncio
async def test_a_solo_quiz_from_start_to_result(stored):
    view = _solo()
    first = view.first_screen()
    assert "Question 0?" in first.description and first.title.endswith("1 of 2")

    press = await _click(view, "yes")
    shown = press.edit_original_response.await_args.kwargs["embed"].description
    assert "Right!" in shown and "Because." in shown
    assert _buttons(view)["yes"].disabled
    await _click(view, "Next")
    press = await _click(view, "a")
    assert (
        "Not quite"
        in press.edit_original_response.await_args.kwargs["embed"].description
    )
    press = await _click(view, "Next")

    result = press.edit_original_response.await_args.kwargs["embed"]
    assert "1 of 2 right" in result.description
    assert "Question 1?" in result.fields[0].value and "yes" in result.fields[0].value
    assert set(_buttons(view)) == {
        "Play again",
        "Practise my mistakes",
        "↩ Quiz menu",
    }
    stored.alone.assert_awaited_once()


@pytest.mark.asyncio
async def test_solo_shows_the_names_in_english_and_back(stored):
    view = _solo(level=EASY)
    view.match.questions = (_norse(), *view.match.questions[1:])
    embed = view.first_screen()
    assert "Óðinn" in embed.description
    assert "Víðarr" in _buttons(view)

    press = await _click(view, "English names")
    shown = press.edit_original_response.await_args.kwargs["embed"]
    assert "Who avenges Odin" in shown.description
    assert {"Vidar", "Thor", "Original names"} <= set(_buttons(view))
    assert view.match.is_open

    await _click(view, "Original names")
    assert "Víðarr" in _buttons(view)
    await _click(view, "English names")
    press = await _click(view, "Vidar")
    shown = press.edit_original_response.await_args.kwargs["embed"]
    assert "**Right!**" in shown.description
    await _click(view, "Next")
    assert view.language == "en"
    assert "English names" not in _buttons(view)  # nothing to translate here
    view._stop_clock()


@pytest.mark.asyncio
async def test_names_never_paint_over_an_answer(stored):
    view = _solo()
    view.match.questions = (_norse(), *view.match.questions[1:])
    view.first_screen()
    await _click(view, "Víðarr")
    press = _press(_member(1))
    await view.switch_names(press, "en")
    press.edit_original_response.assert_not_awaited()
    assert "Next" in _buttons(view)


def _group_with(level, first=None) -> group.GroupQuiz:
    """A quiz between members 1 and 2 with its first question open."""
    quiz = object.__new__(group.GroupQuiz)
    quiz._copies, quiz._acks = {}, {}
    quiz._round_done = asyncio.Event()
    quiz._update_count_soon = lambda: None
    quiz.match = Match(
        MODES["classic"],
        [first or _norse(), *_questions(4)],
        [1, 2],
        length=5,
        level=level,
    )
    quiz.match.open_round()
    return quiz


async def _ask_help(quiz, what, uid=1):
    press = _press(_member(uid))
    copy = MagicMock(edit=AsyncMock(), delete=AsyncMock())
    press.followup.send = AsyncMock(return_value=copy)
    if what == "remove":
        await quiz.remove_wrong(press)
    else:
        await quiz.show_names(press, "en")
    sent = press.followup.send.await_args.kwargs
    assert sent["ephemeral"] is True
    return copy, sent["content"]


@pytest.mark.asyncio
async def test_on_easy_the_names_are_private_and_follow_the_quiz(stored):
    quiz = _group_with(EASY)
    copy, text = await _ask_help(quiz, "names")
    assert "Who avenges Odin" in text and "Víðarr → **Vidar**" in text
    assert "left" not in text
    fresh, text = await _ask_help(quiz, "remove")
    copy.delete.assert_awaited_once()
    assert "❌ ~~" in text and "Víðarr → **Vidar**" in text  # the names stay

    quiz.match.close_round()
    quiz.match.open_round()
    await quiz._update_copies(quiz.match, 2)
    assert "Question 0?" in fresh.edit.await_args.kwargs["content"]
    assert "~~" not in fresh.edit.await_args.kwargs["content"]

    gone = MagicMock(status=404, reason="gone")
    fresh.edit.side_effect = discord.NotFound(gone, "gone")
    await quiz._update_copies(quiz.match, 2)
    assert quiz._copies == {}


@pytest.mark.asyncio
async def test_on_normal_help_is_counted_per_player_and_per_question(stored):
    quiz = _group_with(NORMAL)
    copy, text = await _ask_help(quiz, "names")
    assert "2 helps left" in text
    _, text = await _ask_help(quiz, "names")
    assert "2 helps left" in text  # the same help again is free
    _, text = await _ask_help(quiz, "remove", uid=2)
    assert "2 helps left" in text and "Vidar" not in text  # their own helps

    quiz.match.close_round()
    quiz.match.open_round()
    copies = [copy.message for copy in quiz._copies.values()]
    await quiz._update_copies(quiz.match, 2)
    for copy in copies:
        copy.delete.assert_awaited_once()  # names do not go on for free
    _, text = await _ask_help(quiz, "remove")
    assert "1 help left" in text
    quiz.match.close_round()
    quiz.match.open_round()
    await _ask_help(quiz, "remove")
    quiz.match.close_round()
    quiz.match.open_round()
    _, text = await _ask_help(quiz, "remove")
    assert "used all your helps" in text


@pytest.mark.asyncio
async def test_a_removed_answer_is_refused_and_costs_nothing(stored):
    quiz = _group_with(EASY)
    await _ask_help(quiz, "remove")
    option = quiz.match.helps.removed(1, 1)
    assert option not in (None, RIGHT)
    press = _press(_member(1))
    await quiz.answer(press, 1, option)
    assert "Pick another" in _said(press)
    assert quiz.match.may_answer(1)
    await quiz.answer(_press(_member(2)), 1, option)  # only their own copy
    assert not quiz.match.may_answer(2)
    _, text = await _ask_help(quiz, "remove", uid=2)
    assert "still have to answer" in text
    _, text = await _ask_help(quiz, "remove", uid=9)
    assert "still have to answer" in text


@pytest.mark.asyncio
async def test_hard_has_no_help_anywhere(stored):
    quiz = _group_with(HARD)
    quiz.host = _member(1)
    assert set(_buttons(group.RoundView(quiz, quiz.match))) == {
        "Víðarr", "Þórr", "Loki", "Baldr", "Leave"
    }
    view = _solo(level=HARD)
    view.match.questions = (_norse(), *view.match.questions[1:])
    view.first_screen()
    assert set(_buttons(view)) == {"Víðarr", "Þórr", "Loki", "Baldr", "Stop"}
    view._stop_clock()


@pytest.mark.asyncio
async def test_solo_help_on_normal_runs_out(stored):
    view = _solo(length=5)
    view.match.questions = (_norse(), _norse(), *view.match.questions[2:])
    first = view.first_screen()
    assert "3 helps left" in first.description
    await _click(view, "Remove a wrong answer")
    off = [b for b in _buttons(view).values() if b.disabled]
    assert len(off) == 2  # the crossed-out answer and the button itself
    press = await _click(view, "English names")
    shown = press.edit_original_response.await_args.kwargs["embed"].description
    assert "1 help left" in shown and "Odin" in shown
    await _click(view, "Vidar")
    await _click(view, "Next")
    assert "Víðarr" in _buttons(view)  # asked for per question
    await _click(view, "Remove a wrong answer")
    assert _buttons(view)["English names"].disabled
    view._stop_clock()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("level", "right", "offered"),
    [(EASY, 4, "Try Normal"), (NORMAL, 5, "Try Hard"), (HARD, 5, None), (EASY, 3, None)],
)
async def test_a_good_score_offers_the_next_level(stored, level, right, offered):
    view = _solo(length=5, level=level)
    view.first_screen()
    for number in range(5):
        await _click(view, "yes" if number < right else "a")
        press = await _click(view, "Next")
    names = set(_buttons(view))
    assert {n for n in names if n.startswith("Try")} == ({offered} if offered else set())
    assert ("Practise my mistakes" in names) is (right < 5)
    result = press.edit_original_response.await_args.kwargs["embed"].description
    points = right * level.points
    assert f"+{points} points for the leaderboard" in result


@pytest.mark.asyncio
async def test_practising_mistakes_then_the_quiz_again(stored):
    view = _solo(length=2)
    view.first_screen()
    await _click(view, "a")
    await _click(view, "Next")
    await _click(view, "yes")
    await _click(view, "Next")
    guild = SimpleNamespace(id=42)
    practice = menu._practice(view)
    assert practice.mode.key == "practice" and practice.length == 1
    text = practice.first_screen().description
    assert "Question 0?" in text and "help on" not in text
    assert "Remove a wrong answer" in _buttons(practice)
    await _click(practice, "yes")
    await _click(practice, "Next")
    assert "Practise my mistakes" not in _buttons(practice)
    press = _press(_member(1), guild, _cog())
    press.channel = None
    with patch.object(menu, "_show_solo", AsyncMock()) as shown:
        await _buttons(practice)["Play again"].callback(press)
    again = shown.await_args.args[1]
    assert (again.mode.key, again.length, again.level) == ("classic", 2, NORMAL)


def _slow_press() -> MagicMock:
    """A press during whose answer to Discord another press can come in."""
    press = _press(_member(1), _guild(), _cog())
    answer = press.response.defer.side_effect

    async def _defer(*args, **kwargs):
        await asyncio.sleep(0)
        await answer(*args, **kwargs)

    press.response.defer.side_effect = _defer
    return press


@pytest.mark.asyncio
async def test_two_presses_at_once_start_one_quiz(stored):
    # Two quizzes on one message: the clock of the lost one paints over the other.
    home = menu.QuizHomeView(_member(1), 42, _cog(), config.QuizPolicy())
    presses = [_slow_press(), _slow_press()]
    await asyncio.gather(*(home.quick.callback(p) for p in presses))
    drawn = [p for p in presses if p.followup.edit_message.await_count]
    assert len(drawn) == 1
    view = drawn[0].followup.edit_message.await_args.kwargs["view"]
    view._stop_clock()

    later = _slow_press()  # the next quiz on the same message is fine
    await home.quick.callback(later)
    later.followup.edit_message.await_args.kwargs["view"]._stop_clock()


@pytest.mark.asyncio
async def test_play_again_still_works_after_a_refusal(stored):
    view = _solo(length=1)
    view.first_screen()
    await _click(view, "yes")
    await _click(view, "Next")
    stored.prepare.side_effect = QuizError("That topic is turned off.")
    refused = _slow_press()
    await _buttons(view)["Play again"].callback(refused)
    assert "turned off" in str(refused.followup.send.await_args)
    assert not view.is_finished()


@pytest.mark.asyncio
async def test_the_level_is_remembered_and_sets_the_time(stored):
    saved = AsyncMock(return_value=EASY)
    save = AsyncMock()
    ask = dict(topic="general", mode="classic", length=5)
    with (
        patch.object(quiz_service, "saved_level", saved),
        patch.object(quiz_service, "save_level", save),
    ):
        quick = await menu.build_solo(_cog(), _member(1), 42, **ask)
        save.assert_not_awaited()
        chosen = await menu.build_solo(_cog(), _member(1), 42, **ask, level=HARD)
    assert (quick.level, quick.seconds) == (EASY, 30)
    assert (chosen.level, chosen.seconds) == (HARD, 12)
    save.assert_awaited_once_with(42, 1, HARD)
    assert stored.prepare.await_args.kwargs["level"] is HARD


@pytest.mark.asyncio
async def test_an_endless_run_shows_lives_and_the_record(stored):
    for best, said in ((0, "New record on Normal!**"), (9, "record on Normal: 9")):
        view = _solo(mode="survival")
        view.first_screen()
        with patch.object(quiz_service, "best_runs", AsyncMock(return_value={2: best})):
            press = await _click(view, "yes")
            text = press.edit_original_response.await_args.kwargs["embed"].description
            assert "❤️❤️" in text
            await _click(view, "Next")
            await _click(view, "a")
            await _click(view, "Next")
            press = await _click(view, "a")
            text = press.edit_original_response.await_args.kwargs["embed"].description
            assert "last life" in text and "🖤🖤" in text
            assert "Stop" not in [c.label for c in view.children]
            press = await _click(view, "See the result")
        text = press.edit_original_response.await_args.kwargs["embed"].description
        assert "1 of 3 right" in text and said in text


@pytest.mark.asyncio
async def test_hard_goes_on_by_itself(stored, fast):
    view = _solo(length=3, level=replace(HARD, pause=0.05))
    view.first_screen()
    press = await _click(view, "yes")
    text = press.edit_original_response.await_args.kwargs["embed"].description
    assert "⏳ Next question" in text
    await _until(lambda: view.match.asked == 2 and view.match.is_open)
    await _click(view, "yes")
    await _click(view, "Next")  # sooner by hand, and only once
    assert view.match.asked == 3
    await asyncio.sleep(0.1)
    assert view.match.asked == 3 and view.match.is_open
    await _click(view, "yes")
    await _until(lambda: view.finished)
    stored.alone.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("level", [EASY, NORMAL, HARD], ids=lambda x: x.label)
async def test_only_stop_is_in_the_last_row_under_a_question(stored, level):
    # Next is in the last row too: a double click on it must not cost a help.
    view = _solo(level=level)
    view.first_screen()
    last = max(c.row for c in view.children)
    assert [c.label for c in view.children if c.row == last] == ["Stop"]


@pytest.mark.asyncio
async def test_easy_and_practice_wait_for_next(stored, fast):
    for view in (_solo(level=EASY), _solo(mode="practice", level=HARD)):
        view.first_screen()
        press = await _click(view, "yes")
        text = press.edit_original_response.await_args.kwargs["embed"].description
        assert "⏳" not in text and view._clock is None


@pytest.mark.asyncio
async def test_the_invitation_says_what_you_get_into(stored):
    quiz = await _open(_cog(), level=EASY)
    text = quiz.lobby_embed().description
    assert "🟢 **Easy** · 30 seconds · help on every question · 1 point" in text
    quiz.call_off("x")
    await _until(lambda: not quiz.cog.quizzes)


@pytest.mark.asyncio
async def test_solo_time_runs_out(stored, fast):
    view = _solo(seconds=0.02)
    view.first_screen()
    await asyncio.sleep(0.1)
    shown = view.message.edit.await_args.kwargs["embed"].description
    assert "Too late" in shown
    assert not view.match.is_open


@pytest.mark.asyncio
async def test_a_double_press_counts_once(stored):
    view = _solo()
    view.first_screen()
    button = _buttons(view)["yes"]
    await asyncio.gather(
        button.callback(_press(_member(1))), button.callback(_press(_member(1)))
    )
    assert view.match.players[1].asked == 1
    following = _buttons(view)["Next"]
    await asyncio.gather(
        following.callback(_press(_member(1))), following.callback(_press(_member(1)))
    )
    assert view.match.asked == 2 and view.match.is_open


@pytest.mark.asyncio
async def test_a_sprint_goes_on_by_itself_and_ends_on_the_clock(stored, fast):
    with patch.dict(
        MODES,
        {
            "sprint": solo.Mode(
                "sprint",
                "Sprint",
                "⏱️",
                "",
                group=False,
                timed=False,
                uses_length=False,
                max_questions=60,
                total_seconds=1,
            )
        },
    ):
        view = _solo("sprint")
        view.first_screen()
        for _ in range(3):
            press = await _click(view, "yes")
        assert "Next" not in _buttons(view)
        assert (
            "Question 3?"
            in press.edit_original_response.await_args.kwargs["embed"].description
        )
        await asyncio.sleep(1.1)
    assert view.finished
    result = press.edit_original_response.await_args.kwargs["embed"].description
    assert "Time is up" in result and "3 of 3 right" in result


@pytest.mark.asyncio
async def test_stopping_before_the_first_answer_stores_nothing(stored):
    view = _solo()
    view.first_screen()
    await _click(view, "Stop")
    assert view.finished
    stored.alone.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_result_that_cannot_be_stored_is_still_shown(stored):
    stored.alone.side_effect = OSError("no database")
    view = _solo(length=1)
    view.first_screen()
    await _click(view, "yes")
    press = await _click(view, "Next")
    shown = press.edit_original_response.await_args.kwargs["embed"].description
    assert "1 of 1 right" in shown and "could not be saved" in shown


@pytest.mark.asyncio
async def test_walking_away_ends_the_quiz(stored):
    view = _solo()
    view.first_screen()
    await _click(view, "yes")
    await view.on_timeout()
    assert view.finished and all(c.disabled for c in view.children)
    stored.alone.assert_awaited_once()


# --------------------------------------------------------------- playing together


async def _open(
    cog, *, opponent=None, mode="classic", length=2, wait=60, guild=None, level=NORMAL
):
    guild = guild or _guild()
    channel = _channel(guild)
    quiz = group.GroupQuiz(
        cog,
        channel,
        guild,
        _member(1),
        topic="general",
        mode=MODES[mode],
        length=length,
        level=level,
        opponent=opponent,
        wait_seconds=wait,
    )
    await quiz.open()
    return quiz


async def _until(check, seconds: float = 2.0):
    for _ in range(int(seconds / 0.005)):
        if check():
            return
        await asyncio.sleep(0.005)
    raise AssertionError("it never happened")


def _asking(quiz, number):
    return lambda: (
        quiz.match is not None
        and quiz.match.is_open
        and quiz.match.asked == number
        and isinstance(quiz._view, group.RoundView)
    )


def _shown(quiz) -> discord.Embed:
    return quiz.message.edit.await_args.kwargs["embed"]


@pytest.mark.asyncio
async def test_a_duel_from_challenge_to_winner(stored, fast):
    cog, other = _cog(), _member(2)
    quiz = await _open(cog, opponent=other)
    sent = quiz.channel.send.await_args.kwargs
    assert sent["content"] == "<@2>"
    assert sent["allowed_mentions"].users == [other]
    assert cog.quizzes == {100: quiz}

    stranger = _press(_member(3))
    assert await quiz._view.interaction_check(stranger) is False
    host = _press(_member(1))
    await quiz._view.accept.callback(host)
    assert "Waiting for" in _said(host)
    await quiz._view.accept.callback(_press(other))

    await _until(_asking(quiz, 1))
    first = _press(_member(1))
    await quiz.answer(first, 1, RIGHT)
    assert "you picked **yes**" in _said(first)
    await quiz.answer(_press(other), 1, WRONG)
    await _until(_asking(quiz, 2))
    await quiz.answer(_press(_member(1)), 2, RIGHT)
    await quiz.answer(_press(other), 2, RIGHT)
    await _until(lambda: not cog.quizzes)
    await asyncio.sleep(0.02)

    assert "<@1> wins" in _shown(quiz).description
    stored.record.assert_awaited_once()
    stored.cancel.assert_not_awaited()


@pytest.mark.asyncio
async def test_nobody_sees_who_picked_what_before_the_end(stored, fast):
    quiz = await _open(_cog(), opponent=_member(2))
    await quiz._view.accept.callback(_press(_member(2)))
    await _until(_asking(quiz, 1))
    await quiz.answer(_press(_member(1)), 1, RIGHT)
    await asyncio.sleep(0.05)
    text = _shown(quiz).description
    assert "1 of 2 answered" in text
    assert "yes" not in text and "<@1>" not in text
    quiz.call_off("stop")
    await _until(lambda: not quiz.cog.quizzes)


@pytest.mark.asyncio
async def test_the_private_line_is_reused(stored, fast):
    quiz = await _open(_cog(), opponent=_member(2))
    await quiz._view.accept.callback(_press(_member(2)))
    await _until(_asking(quiz, 1))
    first, second = _press(_member(1)), _press(_member(1))
    await quiz.answer(first, 1, RIGHT)
    await quiz.answer(second, 1, WRONG)
    assert (
        "already answered" in first.edit_original_response.await_args.kwargs["content"]
    )
    assert _said(second) == ""

    # After 15 minutes that line can't be edited any more: a new one appears.
    first.edit_original_response.side_effect = discord.HTTPException(
        MagicMock(status=401, reason="x"), "expired"
    )
    third = _press(_member(1))
    await quiz.answer(third, 1, WRONG)
    assert "already answered" in _said(third)
    third.edit_original_response.assert_not_awaited()  # that is the public message
    quiz.call_off("stop")
    await _until(lambda: not quiz.cog.quizzes)


@pytest.mark.asyncio
async def test_a_declined_challenge(stored, fast):
    quiz = await _open(_cog(), opponent=_member(2))
    await quiz._view.decline.callback(_press(_member(2)))
    await _until(lambda: not quiz.cog.quizzes)
    assert "said no" in _shown(quiz).description
    stored.cancel.assert_awaited_once_with(7)
    stored.record.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_channel_quiz_joins_leaves_and_starts(stored, fast):
    cog = _cog()
    quiz = await _open(cog)
    lobby = quiz._view
    assert quiz.channel.send.await_args.kwargs["content"] is None
    alone = _press(_member(1))
    await lobby.start.callback(alone)
    assert "one more player" in _said(alone)
    for uid in (2, 3, 4):
        await lobby.join.callback(_press(_member(uid)))
    again = _press(_member(2))
    await lobby.join.callback(again)
    assert "already in" in _said(again)
    await lobby.leave.callback(_press(_member(4)))
    guest = _press(_member(2))
    await lobby.start.callback(guest)
    assert "can start it early" in _said(guest)
    await lobby.start.callback(_press(_member(1)))
    await _until(_asking(quiz, 1))
    assert set(quiz.match.players) == {1, 2, 3}
    late = _press(_member(5))
    await lobby.join.callback(late)
    assert "already started" in _said(late)
    outsider = _press(_member(5))
    await quiz.answer(outsider, 1, RIGHT)
    assert "not in this quiz" in _said(outsider)
    quiz.call_off("stop")
    await _until(lambda: not cog.quizzes)


@pytest.mark.asyncio
async def test_a_lobby_nobody_joins_ends_politely(stored, fast):
    quiz = await _open(_cog(), wait=0.02)
    await _until(lambda: not quiz.cog.quizzes)
    assert "Nobody else joined" in _shown(quiz).description
    stored.record.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_quiz_nobody_answers_stops_after_three_questions(stored, fast):
    cog = _cog(question_seconds=0)
    with patch.object(group, "max", lambda _a, _b: 0.02, create=True):
        quiz = await _open(cog, length=10)
        quiz.join(2)
        quiz.begin()
        await _until(lambda: not cog.quizzes)
        await asyncio.sleep(0.02)
    assert quiz.match.asked == 3
    assert "Nobody was answering" in _shown(quiz).description


@pytest.mark.asyncio
async def test_stopping_between_two_questions_asks_no_other(stored, fast):
    quiz = await _open(_cog(), opponent=_member(2), length=5)
    await quiz._view.accept.callback(_press(_member(2)))
    await _until(_asking(quiz, 1))
    with patch.object(group, "REVEAL_SECONDS", 30):
        for uid in (1, 2):
            await quiz.answer(_press(_member(uid)), 1, RIGHT if uid == 1 else WRONG)
        await _until(lambda: not quiz.match.is_open)
        await asyncio.sleep(0.02)
        quiz.call_off("<@1> stopped the quiz.")
        await _until(lambda: not quiz.cog.quizzes)
        await asyncio.sleep(0.02)
    assert quiz.match.asked == 1
    assert "stopped the quiz" in _shown(quiz).description
    stored.record.assert_awaited_once()


@pytest.mark.asyncio
async def test_stopping_while_the_questions_are_drawn_asks_nothing(stored, fast):
    quiz = await _open(_cog(), opponent=_member(2))
    drawn = stored.prepare.side_effect

    def _stopped_meanwhile(*args, **kwargs):
        quiz.call_off("<@9> stopped the quiz.")
        return drawn(*args, **kwargs)

    stored.prepare.side_effect = _stopped_meanwhile
    await quiz._view.accept.callback(_press(_member(2)))
    await _until(lambda: not quiz.cog.quizzes)
    await asyncio.sleep(0.02)
    assert quiz.match.asked == 0
    assert "<@9> stopped the quiz." in _shown(quiz).description
    stored.record.assert_not_awaited()
    stored.cancel.assert_awaited_with(7)


@pytest.mark.asyncio
async def test_hard_also_has_its_own_pause_in_a_group(stored):
    with patch.object(group, "REVEAL_SECONDS", 30):
        quiz = _group_with(replace(HARD, pause=0.01))
        quiz.level, quiz._called_off = quiz.match.level, asyncio.Event()
        called_off = await asyncio.wait_for(quiz._reveal_pause(), timeout=5)
    assert called_off is False


@pytest.mark.asyncio
async def test_leaving_a_duel_ends_it(stored, fast):
    quiz = await _open(_cog(), opponent=_member(2), length=5)
    await quiz._view.accept.callback(_press(_member(2)))
    await _until(_asking(quiz, 1))
    await quiz.answer(_press(_member(1)), 1, RIGHT)
    asked = _press(_member(2))
    await quiz._view.leave.callback(asked)
    sure = asked.response.send_message.await_args.kwargs["view"]
    assert set(_buttons(sure)) == {"Leave the quiz"}
    await sure.leave.callback(_press(_member(2)))
    await _until(lambda: not quiz.cog.quizzes)
    await asyncio.sleep(0.02)
    assert "<@1> wins" in _shown(quiz).description


@pytest.mark.asyncio
async def test_a_deleted_message_cancels_the_quiz(stored, fast):
    quiz = await _open(_cog(), opponent=_member(2))
    quiz.message.edit.side_effect = discord.NotFound(
        MagicMock(status=404, reason="x"), "gone"
    )
    await quiz._view.accept.callback(_press(_member(2)))
    await _until(lambda: not quiz.cog.quizzes)
    stored.cancel.assert_awaited_with(7)


@pytest.mark.asyncio
async def test_a_crash_frees_the_channel_and_says_so(stored, fast):
    stored.prepare.side_effect = RuntimeError("boom")
    quiz = await _open(_cog(), opponent=_member(2))
    await quiz._view.accept.callback(_press(_member(2)))
    await _until(lambda: not quiz.cog.quizzes)
    assert "Something went wrong" in _shown(quiz).description


def test_the_result_of_the_biggest_quiz_fits_in_discord():
    ids = [10**18 + n for n in range(config.MAX_PLAYERS)]
    match = Match(MODES["survival"], _questions(1), ids, length=1, level=EASY)
    match.open_round()
    for uid in ids:
        match.submit(uid, 1, RIGHT)
    match.close_round()
    embed = group.group_result_embed(
        match,
        "general",
        note="Nobody was answering any more, so the quiz stopped.",
        xp_lines=[
            f"<@{uid}> 🎉 Game level up — you reached **Level 12**!" for uid in ids
        ],
    )
    assert len(embed.description) <= 4096
    assert "wins" in embed.description or "A tie" in embed.description
    assert f"<@{ids[0]}> 🎉" in embed.description


@pytest.mark.asyncio
async def test_a_stored_result_that_cannot_be_shown_is_not_called_lost(stored, fast):
    quiz = await _open(_cog(), opponent=_member(2), length=1)
    await quiz._view.accept.callback(_press(_member(2)))
    await _until(_asking(quiz, 1))
    refused = discord.HTTPException(MagicMock(status=400, reason="x"), "too long")
    real = quiz.message.edit

    async def _edit(**kwargs):
        if "wins" in str(getattr(kwargs.get("embed"), "description", "")):
            raise refused
        return await real(**kwargs)

    quiz.message.edit = AsyncMock(side_effect=_edit)
    await quiz.answer(_press(_member(1)), 1, RIGHT)
    await quiz.answer(_press(_member(2)), 1, WRONG)
    await _until(
        lambda: quiz.message.edit.await_args is not None
        and "went wrong" in _shown(quiz).description
    )
    stored.record.assert_awaited_once()
    assert "Nothing was counted" not in _shown(quiz).description


@pytest.mark.asyncio
async def test_one_quiz_per_channel_and_a_limit_per_server(stored):
    cog, guild = _cog(), _guild()
    first = await _open(cog, guild=guild)
    with pytest.raises(QuizError, match="already a quiz"):
        await _open(cog, guild=guild)
    for channel_id in (101, 102):
        cog.quizzes[channel_id] = SimpleNamespace(guild=guild)
    del cog.quizzes[100]
    cog.quizzes[103] = SimpleNamespace(guild=guild)
    with pytest.raises(QuizError, match="running in this server"):
        await _open(cog, guild=guild)
    first.call_off("x")
    await asyncio.sleep(0.02)


@pytest.mark.asyncio
async def test_a_failed_send_leaves_nothing_behind(stored):
    cog, guild = _cog(), _guild()
    channel = _channel(guild)
    channel.send.side_effect = discord.HTTPException(
        MagicMock(status=500, reason="x"), "no"
    )
    quiz = group.GroupQuiz(
        cog,
        channel,
        guild,
        _member(1),
        topic="general",
        mode=MODES["classic"],
        length=5,
    )
    with pytest.raises(QuizError):
        await quiz.open()
    assert cog.quizzes == {}
    stored.cancel.assert_awaited_once_with(7)


@pytest.mark.asyncio
async def test_play_again_after_a_duel_turns_the_challenge_around(stored, fast):
    cog, other = _cog(), _member(2)
    quiz = await _open(cog, opponent=other)
    await quiz._view.decline.callback(_press(other))
    await _until(lambda: not cog.quizzes)
    again = quiz._view
    stranger = _press(_member(9))
    await again.again.callback(stranger)
    assert "between two others" in _said(stranger)
    await again.again.callback(_press(other))
    rematch = cog.quizzes[100]
    assert (rematch.host.id, rematch.opponent.id) == (2, 1)
    rematch.call_off("x")
    await _until(lambda: not cog.quizzes)


# --------------------------------------------------------------- menus and rights


@pytest.mark.asyncio
async def test_start_group_refuses_what_makes_no_sense(stored):
    cog, guild = _cog(members_can_host=False, topics=("general",)), _guild()
    channel, me = _channel(guild), _member(1)
    ask = dict(topic="general", mode="classic", length=5)
    for opponent, text in ((me, "yourself"), (_member(2, bot=True), "Bots")):
        with pytest.raises(QuizError, match=text):
            await menu.start_group(cog, guild, channel, me, opponent=opponent, **ask)
    with pytest.raises(QuizError, match="only staff"):
        await menu.start_group(cog, guild, channel, me, **ask)
    with pytest.raises(QuizError, match="turned off"):
        await menu.start_group(
            cog,
            guild,
            channel,
            _member(1, staff=True),
            topic="btd6",
            mode="classic",
            length=5,
        )
    # A duel is always allowed.
    await menu.start_group(cog, guild, channel, me, opponent=_member(2), **ask)
    cog.quizzes[100].call_off("x")
    await asyncio.sleep(0.02)


@pytest.mark.asyncio
@pytest.mark.parametrize("purpose", [menu.SOLO, menu.DUEL, menu.GROUP, menu.PLAN])
async def test_the_setup_page_fits_discord_for_every_choice(purpose):
    view = menu.QuizSetupView(
        _member(1), 42, _cog(), config.QuizPolicy(), purpose=purpose
    )
    for mode in MODES.values():
        view.mode = mode
        view._lay_out()
        view.build_embed()
        rows = [c.row for c in view.children]
        assert max(rows) <= 4
        view.to_components()
    offered = {
        o.value
        for c in view.children
        if isinstance(c, menu._ModeSelect)
        for o in c.options
    }
    assert offered == {
        m.key for m in MODES.values() if (m.solo if purpose == menu.SOLO else m.group)
    }


@pytest.mark.asyncio
async def test_the_home_page_and_the_boards(stored):
    policy = config.QuizPolicy(topics=("general", "norse"))
    text = menu.home_embed(policy).description
    assert "Norse mythology" in text and "Bloons" not in text
    menu.QuizHomeView(_member(1), 42, _cog(), policy).to_components()
    menu.LeaderboardView(_member(1), 42, _cog(), policy).to_components()
    empty = menu.profile_embed(_member(1), quiz_service.Profile(0, 0, 0, 0, 0, {}, ()))
    assert "not finished" in empty.description
    full = menu.profile_embed(
        _member(1),
        quiz_service.Profile(4, 2, 1, 6, 50, {1: 12, 3: 7}, (("btd6", 30, 20), ("general", 10, 5))),
    )
    assert "**25** right answers (62%)" in full.description
    assert "Won 1 of 2" in full.description
    assert "50 points" in full.description
    assert "Best endless run: 🟢 12 · 🔴 7" in full.description
    text = menu.home_embed(policy, HARD).description
    assert "🔴 **Hard** · 12 seconds · no help · 5 seconds between" in text


@pytest.mark.asyncio
async def test_the_admin_page(stored):
    cog = _cog(topics=("general",))
    quiz = await _open(cog)
    plans = [_plan(id=n, every_seconds=86400, problem="x" * 300) for n in range(10)]
    with patch.object(quiz_plan_service, "for_guild", AsyncMock(return_value=plans)):
        embed, view = await admin.open_admin(_member(1, staff=True), 42, cog)
    assert "every 1d" in embed.fields[1].value and "more" in embed.fields[1].value
    assert all(len(field.value) <= 1024 for field in embed.fields)
    assert "<#100>" in embed.fields[0].value
    assert "⬜ 🎈 Bloons" in embed.fields[2].value
    view.to_components()
    member = _press(_member(1))
    assert await view.interaction_check(member) is False
    assert "Manage Channels" in _said(member)
    stop = next(c for c in view.children if isinstance(c, admin._StopSelect))
    with patch.object(admin._StopSelect, "values", ["100"]):
        await stop.callback(_press(_member(1, staff=True)))
    await _until(lambda: not cog.quizzes)
    assert "stopped the quiz" in quiz.stopped_by


@pytest.mark.asyncio
async def test_choosing_topics_stores_the_ones_that_are_off():
    page = admin.QuizAdminView(
        _member(1, staff=True), 42, _cog(), config.QuizPolicy(), [], []
    )
    page.save = AsyncMock()
    select = next(c for c in page.children if isinstance(c, admin._TopicsSelect))
    with patch.object(admin._TopicsSelect, "values", ["general", "norse"]):
        await select.callback(_press(_member(1)))
    assert page.save.await_args.args[1:] == ("topics_off", "btd6,limbus")


@pytest.mark.parametrize("raw", ["btd6, limbus", "", "general"])
def test_topics_off_accepts(raw):
    config.check_topics_off(raw)


@pytest.mark.parametrize("raw", ["cooking", ",".join(topics.TOPICS), 3])
def test_topics_off_refuses(raw):
    with pytest.raises(ValueError):
        config.check_topics_off(raw)


@pytest.mark.asyncio
async def test_a_restart_is_told_on_the_message():
    channel = _channel()
    partial = MagicMock(edit=AsyncMock())
    channel.get_partial_message.return_value = partial
    bot = MagicMock()
    bot.get_guild.return_value.get_channel_or_thread.return_value = channel
    cog = QuizCog(bot)
    rows = [{"id": 1, "guild_id": 42, "channel_id": 100, "message_id": 900}]
    with patch.object(
        quiz_service, "cancel_cut_off", AsyncMock(return_value=rows)
    ) as cancel:
        await cog.on_ready()
        await cog.on_ready()  # a reconnect must not cancel running quizzes
    cancel.assert_awaited_once()
    assert "restarted" in partial.edit.await_args.kwargs["embed"].description


# --------------------------------------------------------------- planned quizzes


def _plan(**changes) -> quiz_plan_service.Plan:
    values = dict(
        id=5,
        guild_id=42,
        channel_id=100,
        created_by=1,
        topic="general",
        mode="classic",
        length=5,
        difficulty=None,
        join_seconds=60,
        every_seconds=None,
        next_at=datetime.now(tz=timezone.utc) - timedelta(seconds=5),
    )
    return quiz_plan_service.Plan(**{**values, **changes})


def _clock(cog, *plans, claimed=True):
    """The plan service with these plans due; and a server with one channel."""
    guild = _guild()
    channel = _channel(guild)
    guild.get_channel_or_thread = lambda uid: channel if uid == 100 else None
    guild.me = _member(999, bot=True)
    cog.bot.get_guild = lambda uid: guild if uid == 42 else None
    return channel, patch.multiple(
        quiz_plan_service,
        due=AsyncMock(return_value=list(plans)),
        claim=AsyncMock(return_value=claimed),
        note_problem=AsyncMock(),
    )


@pytest.mark.asyncio
async def test_a_planned_quiz_posts_an_open_invitation(stored, fast):
    cog = _cog(members_can_host=False)  # the plan was made by staff: no second check
    channel, service = _clock(cog, _plan())
    with service:
        await cog.start_due()
        quiz_plan_service.note_problem.assert_awaited_once_with(_plan_like(5), "")
    quiz = cog.quizzes[100]
    assert quiz.player_ids == [] and quiz.wait_seconds == 60
    assert "quiz time" in channel.send.await_args.kwargs["embed"].description
    quiz.message.delete = AsyncMock()
    quiz.begin()  # the time to join is over and nobody came
    await _until(lambda: not cog.quizzes)
    quiz.message.delete.assert_awaited_once()


def _plan_like(plan_id):
    class _Same:
        def __eq__(self, other):
            return other.id == plan_id

    return _Same()


@pytest.mark.asyncio
async def test_a_planned_quiz_waits_for_a_busy_channel_and_for_discord(stored, fast):
    cog = _cog()
    channel, service = _clock(cog, _plan(), _plan(id=6, guild_id=77))
    cog.quizzes[100] = SimpleNamespace(guild=SimpleNamespace(id=42))
    with service:
        await cog.start_due()
        quiz_plan_service.claim.assert_not_awaited()
    channel.send.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"next_at": datetime(2026, 1, 1, tzinfo=timezone.utc)}, "away"),
        ({"channel_id": 404}, "channel is gone"),
    ],
)
async def test_a_planned_quiz_that_cannot_start_says_why(stored, changes, problem):
    cog = _cog()
    channel, service = _clock(cog, _plan(**changes))
    with service:
        await cog.start_due()
        assert problem in quiz_plan_service.note_problem.await_args.args[1]
    channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_moment_that_is_taken_starts_nothing(stored):
    cog = _cog()
    channel, service = _clock(cog, _plan(), claimed=False)
    with service:
        await cog.start_due()
    channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_form_plans_a_quiz_and_refuses_members(stored):
    cog = _cog()
    setup = menu.QuizSetupView(
        _member(1, staff=True), 42, cog, config.QuizPolicy(), purpose=menu.PLAN
    )
    opened = _press(_member(1, staff=True))
    await setup.begin(opened)
    form = opened.response.send_modal.await_args.args[0]
    form.delay._value, form.every._value, form.join._value = "2h", "1d", ""
    with (
        patch.object(quiz_plan_service, "add", AsyncMock()) as add,
        patch.object(quiz_plan_service, "for_guild", AsyncMock(return_value=[])),
    ):
        member = _press(_member(2))
        member.channel_id = 100
        await form.on_submit(member)
        add.assert_not_awaited()
        assert "Only staff" in _said(member)
        staff = _press(_member(1, staff=True))
        staff.channel_id = 100
        await form.on_submit(staff)
    assert add.await_args.kwargs["when"] == quiz_plan_service.When(7200, 86400, 120)
    staff.edit_original_response.assert_awaited_once()


@pytest.mark.parametrize(
    ("times", "why"),
    [
        (("soon", "", ""), "can't read"),
        (("30s", "", ""), "one minute"),
        (("1h", "5m", ""), "30 minutes"),
        (("1h", "", "2h"), "Time to join"),
        (("1h", "30m", "30m"), "shorter"),
    ],
)
def test_times_that_make_no_sense_are_refused(times, why):
    with pytest.raises(QuizError, match=why):
        quiz_plan_service.read_when(*times)


def test_a_repeating_plan_keeps_its_rhythm_and_skips_what_it_missed():
    noon = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)
    day = 86400
    at = quiz_plan_service.following
    assert at(noon, None, noon) is None
    assert at(noon, day, noon + timedelta(seconds=9)) == noon + timedelta(days=1)
    assert at(noon, day, noon + timedelta(days=3, hours=1)) == noon + timedelta(days=4)


# ----------------------------------------------------------------- real Postgres

_GUILD = 9_215_000_000_000_000_114


@pytest_asyncio.fixture
async def quiz_db():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres integration test skipped (CI)")
    from utils.db import pool
    from utils.db import quiz as db

    try:
        await pool.init()
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"Postgres unreachable ({type(exc).__name__}) — skipped")

    async def _clean() -> None:
        await db.delete_for_guild(_GUILD)
        await pool.execute("DELETE FROM game_xp WHERE guild_id=$1", (_GUILD,))

    await _clean()
    try:
        yield
    finally:
        await _clean()
        await pool.close()


def _played(right: dict[int, int], rounds: int = 4, level=NORMAL) -> Match:
    """A finished classic match in which each player had so many right."""
    match = Match(
        MODES["classic"], _questions(rounds), right, length=rounds, level=level
    )
    for number in range(rounds):
        match.open_round()
        for uid, count in right.items():
            match.submit(uid, number + 1, RIGHT if number < count else WRONG)
        match.close_round()
    return match


@pytest.mark.asyncio
async def test_a_group_result_is_stored_exactly_once(quiz_db):
    match_id = await quiz_service.start_group(
        guild_id=_GUILD,
        channel_id=1,
        host_id=10,
        mode=MODES["classic"],
        topic="general",
    )
    match = _played({10: 4, 11: 1})
    awards = await quiz_service.record_group(match_id, _GUILD, match)
    assert [(a.user_id, a.amount) for a in awards] == [(10, 5)]  # 1 + 4 right
    assert await quiz_service.record_group(match_id, _GUILD, match) == []
    assert await quiz_service.cancel(match_id) is False

    ranks = await quiz_service.leaderboard(_GUILD)
    assert [(r.user_id, r.correct, r.asked) for r in ranks] == [(10, 4, 4), (11, 1, 4)]
    assert await quiz_service.leaderboard(_GUILD, "norse") == []
    winner = await quiz_service.profile(_GUILD, 10)
    assert (winner.quizzes, winner.group_quizzes, winner.wins) == (1, 1, 1)
    assert winner.best_streak == 4 and winner.topics == (("general", 4, 4),)
    assert (await quiz_service.profile(_GUILD, 11)).wins == 0


@pytest.mark.asyncio
async def test_solo_results_add_up_and_their_questions_are_remembered(quiz_db):
    from utils.db import quiz as db

    for right, level in ((2, EASY), (3, HARD)):
        played = _played({10: right}, level=level)
        await quiz_service.record_solo(_GUILD, "general", played)
    profile = await quiz_service.profile(_GUILD, 10)
    assert profile.points == 2 * 1 + 3 * 3
    ranks = await quiz_service.leaderboard(_GUILD)
    assert [(r.points, r.correct) for r in ranks] == [(11, 5)]
    assert (profile.quizzes, profile.wins, profile.topics) == (
        2,
        0,
        (("general", 8, 5),),
    )
    recent = await db.recent_question_ids(_GUILD, [10], 8)
    assert sorted(recent) == ["q0", "q1", "q2", "q3"]
    assert await db.recent_question_ids(_GUILD, [99], 8) == []


@pytest.mark.asyncio
async def test_a_level_is_kept_per_member(quiz_db):
    assert await quiz_service.saved_level(_GUILD, 10) is NORMAL
    await quiz_service.save_level(_GUILD, 10, EASY)
    await quiz_service.save_level(_GUILD, 10, HARD)
    assert await quiz_service.saved_level(_GUILD, 10) is HARD
    assert await quiz_service.saved_level(_GUILD, 11) is NORMAL


@pytest.mark.asyncio
async def test_records_are_kept_per_level(quiz_db):
    from services.rank_providers import get_provider

    async def _run(user, right, level):
        match = Match(
            MODES["survival"], _questions(20), [user], length=1, level=level
        )
        while match.open_round() is not None:
            option = RIGHT if match.asked <= right else WRONG
            match.submit(user, match.asked, option)
            match.close_round()
        await quiz_service.record_solo(_GUILD, "general", match)

    for user, right, level in (
        (10, 4, EASY), (10, 7, EASY), (10, 2, HARD), (11, 5, HARD), (12, 0, HARD)
    ):
        await _run(user, right, level)
    await quiz_service.record_solo(_GUILD, "general", _played({12: 4}))  # classic
    assert await quiz_service.best_runs(_GUILD, 10) == {1: 7, 3: 2}
    assert await quiz_service.best_runs(_GUILD, 12) == {}

    board = get_provider("runs")
    guild = MagicMock(id=_GUILD, chunked=False)
    rows = await board.standings(guild)
    assert [(r.user_id, r.text) for r in rows] == [
        (11, "5 right on Hard"),
        (10, "7 right on Easy"),
    ]
    rows = await board.standings(guild, detail="3")
    assert [(r.user_id, r.text) for r in rows] == [(11, "5 right"), (10, "2 right")]


@pytest.mark.asyncio
async def test_trivia_scores_but_is_not_a_quiz(quiz_db):
    from services.quiz.match import TRIVIA
    from utils.db import quiz as db

    asked = _questions(30)

    async def _ask(number: int) -> None:
        match_id = await quiz_service.start_group(
            guild_id=_GUILD, channel_id=1, host_id=10, mode=TRIVIA, topic="general"
        )
        match = Match(TRIVIA, [asked[number]], [11, 10], length=1)
        match.open_round()
        match.submit(11, 1, WRONG)
        match.submit(10, 1, RIGHT)
        match.close_round()
        await quiz_service.record_group(match_id, _GUILD, match)

    await quiz_service.record_solo(_GUILD, "general", _played({10: 4}))
    for number in range(4, 24):
        await _ask(number)
    mine = await quiz_service.profile(_GUILD, 10)
    assert (mine.quizzes, mine.wins) == (1, 0)
    assert mine.points == 8 + 20 * NORMAL.points
    assert (await quiz_service.profile(_GUILD, 11)).points == 0
    # Twenty trivia questions do not push the quiz out of the memory.
    recent = set(await db.recent_question_ids(_GUILD, [10], 2))
    assert recent == {f"q{n}" for n in range(24)}


@pytest.mark.asyncio
async def test_the_best_duel_run_is_kept(quiz_db):
    from services import game_run_service as runs
    from services.rank_providers import get_provider
    from utils.db import game_runs

    try:
        for user, amount, level in ((10, 3, EASY), (10, 7, EASY), (10, 5, EASY), (11, 4, HARD)):
            assert await runs.keep_best(_GUILD, user, runs.DEATHMATCH, level, amount)
        assert await runs.keep_best(_GUILD, 12, runs.DEATHMATCH, EASY, 0)
        assert await runs.best(_GUILD, 10, runs.DEATHMATCH) == {1: 7}
        assert await runs.best(_GUILD, 10, "chess") == {}
        board = get_provider("duelruns")
        rows = await board.standings(MagicMock(id=_GUILD, chunked=False))
        assert [(r.user_id, r.text) for r in rows] == [
            (11, "4 beaten on Hard"),
            (10, "7 beaten on Easy"),
        ]
    finally:
        await game_runs.delete_for_guild(_GUILD)
    assert await game_runs.best(_GUILD, runs.DEATHMATCH) == []


@pytest.mark.asyncio
async def test_old_answers_count_as_normal(quiz_db):
    """Migration 118 on rows from before; undone afterwards."""
    from utils.db import pool

    path = Path(__file__).parents[3] / "disbot/migrations/118_quiz_levels.sql"
    async with pool.get().acquire() as conn:
        undo = conn.transaction()
        await undo.start()
        try:
            await conn.execute(
                "INSERT INTO quiz_scores (guild_id, user_id, topic, asked, correct) "
                "VALUES ($1, 10, 'norse', 9, 7)",
                _GUILD,
            )
            for table, more, value in (
                ("score_totals", "", ""),
                ("score_days", ", day", ", CURRENT_DATE"),
            ):
                await conn.execute(
                    f"INSERT INTO {table} (guild_id, stat, detail, user_id, amount{more})"
                    f" VALUES ($1, 'quiz', 'norse', 10, 7{value}),"
                    f" ($1, 'fish', 'pike', 10, 7{value})",
                    _GUILD,
                )
            await conn.execute(path.read_text(encoding="utf-8"))
            points = await conn.fetchval(
                "SELECT points FROM quiz_scores WHERE guild_id=$1", _GUILD
            )
            assert points == 14
            for table in ("score_totals", "score_days"):
                rows = await conn.fetch(
                    f"SELECT stat, amount FROM {table} WHERE guild_id=$1 "
                    "AND detail IN ('norse', 'pike')", _GUILD
                )
                assert {r["stat"]: r["amount"] for r in rows} == {"quiz": 14, "fish": 7}
        finally:
            await undo.rollback()


@pytest.mark.asyncio
async def test_practice_is_not_stored(quiz_db):
    match = Match(MODES["practice"], _questions(2), [10], length=1)
    match.open_round()
    match.submit(10, 1, RIGHT)
    match.close_round()
    assert await quiz_service.record_solo(_GUILD, "general", match) == []
    assert (await quiz_service.profile(_GUILD, 10)).quizzes == 0


@pytest.mark.asyncio
async def test_a_restart_cancels_what_was_running(quiz_db):
    match_id = await quiz_service.start_group(
        guild_id=_GUILD,
        channel_id=1,
        host_id=10,
        mode=MODES["classic"],
        topic="general",
    )
    await quiz_service.attach_message(match_id, 77)
    rows = [r for r in await quiz_service.cancel_cut_off() if r["guild_id"] == _GUILD]
    assert [(r["id"], r["message_id"]) for r in rows] == [(match_id, 77)]
    assert (
        await quiz_service.record_group(match_id, _GUILD, _played({10: 1, 11: 0})) == []
    )
    assert await quiz_service.leaderboard(_GUILD) == []


@pytest.mark.asyncio
async def test_prepare_draws_new_questions_first(quiz_db):
    ask = dict(
        policy=config.QuizPolicy(), mode=MODES["classic"], topic="norse", length=10
    )
    first = await quiz_service.prepare(_GUILD, [10], **ask)
    match = Match(MODES["classic"], first, [10], length=10)
    while match.open_round() is not None:
        match.close_round()
    await quiz_service.record_solo(_GUILD, "norse", match)
    asked = {q.question.id for q in first[:10]}
    second = await quiz_service.prepare(_GUILD, [10], **ask)
    assert not asked & {q.question.id for q in second}
    with pytest.raises(QuizError, match="turned off"):
        await quiz_service.prepare(
            _GUILD, [10], **{**ask, "policy": config.QuizPolicy(topics=("general",))}
        )


@pytest.mark.asyncio
async def test_plans_are_stored_claimed_once_and_limited(quiz_db):
    service = quiz_plan_service
    ask = dict(guild_id=_GUILD, channel_id=1, created_by=10, topic="norse", length=5)
    once = await service.add(
        **ask, mode="classic", difficulty=2, when=service.When(60, None, 120)
    )
    daily = await service.add(
        **ask, mode="race", difficulty=None, when=service.When(90, 86400, 60)
    )
    assert await service.for_guild(_GUILD) == [once, daily]
    assert not [p for p in await service.due() if p.guild_id == _GUILD]

    assert await service.claim(daily) is True
    assert await service.claim(daily) is False
    await service.note_problem(daily, "busy")
    moved = (await service.for_guild(_GUILD))[1]
    assert (
        moved.next_at == daily.next_at + timedelta(days=1) and moved.problem == "busy"
    )
    assert await service.claim(once) is True
    assert await service.for_guild(_GUILD) == [moved]

    assert await service.remove(_GUILD + 1, moved.id) is False
    assert await service.remove(_GUILD, moved.id) is True
    for _ in range(service.MAX_PLANS):
        await service.add(
            **ask, mode="race", difficulty=None, when=service.When(60, None, 60)
        )
    with pytest.raises(QuizError, match="Remove one"):
        await service.add(
            **ask, mode="race", difficulty=None, when=service.When(60, None, 60)
        )
