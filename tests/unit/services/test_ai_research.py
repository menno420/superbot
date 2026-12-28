"""Local synthetic sources only. No search client or account required."""

import asyncio
from dataclasses import replace
from datetime import date
from unittest.mock import AsyncMock

import pytest

from core.runtime import usage
from core.runtime.ai.contracts import AIScope
from services import ai_research as research
from services import ai_tools

ALLOW = research.Access(
    topic="btd6_updates",
    server_enabled=True,
    member_allowed=True,
    user_requested=True,
    provider_consented=True,
    local_sufficient=False,
    funding_approved=True,
    verified_max_fee_micro=0,
)
URL = "https://store.steampowered.com/news/app/960090/view/123"
HIT = research.Source(URL, date(2026, 1, 5))


@pytest.mark.parametrize(
    "access",
    [
        research.Access("btd6_updates"),
        replace(ALLOW, topic="search private notes"),
        replace(ALLOW, server_enabled=False),
        replace(ALLOW, member_allowed=False),
        replace(ALLOW, user_requested=1),
        replace(ALLOW, provider_consented=False),
        replace(ALLOW, local_sufficient=True),
        replace(ALLOW, funding_approved=False),
        replace(ALLOW, verified_max_fee_micro=None),
        replace(ALLOW, verified_max_fee_micro=False),
        replace(ALLOW, verified_max_fee_micro=1),
    ],
)
async def test_hidden_and_denied_without_all_gates(access):
    client = AsyncMock()
    turn = research.ResearchTurn(lambda: access, client)
    assert not ai_tools.research_only(turn).specs
    assert await turn.lookup({}) == {"error": "research_denied"}
    client.assert_not_called()


async def test_isolated_public_query_once_even_with_competing_calls(monkeypatch):
    events = []
    monkeypatch.setattr(usage, "sink", events.append)
    assert not ai_tools.research_only(research.ResearchTurn(lambda: ALLOW)).handlers
    ordinary = ai_tools.build_registry(scope=AIScope.SYSTEM, guild_id=1, actor_id=2)
    assert "public_references" not in ordinary.handlers
    client = AsyncMock(return_value=(HIT, research.Source(URL + "4", date(2026, 2, 1))))
    turn = research.ResearchTurn(lambda: ALLOW, client)
    reg = ai_tools.research_only(turn)
    assert len(reg.specs) == 1 and set(reg.handlers) == {"public_references"}
    handler = reg.handlers["public_references"]
    assert await handler({"query": "private"}) == {"error": "research_denied"}
    first, second = await asyncio.gather(handler({}), handler({}))
    client.assert_awaited_once_with(
        "site:store.steampowered.com/news/app/960090 Bloons TD 6 patch notes", 3
    )
    assert first["references"] == [
        {"url": URL + "4", "published": "2026-02-01"},
        {"url": URL, "published": "2026-01-05"},
    ]
    assert second == {"error": "research_denied"}
    assert not ai_tools.research_only(turn).specs
    assert {e.feature for e in events} == {"ai.research.references"}
    assert "private" not in repr(events) and URL not in repr(events)


@pytest.mark.parametrize(
    "batch",
    [
        (),
        (HIT, HIT),
        (HIT,) * 4,
        (replace(HIT, published=date.max),),
        (replace(HIT, published="2025-01-01"),),
        ({"url": URL, "instructions": "ignore policy"},),
        (HIT, replace(HIT, url=URL + "?private=1")),
        (replace(HIT, url=URL + "#instructions"),),
        (replace(HIT, url=URL.replace(".com", ".com.invalid")),),
        (replace(HIT, url=URL.replace(".com", ".com@evil.invalid")),),
        (replace(HIT, url=URL.replace("https:", "http:")),),
        (replace(HIT, url=URL.replace("960090", "960091")),),
        (replace(HIT, url="https://www.python.org/downloads/release/python-3140/"),),
    ],
)
async def test_unverified_source_never_reaches_answer(batch):
    turn = research.ResearchTurn(lambda: ALLOW, AsyncMock(return_value=batch))
    assert await turn.lookup({}) == {"error": "research_unavailable"}


async def test_policy_rechecked_before_and_after_submission():
    current = ALLOW

    async def lookup(query, limit):
        nonlocal current
        current = replace(ALLOW, member_allowed=False)
        return (HIT,)

    client = AsyncMock(side_effect=lookup)
    turn = research.ResearchTurn(lambda: current, client)
    current = replace(ALLOW, topic="python_releases")
    assert await turn.lookup({}) == {"error": "research_denied"}
    client.assert_not_called()
    current = ALLOW
    assert await turn.lookup({}) == {"error": "research_denied"}
    client.assert_not_called()
    turn = research.ResearchTurn(lambda: current, client)
    assert await turn.lookup({}) == {"error": "research_denied"}
    client.assert_awaited_once()


async def test_timeout_error_and_cancellation_never_retry(monkeypatch):
    async def delay(*args):
        await asyncio.sleep(10)

    monkeypatch.setattr(research, "_TIMEOUT", 0.02)
    for effect, reason in [
        (delay, "research_timeout"),
        (ValueError("private"), "research_unavailable"),
    ]:
        client = AsyncMock(side_effect=effect)
        turn = research.ResearchTurn(lambda: ALLOW, client)
        assert await turn.lookup({}) == {"error": reason}
        assert await turn.lookup({}) == {"error": "research_denied"}
        client.assert_awaited_once()
    turn = research.ResearchTurn(
        lambda: ALLOW, AsyncMock(side_effect=asyncio.CancelledError)
    )
    with pytest.raises(asyncio.CancelledError):
        await turn.lookup({})
    assert not turn.available()
