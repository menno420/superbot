"""Re-test 2026-12-21, batch B3 — one effective AI provider; paragon floor.

* Settings showed "deterministic (default)", ``!ai status`` "Bot default
  provider openai" and readiness "anthropic (bot default)" — three answers to
  "which AI replies here?". The chat route is now labelled as a route, and
  every screen names the one effective provider with its origin.
* "@SuperBot how do you get a degree 100 paragon?" got "I held it back": the
  model's answer added towers and figures outside the data, the guard blocked
  it twice, and the floor had no code-built answer for degree mechanics.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import ai_readiness_service as svc
from services import btd6_context_service

_QUESTION = "how do you get a degree 100 paragon?"


def _route_to(monkeypatch, provider: str | None) -> None:
    monkeypatch.setenv("AI_DEFAULT_PROVIDER", "openai")
    if provider:
        model = {"anthropic": "claude-haiku-4-5", "openai": "gpt-6-luna"}[provider]
        monkeypatch.setenv("AI_ROUTING_GENERAL_NL_ANSWER", f"{provider}:{model}")
    else:
        monkeypatch.delenv("AI_ROUTING_GENERAL_NL_ANSWER", raising=False)


# --- one effective provider ---------------------------------------------------


def test_routed_chat_provider_is_labelled_as_the_route(monkeypatch):
    _route_to(monkeypatch, "anthropic")
    provider = SimpleNamespace(default_provider="openai")
    name, source = svc.effective_chat_provider(
        provider, SimpleNamespace(default_provider="")
    )
    assert (name, source) == ("anthropic", "route")
    line = svc.describe_reply_provider(name, source)
    assert line == "anthropic (from the bot's reply routing)"


def test_readiness_ok_detail_names_the_route_not_bot_default(monkeypatch):
    from services.ai_config_projection_service import PolicySnapshot

    _route_to(monkeypatch, "anthropic")
    finding = svc._check_provider_configured(
        SimpleNamespace(
            default_provider="openai", degraded=False, last_error_type=None
        ),
        PolicySnapshot(guild_id=1, enabled=True, default_provider=""),
    )
    assert finding.status == svc.STATUS_OK
    assert "anthropic (from the bot's reply routing)" in finding.detail
    assert "bot default" not in finding.detail


@pytest.mark.parametrize("model", ["any-model", "gpt-6-luna"])
def test_readiness_rejects_bad_anthropic_route(monkeypatch, model):
    from services.ai_config_projection_service import PolicySnapshot

    _route_to(monkeypatch, "anthropic")
    monkeypatch.setenv("AI_ROUTING_GENERAL_NL_ANSWER", f"anthropic:{model}")
    finding = svc._check_provider_configured(
        SimpleNamespace(
            default_provider="openai", degraded=False, last_error_type=None
        ),
        PolicySnapshot(guild_id=1, enabled=True, default_provider=""),
    )
    assert finding.status == svc.STATUS_ERROR
    assert "does not match the provider" in finding.detail
    assert model not in finding.detail


def test_bot_reply_provider_without_route_reads_the_bot_default(monkeypatch):
    _route_to(monkeypatch, None)
    assert svc.bot_reply_provider() == ("openai", "bot")


@pytest.mark.asyncio
async def test_ai_status_leads_with_the_reply_provider(monkeypatch):
    from cogs import ai_cog

    report = SimpleNamespace(summary="Ready")
    monkeypatch.setattr(svc, "scan", AsyncMock(return_value=report))
    monkeypatch.setattr(
        svc,
        "reply_provider_line",
        AsyncMock(return_value="anthropic (from the bot's reply routing)"),
    )
    embed = ai_cog.build_status_embed()
    await ai_cog._attach_readiness_summary(embed, SimpleNamespace(id=7), MagicMock())
    names = [field.name for field in embed.fields]
    assert names[1] == "Replies here use"
    assert embed.fields[1].value == "anthropic (from the bot's reply routing)"
    assert "Bot default provider" not in names
    assert "Last provider used" not in names


def test_settings_page_shows_what_an_unset_provider_follows(monkeypatch):
    from cogs.ai.schemas import AI_SETTINGS

    _route_to(monkeypatch, "anthropic")
    spec = next(s for s in AI_SETTINGS if s.name == "ai_default_provider")
    assert spec.unset_label is not None
    label = spec.unset_label()
    assert label.startswith("not set — follows the bot")
    assert "anthropic" in label
    assert "deterministic" not in label


@pytest.mark.asyncio
async def test_settings_block_uses_unset_label_for_default(monkeypatch):
    from cogs.ai.schemas import AI_SETTINGS
    from core.runtime import subsystem_schema
    from services import settings_resolution
    from views.settings import subsystem_view

    _route_to(monkeypatch, "anthropic")
    monkeypatch.setattr(
        subsystem_schema,
        "get_schema",
        lambda name: SimpleNamespace(settings=AI_SETTINGS),
    )

    async def _resolve(guild_id, subsystem, name):
        return SimpleNamespace(value="deterministic", provenance="default", valid=True)

    monkeypatch.setattr(settings_resolution, "resolve_setting", _resolve)
    lines = await subsystem_view._resolve_settings_block(1, "ai")
    provider_line = next(line for line in lines if "follows the bot" in line)
    assert "anthropic" in provider_line
    assert "deterministic" not in provider_line


# --- BTD6 paragon degree floor ------------------------------------------------


def test_paragon_mechanics_reply_answers_the_retest_question():
    reply = btd6_context_service.deterministic_paragon_mechanics_reply(_QUESTION)
    assert reply is not None
    assert "200,000 power" in reply
    assert "125,000" in reply and "80,000" in reply
    assert "v58" in reply


@pytest.mark.parametrize(
    "text",
    [
        "he is a paragon of virtue",
        "what does the ace paragon cost",
        "how do i get a d100 dart paragon",
        "how do you get to round 100",
    ],
)
def test_paragon_mechanics_reply_stays_out_of_other_questions(text):
    assert btd6_context_service.deterministic_paragon_mechanics_reply(text) is None


@pytest.mark.asyncio
async def test_blocked_paragon_answer_floors_to_the_mechanics_reply():
    from core.runtime.ai import natural_language_stage as stage

    channel = SimpleNamespace(send=AsyncMock())
    message = SimpleNamespace(
        id=1,
        channel=channel,
        to_reference=MagicMock(return_value=None),
    )
    decision, _reason = await stage._serve_btd6_floor(message, _QUESTION)
    assert decision == "replied"
    sent = " ".join(call.args[0] for call in channel.send.await_args_list)
    assert "200,000 power" in sent
    assert "held it back" not in sent
    assert all(
        isinstance(call.kwargs["allowed_mentions"], discord.AllowedMentions)
        for call in channel.send.await_args_list
    )
