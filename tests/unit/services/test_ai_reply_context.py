"""The bot keeps its fixed answers in mind and knows what a member replies to."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from core.runtime.ai import natural_language_stage as stage_module
from core.runtime.ai.contracts import PolicyDenialReason
from core.runtime.message_pipeline import MessagePipelineContext
from services import (
    ai_conversation_service,
    ai_instruction_service,
    ai_reply_context,
    ai_task_router,
)
from services.ai_natural_language_policy import PolicyDecision

# ruff: noqa: S101

_BOT = 7
_ANSWER = (
    "A Degree 100 paragon needs 200,000 power: 21,951,360 pops and 3.90x its price."
)


@pytest.fixture(autouse=True)
def _empty_memory():
    ai_conversation_service._reset_for_tests()
    yield
    ai_conversation_service._reset_for_tests()


def _reply(text: str, *, to: str, author_id: int = _BOT) -> SimpleNamespace:
    author = SimpleNamespace(id=author_id, display_name="Sam")
    return SimpleNamespace(
        content=text,
        reference=SimpleNamespace(resolved=SimpleNamespace(content=to, author=author)),
    )


def test_reads_the_message_behind_a_reply() -> None:
    own = ai_reply_context.replied_to(_reply("even out", to=_ANSWER), bot_user_id=_BOT)
    assert own is not None and own.is_own and own.text == _ANSWER
    other = ai_reply_context.replied_to(
        _reply("true?", to="moabs are easy", author_id=8), bot_user_id=_BOT
    )
    assert other is not None and not other.is_own and other.display_name == "Sam"
    plain = SimpleNamespace(content="hi", reference=None)
    assert ai_reply_context.replied_to(plain, bot_user_id=_BOT) is None


def test_an_own_answer_lost_in_a_restart_comes_back_once() -> None:
    target = ai_reply_context.RepliedTo(_ANSWER, is_own=True)
    ai_reply_context.restore(1, 2, 3, target)
    ai_reply_context.restore(1, 2, 3, target)
    turns = ai_conversation_service.recent_turns(1, 2)
    assert [(turn.role, turn.text) for turn in turns] == [("assistant", _ANSWER)]


def test_another_members_message_is_not_stored() -> None:
    ai_reply_context.restore(
        1, 2, 3, ai_reply_context.RepliedTo("secret", is_own=False)
    )
    assert ai_conversation_service.recent_turns(1, 2) == []


async def test_the_prompt_shows_the_replied_to_message_last() -> None:
    stack = await ai_instruction_service.assemble(
        guild_id=1,
        user_message="make all of those even out",
        profile_ids=(),
        replied_to=ai_reply_context.RepliedTo(_ANSWER, is_own=True),
    )
    assert "replied_to_message" in stack.data[-1]
    assert "[assistant]" in stack.data[-1] and "21,951,360" in stack.data[-1]


@pytest.mark.parametrize(
    ("text", "is_btd6"),
    [
        ("Make all of those even out", True),
        ("Balance pops and cash", True),
        ("what about on hard", True),
        ("Bruh", False),
        ("Bro what", False),
        ("thanks a lot man", False),
    ],
)
def test_a_reply_to_a_bloons_answer_carries_on(text: str, is_btd6: bool) -> None:
    task = ai_task_router.classify(text, replies_to_btd6_answer=True).task.value
    assert (task == "btd6.answer") is is_btd6


@pytest.mark.parametrize(
    "question",
    [
        "How many pops do you need for a well round d100 paragon",
        "Calculate a d100 paragon with balanced pops and cash",
    ],
)
async def test_a_fixed_answer_is_remembered(monkeypatch, question: str) -> None:
    monkeypatch.setattr(
        stage_module.ai_permission_service,
        "snapshot",
        AsyncMock(return_value=SimpleNamespace(level=9, is_fresh_user=False)),
    )
    monkeypatch.setattr(
        stage_module.ai_permission_service, "is_on_cooldown", lambda *a, **k: False
    )
    monkeypatch.setattr(
        stage_module.ai_natural_language_policy,
        "resolve",
        AsyncMock(
            return_value=PolicyDecision(
                allowed=True,
                reason_code=PolicyDenialReason.NONE,
                effective_min_level=0,
                effective_cooldown=0,
                policy_snapshot_hash="h",
            ),
        ),
    )
    monkeypatch.setattr(
        stage_module.ai_decision_audit_service, "record", AsyncMock(return_value=1)
    )
    monkeypatch.setattr(
        "services.ai_preset_service.lookup", AsyncMock(return_value=None)
    )
    message = MagicMock()
    message.content = question
    message.guild.id, message.channel.id, message.author.id = 99, 1, 42
    message.channel.category_id = None
    message.channel.send = AsyncMock()
    message.author.bot = False
    message.author.roles = []
    message.mentions, message.mention_everyone = [], False
    message.attachments, message.reference = [], None
    bot = MagicMock()
    bot.user = SimpleNamespace(id=_BOT, mentioned_in=lambda _msg: False)

    await stage_module.AINaturalLanguageStage().process(
        MessagePipelineContext(bot=bot, message=message),
    )

    message.channel.send.assert_awaited_once()
    turns = ai_conversation_service.recent_turns(99, 1)
    assert [turn.role for turn in turns] == ["user", "assistant"]
    assert "21,951,360" in turns[1].text


def test_the_general_paragon_answer_counts_as_a_bloons_answer() -> None:
    from services import btd6_quick_answer_service

    answer = btd6_quick_answer_service.any_paragon_line(100)
    assert ai_task_router.classify(answer).task.value == "btd6.answer"
