"""A shared incentive can explain a receipt but can never permit an SDK call."""

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from core.runtime.ai import funding
from core.runtime.ai.contracts import (
    AIImage,
    AIRequest,
    AIRequestContext,
    AIScope,
    AITask,
    AIToolSpec,
)
from core.runtime.ai.providers.openai_provider import OpenAIProvider
from core.runtime.ai.routing import ModelPolicyError

KEY = "AI_OPENAI_FUNDING_PERIOD"
NOW = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
PRIMARY = "incentive:primary:2026-12-28"
SECONDARY = "incentive:secondary:2026-12-28"
LUNA = "gpt-6-luna"
MINI = "gpt-4o-mini-2024-07-18"
SNAPSHOT = funding.IncentiveSnapshot(PRIMARY, "build", NOW, 195_000, 1_000, 3_000)


def denial(**changes):
    kwargs = dict(
        period=PRIMARY,
        model=LUNA,
        now=NOW,
        snapshot=SNAPSHOT,
        input_bound=900,
        output_cap=100,
    )
    return funding.incentive_denial(**(kwargs | changes))


def test_whole_request_and_margin_including_other_projects_and_holds():
    # 250,000 * 80% - 195,000 - 1,000 - 3,000 = 1,000 left.
    # Even exactly fitting is not a provider-side reservation.
    assert denial() == "no_guarantee"
    assert denial(input_bound=901) == "exhausted"
    assert denial(output_cap=101) == "exhausted"
    for field in ("consumed", "outstanding", "external_hold"):
        assert (
            denial(snapshot=replace(SNAPSHOT, **{field: getattr(SNAPSHOT, field) + 1}))
            == "exhausted"
        )


@pytest.mark.parametrize("tier", ["launch", "grow"])
@pytest.mark.parametrize(
    ("period", "model", "cap"), [(PRIMARY, LUNA, 800_000), (SECONDARY, MINI, 8_000_000)]
)
def test_independent_shared_pools(tier, period, model, cap):
    snapshot = funding.IncentiveSnapshot(period, tier, NOW, cap - 1_000, 0, 0)
    assert denial(period=period, model=model, snapshot=snapshot) == "no_guarantee"
    assert (
        denial(period=period, model=model, snapshot=snapshot, output_cap=101)
        == "exhausted"
    )
    assert (
        denial(period=period, model=model, snapshot=replace(snapshot, tier="build"))
        == "exhausted"
    )


@pytest.mark.parametrize(
    "model",
    [
        "gpt-6.1-terra",
        "gpt-6.2-sol",
        "gpt-6.3-astra",
        LUNA + "-snapshot",
        "gpt-4o-mini",
    ],
)
def test_historical_receipts_and_aliases_do_not_establish_eligibility(model):
    assert denial(model=model) == "model"


def test_utc_date_and_rollover():
    assert denial(now=NOW.replace(tzinfo=None)) == "period"
    assert denial(period=SECONDARY) == "period"
    assert denial(model=MINI, period=SECONDARY) == "unverified"
    assert denial(model=MINI, now=NOW.replace(year=2027, month=1, day=14)) == "model"
    near_midnight = NOW.replace(hour=23, minute=59)
    assert (
        denial(now=near_midnight, snapshot=replace(SNAPSHOT, observed=near_midnight))
        == "stale"
    )
    midnight = near_midnight + timedelta(minutes=1)
    assert denial(now=midnight) == "period"
    tomorrow = "incentive:primary:2026-12-29"
    assert (
        denial(
            period=tomorrow,
            now=midnight,
            snapshot=replace(SNAPSHOT, period=tomorrow, observed=near_midnight),
        )
        == "stale"
    )
    assert denial(now=NOW.astimezone(timezone(timedelta(hours=13)))) == "no_guarantee"


@pytest.mark.parametrize("field", ["consumed", "outstanding", "external_hold"])
@pytest.mark.parametrize("invalid", [True, -1, 0.5, None])
def test_unverified_exposure_is_never_zero(field, invalid):
    assert denial(snapshot=replace(SNAPSHOT, **{field: invalid})) == "unverified"


def test_deny_unknown_or_stale_evidence():
    assert denial(snapshot=None) == "unverified"
    assert denial(snapshot=replace(SNAPSHOT, tier="unknown")) == "unverified"
    assert denial(now=NOW + timedelta(seconds=301)) == "stale"
    assert denial(now=NOW - timedelta(seconds=1)) == "stale"
    for invalid in [True, -1, 0, None, 1.5]:
        assert denial(input_bound=invalid) == "bound"
        assert denial(output_cap=invalid) == "bound"
    assert denial(output_cap=4097) == "bound"


@pytest.fixture
def audit(monkeypatch):
    monkeypatch.setenv(KEY, PRIMARY)
    events = []
    monkeypatch.setattr(funding.meter, "sink", events.append)
    monkeypatch.setattr(funding.ledger, "reserve", AsyncMock(return_value=True))
    monkeypatch.setattr(funding.ledger, "transition", AsyncMock(return_value=True))
    yield events
    funding.ledger.reserve.assert_not_awaited()
    funding.ledger.transition.assert_not_awaited()
    assert events
    assert all(e.kind == "budget" and e.outcome == "denied" for e in events)


@pytest.mark.parametrize("model", [LUNA, "gpt-6.2-sol", "gpt-6.3-astra"])
@pytest.mark.parametrize("case", ["discord", "tool", "media", "text"])
async def test_real_adapter_never_attempts_even_with_zero_outstanding_holds(
    audit, model, case
):
    context = AIRequestContext(AITask.GENERAL_NL_ANSWER, AIScope.USER)
    req = AIRequest(context, "system", {"text": "fixture"})
    if case == "discord":
        req = replace(
            req,
            context=replace(
                context, guild_id=1, actor_id=2, correlation_id="synthetic"
            ),
        )
    elif case == "tool":
        req = replace(req, tools=(AIToolSpec("lookup", "lookup", {"type": "object"}),))
    elif case == "media":
        req = replace(req, images=(AIImage(b"fixture", "label"),))
    sdk = MagicMock()
    sdk.with_options.return_value = sdk
    sdk.responses.create = AsyncMock()
    sdk.chat.completions.create = AsyncMock()
    with pytest.raises(ModelPolicyError, match="funding_unavailable"):
        await OpenAIProvider(client=sdk).execute(req, model=model)
    sdk.responses.create.assert_not_awaited()
    sdk.chat.completions.create.assert_not_awaited()
    assert len(audit) == 1
    assert audit[0].feature.startswith("ai.text.incentive.")
    if case == "discord":
        assert audit[0].feature.endswith(".private")
    elif case != "text":
        assert audit[0].feature.endswith(".unsupported")


async def test_concurrent_retries_and_config_changes_cannot_cross_to_promotional_money(
    audit, monkeypatch
):
    request = AIRequest(
        AIRequestContext(AITask.GENERAL_NL_ANSWER, AIScope.USER), "s", {}
    )
    assert funding.incentive_selected() and funding.enabled()
    billing = funding.TextBilling(request, "openai")
    create = AsyncMock()

    async def blocked(hop):
        with pytest.raises(ModelPolicyError, match="funding_unavailable"):
            async with billing.observed_submission(hop, create, {"model": LUNA}):
                pytest.fail("incentive dispatch")

    await asyncio.gather(blocked(0), blocked(0), blocked(1))
    monkeypatch.setenv(KEY, str(uuid4()))
    assert funding.enabled() and not funding.incentive_selected()
    await blocked(2)
    monkeypatch.delenv(KEY)
    monkeypatch.delenv("AI_ANTHROPIC_FUNDING_PERIOD", raising=False)
    billing = funding.TextBilling(request, "openai")
    monkeypatch.setenv(KEY, "incentive:malformed")
    await blocked(3)
    assert len(audit) == 5
    create.assert_not_awaited()


async def test_switch_during_submission_marks_existing_hold_uncertain(monkeypatch):
    monkeypatch.setenv(KEY, str(uuid4()))
    request = AIRequest(
        AIRequestContext(
            AITask.GENERAL_NL_ANSWER,
            AIScope.USER,
            guild_id=1,
            actor_id=2,
            correlation_id="synthetic",
        ),
        "s",
        {},
    )
    billing = funding.TextBilling(request, "openai")
    create = AsyncMock()
    states = []

    async def transition(attempt, state):
        assert attempt.source == "openai_promo"
        states.append(state)
        if state == "submitted":
            monkeypatch.setenv(KEY, PRIMARY)
        return True

    monkeypatch.setattr(funding.ledger, "reserve", AsyncMock(return_value=True))
    monkeypatch.setattr(funding.ledger, "transition", transition)
    with pytest.raises(ModelPolicyError, match="funding_unresolved"):
        async with billing.observed_submission(
            0, create, {"model": LUNA, "max_completion_tokens": 100}
        ):
            pytest.fail("incentive dispatch")
    assert states == ["submitted", "uncertain"]
    create.assert_not_awaited()
