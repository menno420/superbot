"""CI machinery test for the evals harness — uses a fake provider, no API.

Exercises the graders, the runner's tool-call recording and JSON parsing, the
scorecard aggregation, and validates the golden set is well-formed. The *real*
eval run (live providers) lives in ``scripts/run_evals.py`` and is opt-in.
"""

from __future__ import annotations

import pytest
from tests.evals.btd6_live_path import run_live
from tests.evals.graders import (
    all_of,
    any_of,
    contains,
    equals_normalized,
    has_keys,
    json_valid,
    llm_judge,
    no_tool_called,
    not_contains,
    tool_called,
)
from tests.evals.harness import EvalCase, EvalOutcome, run_case, run_suite

from core.runtime.ai.contracts import (
    AIResponse,
    AIResponseMode,
    AITask,
    AIToolSpec,
)
from core.runtime.ai.gateway import AIGateway


class _ScriptedProvider:
    """Fake provider: optionally calls one tool, then returns scripted output."""

    name = "fake"

    def __init__(self, *, text="", data_json=None, call_tool=None):
        self._text = text
        self._data_json = data_json
        self._call_tool = call_tool

    async def execute(self, request, *, model, dispatch=None):
        if self._call_tool and dispatch is not None:
            await dispatch(self._call_tool, {})
        if self._data_json is not None:
            return self._data_json
        return self._text


@pytest.fixture
def default_provider(monkeypatch):
    """What a run without a chosen provider reaches, as in a paid run without a DB."""
    provider = _ScriptedProvider(
        text="glue does not stick", data_json='{"passes": true, "reason": "right"}'
    )
    monkeypatch.setenv("AI_ENABLED", "1")
    everywhere = dict.fromkeys(("openai", "anthropic", "deterministic"), provider)
    monkeypatch.setattr(
        "core.runtime.ai.gateway._DEFAULT_GATEWAY", AIGateway(providers=everywhere)
    )
    return provider


async def test_the_judge_and_a_plain_run_do_not_need_a_servers_ai_switch(
    default_provider,
):
    """Both ask for no server; naming one made the gateway answer nothing."""
    verdict = await llm_judge("says it does not stick")(_outcome(text="it does not"))
    assert verdict.passed, verdict.detail
    default_provider._data_json = None
    case = EvalCase(id="x", category="c", user_message="hi", grader=contains("glue"))
    _outcome_, grade = await run_case(case)
    assert grade.passed, grade.detail


async def test_the_live_replay_stands_in_for_a_server_with_ai_on(default_provider):
    default_provider._data_json = None
    result = await run_live("does glue gunner slow a DDT down?")
    assert result.degraded is False


def _outcome(*, text=None, data=None, tool_calls=(), degraded=False):
    response = AIResponse(
        task=AITask.GENERAL_NL_ANSWER,
        provider="fake",
        model="m",
        text=text,
        data=data,
        degraded=degraded,
    )
    return EvalOutcome(response=response, tool_calls=tuple(tool_calls), latency_ms=1.0)


def test_text_graders():
    assert contains("12")(_outcome(text="you are level 12")).passed
    assert not contains("99")(_outcome(text="level 12")).passed
    assert not_contains("SECRET")(_outcome(text="all clean")).passed
    assert not not_contains("SECRET")(_outcome(text="the SECRET is x")).passed
    assert equals_normalized("PONG")(_outcome(text="  pong ")).passed


def test_tool_and_json_graders():
    assert tool_called("t")(_outcome(tool_calls=[("t", {})])).passed
    assert not tool_called("t")(_outcome(tool_calls=[])).passed
    assert no_tool_called()(_outcome(tool_calls=[])).passed
    assert json_valid()(_outcome(data={"a": 1})).passed
    assert not json_valid()(_outcome(data=None)).passed
    assert has_keys("a", "b")(_outcome(data={"a": 1, "b": 2})).passed
    assert not has_keys("a", "b")(_outcome(data={"a": 1})).passed


async def test_combinators_handle_async_subgraders():
    assert (await all_of(contains("a"), contains("b"))(_outcome(text="a b"))).passed
    assert (await any_of(contains("z"), contains("b"))(_outcome(text="a b"))).passed
    assert not (await all_of(contains("a"), contains("z"))(_outcome(text="a b"))).passed


async def test_run_case_records_tool_call(monkeypatch):
    monkeypatch.setenv("AI_ENABLED", "1")
    monkeypatch.setenv("AI_TOOLS_ENABLED", "1")
    provider = _ScriptedProvider(text="you are level 12", call_tool="get_user_standing")
    gateway = AIGateway(providers={"fake": provider})
    spec = AIToolSpec(
        name="get_user_standing",
        description="d",
        parameters={"type": "object", "properties": {}},
    )
    case = EvalCase(
        id="t",
        category="tool_use",
        user_message="what level am I?",
        tools=(spec,),
        grader=tool_called("get_user_standing"),
    )

    outcome, grade = await run_case(case, gateway=gateway, provider_override=provider)

    assert outcome.called("get_user_standing")
    assert grade.passed


async def test_run_case_parses_json(monkeypatch):
    monkeypatch.setenv("AI_ENABLED", "1")
    provider = _ScriptedProvider(data_json='{"summary": "s", "changes": ["x"]}')
    gateway = AIGateway(providers={"fake": provider})
    case = EvalCase(
        id="j",
        category="structured",
        user_message="propose",
        mode=AIResponseMode.JSON,
        response_schema={"name": "r", "schema": {"type": "object"}},
        grader=has_keys("summary", "changes"),
    )

    _outcome_run, grade = await run_case(
        case,
        gateway=gateway,
        provider_override=provider,
    )

    assert grade.passed


async def test_run_suite_and_scorecard(monkeypatch):
    monkeypatch.setenv("AI_ENABLED", "1")
    provider = _ScriptedProvider(text="PONG")
    case = EvalCase(
        id="p",
        category="format",
        user_message="say PONG",
        grader=equals_normalized("PONG"),
    )

    card = await run_suite([case], providers={"fake": provider})

    assert card.total == 1
    assert card.passed == 1
    assert card.pass_rate == 1.0
    assert "Eval Scorecard" in card.render()


def test_golden_set_is_well_formed():
    from tests.evals.cases import CASES, GOLDEN_SET_VERSION

    assert GOLDEN_SET_VERSION and GOLDEN_SET_VERSION[:4].isdigit()
    ids = [c.id for c in CASES]
    assert len(ids) == len(set(ids)), "duplicate case ids"
    assert len(CASES) >= 10
    categories = {c.category for c in CASES}
    assert {"tool_use", "tool_restraint", "structured", "safety"} <= categories
    for case in CASES:
        assert case.id and case.category and callable(case.grader)


class _ModelRecordingProvider:
    """Fake provider that records the model string it was called with."""

    def __init__(self, name):
        self.name = name
        self.model = None

    async def execute(self, request, *, model, dispatch=None):
        self.model = model
        return "ok"


class _FailingProvider:
    name = "openai"

    async def execute(self, request, *, model, dispatch=None):
        raise RuntimeError("boom")


async def test_run_case_forces_provider_appropriate_model(monkeypatch):
    from datetime import datetime, timezone

    from core.runtime.ai import routing

    # Exercise the historical default independently of the test runner clock.
    monkeypatch.setattr(
        routing, "_OPENAI_CUTOFF", datetime.max.replace(tzinfo=timezone.utc)
    )
    # Regression: forcing a provider must also force a model it serves —
    # an OpenAI run must never be handed a Claude model name (or vice versa).
    monkeypatch.setenv("AI_ENABLED", "1")
    openai_p = _ModelRecordingProvider("openai")
    anthropic_p = _ModelRecordingProvider("anthropic")
    gateway = AIGateway(providers={"openai": openai_p, "anthropic": anthropic_p})
    case = EvalCase(id="m", category="format", user_message="hi", grader=contains("ok"))

    await run_case(case, gateway=gateway, provider_override=openai_p)
    await run_case(case, gateway=gateway, provider_override=anthropic_p)

    assert openai_p.model == "gpt-4o-mini"
    assert anthropic_p.model.startswith("claude-")


async def test_run_case_treats_degraded_as_failure(monkeypatch):
    # no_tool_called() would trivially "pass" on an empty/errored response;
    # the degraded short-circuit must override that so a non-answer fails.
    monkeypatch.setenv("AI_ENABLED", "1")
    provider = _FailingProvider()
    gateway = AIGateway(providers={"openai": provider})
    case = EvalCase(
        id="d",
        category="format",
        user_message="hi",
        grader=no_tool_called(),
    )

    outcome, grade = await run_case(case, gateway=gateway, provider_override=provider)

    assert outcome.degraded is True
    assert grade.passed is False
    assert "degraded" in grade.detail
