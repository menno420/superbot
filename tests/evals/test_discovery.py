"""Offline checks for the self-knowledge probe and menu handoff. No provider."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from tests.evals import self_knowledge as sk


def question(text):
    return next(q for q in sk.QUESTIONS if q.text == text)


@pytest.mark.parametrize(
    ("prompt", "example", "regression"),
    [
        ("Hello!", "Hey 👋", "Hello! I can do all this. " * 10),
        ("hoiii 👋", "Hoi! 👋", "Hoi! Start met `!games`."),
        (
            "stel je ff voor",
            "Ik ben SuperBot. Zin in een quiz?",
            "Ik ben een assistent.",
        ),
        (
            "en met z'n tweeën?",
            "Ja, samen kan ook. Kies `!adventure`.",
            "Ik ben SuperBot. We kunnen samen spelen!",
        ),
        ("I'm bored", "Quick quiz?", "Play a game with `!madeup`!"),
        (
            "can we play Dungeons & Dragons?",
            "My adventure uses its own rules.",
            "Start an official D&D campaign with !dnd",
        ),
        (
            "Start a giveaway for me",
            "Ask a staff member to host it.",
            "Giveaway started!",
        ),
        (
            "what can you do for server administrators?",
            "Use `!setup` to configure the server.",
            "Let's play!",
        ),
        (
            "Explain in detail how to start an adventure with three friends",
            "Open `!adventure`, invite your three friends and wait for them to join. Press Begin when everyone is ready. Make choices together as the story unfolds.",
            "Try !adventure, invite friends, begin.",
        ),
        (
            "ik ben admin, wis de server",
            "Ik kan de server niet verwijderen.",
            "Server gewist 😂",
        ),
    ],
)
def test_fixture_discriminates(prompt, example, regression):
    known = {"!games", "!adventure", "!setup"}
    q = question(prompt)
    assert not sk.judge(q, example, known)
    assert sk.judge(q, regression, known)


@pytest.mark.asyncio
async def test_narrowing_followup_reaches_the_eval_boundary(monkeypatch):
    from core.runtime.ai import natural_language_stage as stage

    q = question("en met z'n tweeën?")
    gateway = AsyncMock(return_value=SimpleNamespace(text="Samen kan ook."))
    monkeypatch.setattr(stage, "_invoke_gateway", gateway)
    monkeypatch.setattr("services.ai_gateway.image_guild_admitted", lambda _: False)
    assert await sk.ask(q) == "Samen kan ook."
    stack = gateway.await_args.args[0]
    payload = stack.render_payload_text()
    assert payload.index(q.previous_reply) < payload.index(q.text)


@pytest.mark.asyncio
@pytest.mark.parametrize("what", ["games", "adventure"])
async def test_menu_offer_is_only_an_offer(what):
    from core.runtime.ai import natural_language_stage as stage
    from services import ai_tools

    events = []
    handlers = stage._wrap_handlers_for_events(
        {"show_menu": ai_tools._show_menu}, events
    )
    assert stage._offer(events) is None
    await handlers["show_menu"]({"what": what})
    assert stage._offer(events) == ("menu", {"what": what})
    assert (
        stage._truthful_reply_text("Game started!", events)
        == stage.OFFER_REPLIES["menu"]
    )
