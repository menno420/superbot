"""Somebody who asks the bot directly always sees something happen (2026-12-25).

When the AI service failed, said nothing, or the member's level was too low, the
bot stayed silent, which reads as a broken bot.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from core.runtime.ai import natural_language_stage as stage
from core.runtime.ai.contracts import PolicyDenialReason
from services import ai_gateway
from tests.unit.runtime.ai.test_natural_language_stage import (
    _make_allowed_decision,
    _make_ctx,
    _make_message,
    _make_response,
    stub_services,  # noqa: F401 — a fixture
)

# ruff: noqa: S101, F811


async def _ask(message):
    ctx = _make_ctx(message)
    ctx.bot.user.id = 7
    await stage.AINaturalLanguageStage().process(ctx)


def _message(mentioned: bool):
    message = _make_message()
    message.mentions = [SimpleNamespace(id=7)] if mentioned else []
    return message


@pytest.mark.parametrize("mentioned", [True, False])
@pytest.mark.parametrize(
    "answer",
    [
        AsyncMock(return_value=_make_response(text=None, degraded=True)),
        AsyncMock(return_value=_make_response(text="")),
        AsyncMock(side_effect=RuntimeError("away")),
    ],
    ids=["degraded", "empty", "errored"],
)
async def test_no_answer_gives_a_sign(monkeypatch, stub_services, answer, mentioned):
    monkeypatch.setattr(ai_gateway, "execute", answer)
    message = _message(mentioned)
    await _ask(message)
    signs = [call.args[0] for call in message.add_reaction.await_args_list]
    assert signs == ([stage.NO_ANSWER] if mentioned else [])


@pytest.mark.parametrize(
    ("reason", "mentioned", "signs"),
    [
        (PolicyDenialReason.BELOW_MIN_LEVEL, True, [stage.LOCKED]),
        (PolicyDenialReason.BELOW_MIN_LEVEL, False, []),
        (PolicyDenialReason.CHANNEL_DISABLED, True, []),
    ],
)
async def test_too_low_a_level_gives_a_lock(
    monkeypatch, stub_services, reason, mentioned, signs
):
    denied = replace(_make_allowed_decision(), allowed=False, reason_code=reason)
    monkeypatch.setattr(
        stage.ai_natural_language_policy, "resolve", AsyncMock(return_value=denied)
    )
    message = _message(mentioned)
    await _ask(message)
    assert [c.args[0] for c in message.add_reaction.await_args_list] == signs
    message.channel.send.assert_not_awaited()


async def test_a_refused_reaction_is_no_second_fault(monkeypatch, stub_services):
    monkeypatch.setattr(
        ai_gateway, "execute", AsyncMock(return_value=_make_response(text=""))
    )
    message = _message(True)
    message.add_reaction.side_effect = discord.Forbidden(MagicMock(status=403), "no")
    await _ask(message)
