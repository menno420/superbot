"""``!trivia``: one question for the channel, with Discord mocked."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs.general_cog import General
from services import quiz_service
from services.quiz.config import QuizPolicy
from services.quiz.questions import Question, RoundQuestion
from services.quiz_service import QuizError
from views.quiz import trivia

# ruff: noqa: S101

RIGHT, WRONG = 0, 1
_QUESTION = RoundQuestion(
    Question(
        "n1",
        "norse",
        "k",
        1,
        "Who avenges Óðinn?",
        "Víðarr",
        ("Þórr", "Loki", "Baldr"),
        "He is a son of Óðinn.",
    ),
    ("Víðarr", "Þórr", "Loki", "Baldr"),
    RIGHT,
)


def _press(uid: int) -> MagicMock:
    interaction = MagicMock(spec=discord.Interaction)
    interaction.user = MagicMock(id=uid)
    done = {"value": False}

    async def _respond(*_a, **_k):
        done["value"] = True

    interaction.response = MagicMock()
    interaction.response.is_done = lambda: done["value"]
    for name in ("defer", "send_message"):
        setattr(interaction.response, name, AsyncMock(side_effect=_respond))
    interaction.followup = MagicMock(send=AsyncMock())
    interaction.edit_original_response = AsyncMock()
    return interaction


def _said(interaction) -> str:
    calls = [
        *interaction.response.send_message.await_args_list,
        *interaction.followup.send.await_args_list,
    ]
    return " ".join(str(c.kwargs.get("content") or "") for c in calls)


@pytest.fixture
def stored():
    with (
        patch.object(quiz_service, "start_group", AsyncMock(return_value=7)),
        patch.object(quiz_service, "attach_message", AsyncMock()),
        patch.object(quiz_service, "cancel", AsyncMock(return_value=True)) as cancel,
        patch.object(
            quiz_service, "record_group", AsyncMock(return_value=[])
        ) as record,
        patch.object(
            quiz_service, "prepare", AsyncMock(return_value=[_QUESTION])
        ) as prepare,
        patch.object(
            trivia, "load_policy", AsyncMock(return_value=QuizPolicy(style="none"))
        ),
    ):
        yield SimpleNamespace(cancel=cancel, record=record, prepare=prepare)


def _channel() -> MagicMock:
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = 100
    channel.guild = MagicMock(id=42)
    channel.permissions_for = lambda _me: discord.Permissions.all()
    channel.send = AsyncMock(return_value=MagicMock(id=900, edit=AsyncMock()))
    return channel


async def _posted(running=None, channel=None) -> trivia.Trivia:
    asked = trivia.Trivia(
        {} if running is None else running,
        channel or _channel(),
        MagicMock(id=42),
        MagicMock(id=1),
        "mixed",
    )
    await asked.post()
    return asked


async def _shown(asked) -> str:
    for _ in range(200):
        if asked.message.edit.await_args is not None:
            return asked.message.edit.await_args.kwargs["embed"].description
        await asyncio.sleep(0.01)
    raise AssertionError("the answer was never shown")


@pytest.mark.asyncio
async def test_the_first_right_answer_wins_and_wrong_ones_get_one_try(stored):
    running = {}
    asked = await _posted(running)
    assert list(running) == [100]
    wrong = _press(5)
    await asked.answer(wrong, 1, WRONG)
    assert "not **Þórr**" in _said(wrong) and "Víðarr" not in _said(wrong)
    again = _press(5)
    await asked.answer(again, 1, RIGHT)
    assert "one try" in _said(again)

    first, second = _press(6), _press(8)
    await asyncio.gather(asked.answer(first, 1, RIGHT), asked.answer(second, 1, RIGHT))
    assert "Too late" in _said(second)
    text = await _shown(asked)
    assert "<@6> had it first!** +2 points" in text
    assert "❌ <@5>" in text and "<@8>" not in text
    assert "Víðarr** (English: Vidar)" in text
    match = stored.record.await_args.args[2]
    assert {uid: p.correct for uid, p in match.players.items()} == {5: 0, 6: 1}
    assert running == {}


def test_the_banner_does_not_count_to_one():
    from services.quiz.match import TRIVIA, Match
    from views.quiz import pictures

    match = Match(TRIVIA, [_QUESTION], [1], length=1)
    match.open_round()
    with patch.object(pictures, "render_quiz_banner") as drawn:
        pictures.banner(match, "auto", "First right answer wins")
    assert drawn.call_args.args[1] == "Trivia"
    assert drawn.call_args.kwargs["total"] == 0


@pytest.mark.asyncio
async def test_time_runs_out(stored):
    with patch.object(trivia, "OPEN_SECONDS", 0.01):
        asked = await _posted()
        assert "Nobody had it" in await _shown(asked)
        stored.cancel.assert_awaited_once_with(7)
        stored.record.assert_not_awaited()

        asked = await _posted()
        await asked.answer(_press(5), 1, WRONG)
        text = await _shown(asked)
    assert "Nobody had it" in text and "<@5>" in text
    stored.record.assert_awaited_once()  # a wrong answer counts as asked


@pytest.mark.asyncio
async def test_names_in_english_for_who_asks(stored):
    asked = await _posted()
    press = _press(5)
    await asked.show_names(press, "en")
    assert "Who avenges Odin?" in _said(press) and "→ **Vidar**" in _said(press)
    assert asked.tried == {}
    await asked.answer(_press(5), 1, RIGHT)
    await _shown(asked)


@pytest.mark.asyncio
async def test_one_question_per_channel_and_the_next_one(stored):
    running, channel = {}, _channel()
    asked = await _posted(running, channel)
    with pytest.raises(QuizError, match="already a question"):
        await _posted(running, channel)
    await asked.answer(_press(5), 1, RIGHT)
    await _shown(asked)
    view = asked._view
    button = next(c for c in view.children if c.label == "Another one")
    await asyncio.gather(button.callback(_press(8)), button.callback(_press(9)))
    assert channel.send.await_count == 2  # two presses, one new question
    assert running[100].host.id == 8
    assert button not in view.children
    await running[100].answer(_press(5), 1, RIGHT)


@pytest.mark.asyncio
async def test_a_message_discord_refuses_frees_the_channel(stored):
    channel, running = _channel(), {}
    channel.send = AsyncMock(
        side_effect=discord.HTTPException(MagicMock(status=500), "x")
    )
    with pytest.raises(QuizError):
        await _posted(running, channel)
    assert running == {}
    stored.cancel.assert_awaited_once_with(7)
    channel.permissions_for = lambda _me: discord.Permissions.none()
    with pytest.raises(QuizError, match="Send Messages"):
        await _posted(running, channel)


@pytest.mark.asyncio
async def test_the_command_takes_a_topic():
    cog = General(MagicMock())
    ctx = MagicMock(send=AsyncMock())
    with patch("cogs.general_cog.Trivia") as made:
        made.return_value.post = AsyncMock()
        await General.trivia.callback(cog, ctx, topic="")
        await General.trivia.callback(cog, ctx, topic="norse")
        assert [c.args[4] for c in made.call_args_list] == ["mixed", "norse"]
        await General.trivia.callback(cog, ctx, topic="cooking")
        assert made.call_count == 2
        assert "no questions about that" in ctx.send.await_args.args[0]
        made.return_value.post = AsyncMock(side_effect=QuizError("Busy."))
        await General.trivia.callback(cog, ctx, topic="")
        assert ctx.send.await_args.args[0] == "❌ Busy."
