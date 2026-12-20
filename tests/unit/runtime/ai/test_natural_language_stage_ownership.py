"""The chat AI stays out of messages another feature owns, and its text
matches what its tools did.

Regression for the 2026-12-20 fresh-server test: with natural-language
replies on server-wide the AI answered ``!remind 2 test`` / ``!poll`` /
``!fish`` and a counting move with "that feature isn't available" while the
real feature ran, chatted inside a support ticket, and replied "I've set up a
support ticket for you! [Open Ticket](#)" when only a confirm button existed.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from core.runtime.ai import natural_language_stage as mod
from core.runtime.ai.natural_language_stage import (
    TICKET_OFFER_REPLY,
    TOOL_EVENT_TICKET_OFFER,
    AINaturalLanguageStage,
    _truthful_reply_text,
    _wrap_handlers_for_events,
)

from .test_natural_language_stage import (  # noqa: F401 — fixture re-export
    _make_ctx,
    _make_message,
    _make_response,
    stub_services,
)


def _ctx_with_prefix(content: str, prefix: object = "!"):
    msg = _make_message()
    msg.content = content
    ctx = _make_ctx(msg)
    ctx.bot.get_prefix = AsyncMock(return_value=prefix)
    return ctx, msg


@pytest.fixture
def gateway(monkeypatch):
    from services import ai_gateway

    execute = AsyncMock(return_value=_make_response(text="AI reply"))
    monkeypatch.setattr(ai_gateway, "execute", execute)
    monkeypatch.setattr(mod, "_is_ticket_channel", AsyncMock(return_value=False))
    return execute


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "content",
    ["!remind 2 test", '!poll "Pick a day" Monday Tuesday', "!fish", "!nope"],
)
async def test_prefixed_commands_never_reach_the_ai(stub_services, gateway, content):
    ctx, msg = _ctx_with_prefix(content)
    await AINaturalLanguageStage().process(ctx)
    gateway.assert_not_awaited()
    msg.channel.send.assert_not_awaited()
    assert stub_services == []  # not even an audit row


@pytest.mark.asyncio
async def test_list_prefixes_are_honoured(stub_services, gateway):
    ctx, msg = _ctx_with_prefix("?daily", prefix=["!", "?"])
    await AINaturalLanguageStage().process(ctx)
    gateway.assert_not_awaited()


@pytest.mark.asyncio
async def test_mention_prefix_still_reaches_the_ai(stub_services, gateway):
    """A mention prefix is how members talk TO the AI — never a command marker."""
    ctx, msg = _ctx_with_prefix("<@1> what is up", prefix=["<@1> ", "!"])
    await AINaturalLanguageStage().process(ctx)
    gateway.assert_awaited_once()
    msg.channel.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_plain_message_still_reaches_the_ai(stub_services, gateway):
    ctx, msg = _ctx_with_prefix("what is the capital of the Netherlands?")
    await AINaturalLanguageStage().process(ctx)
    gateway.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("game", ["counting", "chain"])
async def test_active_game_channel_never_reaches_the_ai(stub_services, gateway, game):
    ctx, msg = _ctx_with_prefix("1")
    ctx.metadata["game_channel"] = game
    await AINaturalLanguageStage().process(ctx)
    gateway.assert_not_awaited()
    msg.channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_ticket_channel_never_reaches_the_ai(stub_services, gateway, monkeypatch):
    monkeypatch.setattr(mod, "_is_ticket_channel", AsyncMock(return_value=True))
    ctx, msg = _ctx_with_prefix("can someone help me")
    await AINaturalLanguageStage().process(ctx)
    gateway.assert_not_awaited()
    msg.channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_is_ticket_channel_fails_safe(monkeypatch):
    from services import ticket_service

    monkeypatch.setattr(
        ticket_service,
        "get_ticket_for_channel",
        AsyncMock(side_effect=RuntimeError("db down")),
    )
    assert await mod._is_ticket_channel(5) is False
    monkeypatch.setattr(
        ticket_service,
        "get_ticket_for_channel",
        AsyncMock(return_value={"id": 1}),
    )
    assert await mod._is_ticket_channel(5) is True
    assert await mod._is_ticket_channel(0) is False


# --- truthful ticket text ---------------------------------------------------


def test_ticket_offer_replaces_model_claim():
    claim = "I've set up a support ticket for you! [Open Ticket](#)"
    assert _truthful_reply_text(claim, [TOOL_EVENT_TICKET_OFFER]) == TICKET_OFFER_REPLY
    assert "No ticket exists until you do" in TICKET_OFFER_REPLY
    # Pressing the button opens the ticket at once (TicketConfirmView.open) —
    # the reply must not promise a form that never appears (Codex P2, #2483).
    assert "form" not in TICKET_OFFER_REPLY.lower()


def test_dead_links_are_unlinked():
    assert _truthful_reply_text("Press [Open Ticket](#) now", []) == (
        "Press Open Ticket now"
    )
    assert _truthful_reply_text("[here]()", []) == "here"
    real = "See [docs](https://example.com)"
    assert _truthful_reply_text(real, []) == real


@pytest.mark.asyncio
async def test_event_wrapper_records_only_posted_offers():
    events: list[str] = []
    offered = AsyncMock(return_value={"requested": True})
    refused = AsyncMock(return_value={"requested": False, "reason": "limit"})
    other = AsyncMock(return_value={"requested": True})
    wrapped = _wrap_handlers_for_events(
        {"open_support_ticket": refused, "server_overview": other},
        events,
    )
    await wrapped["open_support_ticket"]({})
    await wrapped["server_overview"]({})
    assert events == []
    wrapped = _wrap_handlers_for_events({"open_support_ticket": offered}, events)
    assert await wrapped["open_support_ticket"]({"subject": "x"}) == {"requested": True}
    assert events == [TOOL_EVENT_TICKET_OFFER]


@pytest.mark.asyncio
async def test_stage_sends_fixed_line_after_ticket_offer(
    stub_services,
    gateway,
    monkeypatch,
):
    async def fake_invoke(stack, built, ctx, *, ledger=None, tool_events=None, **_):
        if tool_events is not None:
            tool_events.append(TOOL_EVENT_TICKET_OFFER)
        return _make_response(text="I've set up a support ticket for you! [Open](#)")

    monkeypatch.setattr(mod, "_invoke_gateway", fake_invoke)
    ctx, msg = _ctx_with_prefix("I need help from staff")
    await AINaturalLanguageStage().process(ctx)
    msg.channel.send.assert_awaited_once()
    assert msg.channel.send.await_args.args[0] == TICKET_OFFER_REPLY
