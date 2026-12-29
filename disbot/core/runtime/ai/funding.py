"""Opt-in production funding at the last boundary before each text SDK call."""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from core.runtime import usage as meter
from core.runtime.ai.contracts import AIRequest
from core.runtime.ai.pricing import VERSION, Units, quote, text_ceiling
from core.runtime.ai.routing import ModelPolicyError, retired
from utils.db import ai_funding as ledger

_SOURCES = {"openai": "openai_promo", "anthropic": "anthropic"}
logger = logging.getLogger("bot.runtime.ai.funding")


def _periods() -> dict[str, str | None]:
    # Explicit optional reads keep the operator inventory accurate. A blank
    # value differs from an absent key and still arms the funding gate.
    return {
        "openai": os.getenv("AI_OPENAI_FUNDING_PERIOD", None),
        "anthropic": os.getenv("AI_ANTHROPIC_FUNDING_PERIOD", None),
    }


def _gated(selection: dict[str, str | None]) -> bool:
    """Even a blank or partial configuration gates BOTH providers."""
    return any(value is not None for value in selection.values())


def enabled() -> bool:
    return _gated(_periods())


def incentive_selected() -> bool:
    """Distinguish a daily token pool from a promotional credit UUID."""
    value = _periods()["openai"] or ""
    return value.strip().lower().startswith("incentive:")


# Reviewed subset of the two published pools, 28 December 2026.
# https://help.openai.com/en/articles/10306912
# Never inherit eligibility from a model family, price, or previous free receipt.
_INCENTIVE_POOLS = {
    "gpt-6-luna": "primary",
    "gpt-4o-mini-2024-07-18": "secondary",
}
_DAILY_LIMITS = {
    "build": {"primary": 250_000, "secondary": 2_500_000},
    "launch": {"primary": 1_000_000, "secondary": 10_000_000},
    "grow": {"primary": 1_000_000, "secondary": 10_000_000},
}


@dataclass(frozen=True)
class IncentiveSnapshot:
    """Offline organization-wide evidence. Never a dispatch permit.

    All values are tokens, never dollars. Consumed includes all projects and
    models in this pool. Outstanding holds and unobserved external traffic
    must be disjoint from it. Unknown exposure must not be estimated as zero.
    """

    period: str
    tier: str
    observed: datetime
    consumed: int
    outstanding: int
    external_hold: int


def incentive_denial(
    period: str,
    model: str,
    *,
    now: datetime,
    snapshot: IncentiveSnapshot | None = None,
    input_bound: int | None = None,
    output_cap: int | None = None,
) -> str:
    """Explain a blocked hop. Even a fresh snapshot cannot reserve at OpenAI.

    Count every input token (including cache reads and writes) and the entire
    generation cap (including reasoning once). Crossing bills the whole request.
    Only synthetic, text-only estimates belong here, without tools or media.
    """
    if now.utcoffset() is None:
        return "period"
    utc = now.astimezone(timezone.utc)
    pool = _INCENTIVE_POOLS.get(model)
    if pool is None or retired("openai", model, utc.date()):
        return "model"
    if period != f"incentive:{pool}:{utc.date().isoformat()}":
        return "period"
    if snapshot is None or snapshot.period != period:
        return "unverified"
    if (
        snapshot.observed.utcoffset() is None
        or snapshot.observed.astimezone(timezone.utc).date() != utc.date()
        or not timedelta(0) <= utc - snapshot.observed <= timedelta(minutes=5)
        or (utc + timedelta(minutes=1)).date() != utc.date()
    ):
        return "stale"
    limit = _DAILY_LIMITS.get(snapshot.tier, {}).get(pool)
    if limit is None or any(
        type(n) is not int or n < 0
        for n in (snapshot.consumed, snapshot.outstanding, snapshot.external_hold)
    ):
        return "unverified"
    if (
        type(input_bound) is not int
        or input_bound <= 0
        or type(output_cap) is not int
        or not 1 <= output_cap <= 4096
    ):
        return "bound"
    # Same 20% reserve as the monetary ledger. Do not mix units in its tables.
    room = ledger.available(
        limit, limit - snapshot.consumed, snapshot.external_hold, snapshot.outstanding
    )
    if input_bound + output_cap > room:
        return "exhausted"
    # No atomic provider-side reservation, shared-project isolation or free-only
    # contract. A local estimate must never authorize the crossing request.
    return "no_guarantee"


def _check_writes(details: object, default: str, total: int) -> None:
    """Optional breakdowns must agree with the default-lifetime charge."""
    if details is None:
        return
    if not isinstance(details, dict) or default not in details:
        raise ValueError("unverified cache lifetime")
    for bucket, tokens in details.items():
        if type(tokens) is not int or tokens != (total if bucket == default else 0):
            raise ValueError("unverified cache lifetime")


def usage_units(provider: str, usage: dict[str, Any]) -> Units:
    """Require disjoint cache counts. Never settle missing quantities as zero."""
    if provider not in _SOURCES:
        raise ValueError("unverified provider")
    if provider == "anthropic":
        if usage.get("inference_geo") not in {None, "global"}:
            raise ValueError("unverified inference region")
        _check_writes(
            usage.get("cache_creation"),
            "ephemeral_5m_input_tokens",
            usage["cache_creation_input_tokens"],
        )
        if usage.get("service_tier") not in {None, "standard"} or any(
            (usage.get("server_tool_use") or {}).values()
        ):
            raise ValueError("service tier or hosted tool")
        return Units(
            usage["input_tokens"],
            usage["cache_read_input_tokens"],
            usage["cache_creation_input_tokens"],
            usage["output_tokens"],
            (usage.get("output_tokens_details") or {}).get("thinking_tokens") or 0,
        )
    chat = "prompt_tokens" in usage
    key = "prompt_tokens" if chat else "input_tokens"
    out = "completion_tokens" if chat else "output_tokens"
    detail = usage[key + "_details"]
    read, write = detail["cached_tokens"], detail["cache_write_tokens"]
    _check_writes(detail.get("cache_write_tokens_details"), "ttl_30m_tokens", write)
    if any(type(n) is not int for n in (usage[key], usage[out], read, write)):
        raise ValueError("unverified cache")
    if "total_tokens" in usage and (
        type(usage["total_tokens"]) is not int
        or usage["total_tokens"] != usage[key] + usage[out]
    ):
        raise ValueError("inconsistent usage")
    if detail.get("audio_tokens") or (usage.get(out + "_details") or {}).get(
        "audio_tokens"
    ):
        raise ValueError("unpriced audio")
    return Units(
        usage[key] - read - write,
        read,
        write,
        usage[out],
        (usage.get(out + "_details") or {}).get("reasoning_tokens") or 0,
    )


def model_matches(model: str, reported: object) -> bool:
    """Allow only exact IDs and known snapshots behind configured aliases."""
    snapshots = {
        "claude-haiku-4-5": "claude-haiku-4-5-20251001",
        "gpt-4o-mini": "gpt-4o-mini-2024-07-18",
    }
    return isinstance(reported, str) and reported in (model, snapshots.get(model))


def _charge(response: Any, provider: str, model: str, cap: int) -> int:
    if not model_matches(model, response.model):
        raise ValueError("identity mismatch")
    if provider == "openai" and getattr(response, "service_tier", None) not in {
        None,
        "default",
    }:
        raise ValueError("unverified tier")
    units = usage_units(provider, response.usage.model_dump())
    cost = quote(provider, model, units)
    if (
        cost is None
        or units.output > cap
        or units.fresh + units.read + units.write == 0
    ):
        raise ValueError("unverified usage")
    return cost


class TextBilling:
    """One task, a distinct immutable reservation per network submission."""

    def __init__(self, request: AIRequest, provider: str) -> None:
        self._selection = _periods()
        self.active = _gated(self._selection)
        self.provider = provider
        self.feature = "text." + request.context.task.value
        self.period: UUID | None = None
        self._incentive = provider == "openai" and incentive_selected()
        if self._incentive:
            # Never bind an incentive selector to a monetary ledger entry.
            self._private = any(
                item is not None
                for item in (
                    request.context.guild_id,
                    request.context.actor_id,
                    request.context.channel_id,
                )
            )
            self._unsupported = bool(request.images or request.tools)
            return
        if not self.active:
            return
        if request.images:
            raise ModelPolicyError("media_price_unverified")
        try:
            self.period = UUID(self._selection[provider] or "")
        except (KeyError, ValueError):
            raise ModelPolicyError("funding_unconfigured") from None
        context = request.context
        if (
            not context.correlation_id
            or not context.correlation_id.strip()
            or any(
                type(i) is not int or i <= 0
                for i in (context.actor_id, context.guild_id)
            )
        ):
            raise ModelPolicyError("funding_unavailable")
        # A retried event must not acquire a new charge identity if routing changes.
        self.task = uuid5(NAMESPACE_URL, f"superbot/event/{context.correlation_id}")
        self.actor_key = uuid5(self.period, f"actor/{context.actor_id}")
        self.guild_key = uuid5(self.period, f"guild/{context.guild_id}")

    async def _reserve(
        self, hop: int, args: dict[str, Any]
    ) -> tuple[ledger.Attempt, int]:
        cap = args.get(
            "max_tokens",
            args.get("max_output_tokens", args.get("max_completion_tokens")),
        )
        if self.period is None or type(cap) is not int:
            raise ModelPolicyError("funding_missing_cap")
        if args.get("inference_geo") not in {None, "global"}:
            raise ModelPolicyError("funding_unverified_region")
        if args.get("prompt_cache_options") or args.get("prompt_cache_retention"):
            raise ModelPolicyError("funding_unverified_cache")
        if any(
            t.get("type") not in {None, "function", "custom"}
            for t in args.get("tools", ())
        ):
            raise ModelPolicyError("funding_hosted_tool")
        args["service_tier"] = (
            "default" if self.provider == "openai" else "standard_only"
        )
        attempt = ledger.Attempt(
            self.period,
            self.task,
            uuid5(self.task, f"submission/{hop}"),
            VERSION,
            text_ceiling(self.provider, args["model"], cap),
            _SOURCES[self.provider],
            self.actor_key,
            self.guild_key,
        )
        if not await ledger.reserve(attempt):
            raise ModelPolicyError("funding_denied")
        if not await ledger.transition(attempt, "submitted"):
            await ledger.transition(attempt, "released")
            raise ModelPolicyError("funding_submit_denied")
        return attempt, cap

    @asynccontextmanager
    async def observed_submission(
        self,
        hop: int,
        create: Callable[..., Awaitable[Any]],
        args: dict[str, Any],
    ) -> AsyncIterator[tuple[Any, meter.Observation]]:
        """Only actual SDK calls count as provider attempts. Settle before parsing."""
        # Recheck on continuations, including a change from monetary to token
        # funding after the first hop. A previous token-only route stays closed.
        if self.provider == "openai" and (self._incentive or incentive_selected()):
            reason = "changed"
            if self._incentive:
                if self._private:
                    reason = "private"
                elif self._unsupported or args.get("tools") or hop:
                    reason = "unsupported"
                else:
                    reason = incentive_denial(
                        _periods()["openai"] or "",
                        args["model"],
                        now=datetime.now(timezone.utc),
                    )
            meter.record("budget", f"ai.text.incentive.{reason}", "denied")
            raise ModelPolicyError("funding_unavailable")
        # Each continuation must still be authorized by its original grant.
        # This includes an initially ungated call when funding is enabled mid-loop.
        if self._selection != _periods():
            meter.record("budget", "ai.text.reserve", "denied")
            raise ModelPolicyError("funding_unavailable")
        if retired(self.provider, args["model"]):
            raise ModelPolicyError("model_retired")
        pending = None
        if self.active:
            try:
                pending, cap = await self._reserve(hop, args)
            except Exception:
                meter.record("budget", "ai.text.reserve", "denied")
                logger.warning("ai funding denied provider=%s", self.provider)
                raise ModelPolicyError("funding_unavailable") from None
        try:
            # A monetary hold may have yielded to a configuration change while
            # waiting for the database. Keep a submitted hold for review even
            # when the last check stops dispatch. Never turn it back into cash.
            if (
                pending is not None
                and self.provider == "openai"
                and incentive_selected()
            ):
                meter.record("budget", "ai.text.incentive.changed", "denied")
                raise ModelPolicyError("funding_unresolved")
            # Reservation may cross midnight or yield to a period rotation.
            # A submitted hold stays unavailable until reconciled.
            if pending is not None and (
                self._selection != _periods() or retired(self.provider, args["model"])
            ):
                raise ModelPolicyError("funding_unresolved")
            # Let the meter see original SDK errors, including 429 and timeout,
            # before converting funded failures to a terminal policy denial.
            with meter.observe(
                "provider",
                self.feature,
                provider="openai" if self.provider == "openai" else "anthropic",
                model=args["model"],
            ) as observed:
                response = await create(**args)
                if pending is not None:
                    cost = _charge(response, self.provider, args["model"], cap)
                    if not await ledger.transition(pending, "settled", cost):
                        raise ModelPolicyError("funding_reconciliation")
                    overrun = cost > pending.bound
                    pending = None
                    if overrun:
                        # The ledger has recorded the full debit and paused.
                        meter.record("budget", "ai.text.reconcile", "error")
                        logger.error("ai funding overrun provider=%s", self.provider)
                        raise ModelPolicyError("funding_unresolved")
                    meter.record("budget", "ai.text.settled")
                yield response, observed
        except (Exception, asyncio.CancelledError) as exc:
            if pending is None:
                # A parser error after settlement cannot undo a known debit.
                raise
            try:
                await ledger.transition(pending, "uncertain")
            except Exception:
                # The submitted hold survives a failed write or interruption.
                logger.error(
                    "ai funding reconciliation failed provider=%s", self.provider
                )
            meter.record("budget", "ai.text.reconcile", "error")
            logger.warning("ai funding unresolved provider=%s", self.provider)
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise ModelPolicyError("funding_unresolved") from None
