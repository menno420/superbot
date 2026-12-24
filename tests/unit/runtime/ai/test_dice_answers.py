"""A random number in an AI answer comes from the randomizer, not the model."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from core.runtime.ai import natural_language_stage as nls
from core.runtime.ai.contracts import AIResponse, AIScope, ToolRequirementMode
from services import ai_orchestration_policy as orch
from services import ai_tools
from tests.unit.runtime.ai.test_ai_orchestration_wiring import _DEFAULT, _built


def _stack(text):
    return SimpleNamespace(
        render_system_prompt=lambda: "system",
        render_payload_text=lambda: text,
        user_message=text,
    )


@pytest.fixture
def asked(monkeypatch):
    seen = {}

    async def resolve(ctx, *, dry_run=False):
        return _DEFAULT

    async def execute(request, *, tool_handlers=None):
        seen.update(request=request, handlers=tool_handlers or {})
        return AIResponse(task=request.context.task, provider="x", model="m", text="ok")

    monkeypatch.setenv("AI_ENABLED", "1")
    monkeypatch.setenv("AI_TOOLS_ENABLED", "1")
    monkeypatch.setattr(orch, "resolve", resolve)
    monkeypatch.setattr("services.ai_gateway.execute", execute)
    return seen


async def test_a_request_for_dice_must_use_the_randomizer(asked):
    events = []
    await nls._invoke_gateway(
        _stack("roll a d20"), _built(), object(), tool_events=events
    )
    choice = asked["request"].tool_choice
    assert choice.mode is ToolRequirementMode.REQUIRED_TOOL
    assert choice.tool_name == "roll_dice"

    result = await asked["handlers"]["roll_dice"]({"kind": "dice", "high": 20})
    assert 1 <= result["result"] <= 20
    # The model claims another number; the bot's own line stands above it.
    shown = nls._truthful_reply_text("You rolled a 99!", events)
    assert shown.startswith(result["line"]) and shown.endswith("You rolled a 99!")
    assert nls._rolled(events) == result["line"]
    echoed = nls._truthful_reply_text(f"{result['line']}\nNice!", events)
    assert echoed.count(result["line"]) == 1 and echoed.endswith("Nice!")
    assert nls._truthful_reply_text(result["line"], events) == result["line"]


async def test_other_questions_leave_the_model_free(asked):
    await nls._invoke_gateway(_stack("hi there"), _built(), object(), tool_events=[])
    assert asked["request"].tool_choice.mode is ToolRequirementMode.AUTO


async def test_a_second_try_at_the_words_does_not_roll_again(asked):
    await nls._invoke_gateway(
        _stack("roll a d20"),
        _built(),
        object(),
        tool_events=[],
        grounding_constraint="fix the sum",
    )
    assert "roll_dice" not in asked["handlers"]
    assert asked["request"].tool_choice.mode is ToolRequirementMode.AUTO


async def test_the_model_sets_the_range_and_gets_words_when_it_is_wrong():
    registry = ai_tools.build_registry(scope=AIScope.USER, guild_id=1, actor_id=2)
    use = registry.handlers["roll_dice"]
    for _ in range(50):
        assert (
            10 <= (await use({"kind": "dice", "low": 10, "high": 20}))["result"] <= 20
        )
    assert (await use({"kind": "coin"}))["result"] in ("Heads", "Tails")
    assert (await use({"kind": "pick", "options": ["a", "b"]}))["result"] in ("a", "b")
    made = (await use({"kind": "teams", "options": list("abcd"), "count": 2}))["result"]
    assert [len(t) for t in made] == [2, 2]
    for wrong in (
        {"kind": "dice", "low": 5, "high": 5},
        {"kind": "dice", "high": "many"},
        {"kind": "pick"},
        {"kind": "dice", "keep": "none"},
    ):
        answer = await use(wrong)
        assert answer["error"] and "line" not in answer


async def test_a_failed_attempt_leaves_no_second_die(asked):
    events = []
    for _ in range(2):  # the whole answer is tried again, for example without a picture
        await nls._invoke_gateway(
            _stack("roll a d20"), _built(), object(), tool_events=events
        )
        await asked["handlers"]["roll_dice"]({"kind": "dice", "high": 20})
    assert len(events) == 1
    asked["handlers"].start_again()  # the gateway takes another provider
    assert events == []


async def test_what_the_bot_shows_is_redacted(asked):
    events = []
    await nls._invoke_gateway(
        _stack("pick one at random"), _built(), object(), tool_events=events
    )
    secret = "someone.private@example.com"
    await asked["handlers"]["roll_dice"]({"kind": "pick", "options": [secret, secret]})
    assert events and secret not in events[0]


async def test_long_teams_are_shown_in_full():
    from unittest.mock import AsyncMock

    from cogs.general_cog import General
    from utils import dice

    ctx = SimpleNamespace(send=AsyncMock(), author=SimpleNamespace(mention="<@1>"))
    names = [f"{n:02}" + "x" * 80 for n in range(50)]
    await General._show_chance(None, ctx, lambda: dice.teams(names, 2)[1])
    shown = "".join(call.args[0] for call in ctx.send.await_args_list)
    assert all(len(call.args[0]) <= 2000 for call in ctx.send.await_args_list)
    assert len(ctx.send.await_args_list) > 1
    joined = shown.replace("\n", "")
    assert sum(joined.count(name) for name in names) >= 47  # a name may span two pages
