"""Opt-in production funding at the last boundary before each text SDK call."""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from core.runtime import usage as meter
from core.runtime.ai.contracts import AIRequest
from core.runtime.ai.pricing import VERSION, Units, quote, text_ceiling
from core.runtime.ai.routing import ModelPolicyError
from utils.db import ai_funding as ledger

_PERIODS = {
    "openai": "AI_OPENAI_FUNDING_PERIOD",
    "anthropic": "AI_ANTHROPIC_FUNDING_PERIOD",
}
_SOURCES = {"openai": "openai_promo", "anthropic": "anthropic"}
logger = logging.getLogger("bot.runtime.ai.funding")


def enabled() -> bool:
    """Even a blank or partial configuration gates BOTH providers."""
    return any(key in os.environ for key in _PERIODS.values())


def _units(provider: str, usage: dict[str, Any]) -> Units:
    """Require disjoint cache counts. Never settle missing quantities as zero."""
    if provider == "anthropic":
        if (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens"):
            raise ValueError("long cache")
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
    if any(type(n) is not int for n in (usage[key], usage[out], read, write)) or (
        detail.get("cache_write_tokens_details") or {}
    ).get("ttl_12h_tokens"):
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
    units = _units(provider, response.usage.model_dump())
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
        self.active = enabled()
        self.provider = provider
        self.period: UUID | None = None
        if not self.active:
            return
        if request.images:
            raise ModelPolicyError("media_price_unverified")
        try:
            self.period = UUID(os.environ[_PERIODS[provider]])
        except (KeyError, ValueError):
            raise ModelPolicyError("funding_unconfigured") from None
        context = request.context
        self.task = uuid5(
            NAMESPACE_URL,
            f"superbot/{context.task.value}/{context.correlation_id or uuid4()}",
        )

    async def _reserve(
        self, hop: int, args: dict[str, Any]
    ) -> tuple[ledger.Attempt, int]:
        cap = args.get(
            "max_tokens",
            args.get("max_output_tokens", args.get("max_completion_tokens")),
        )
        if self.period is None or type(cap) is not int:
            raise ModelPolicyError("funding_missing_cap")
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
        )
        if not await ledger.reserve(attempt):
            raise ModelPolicyError("funding_denied")
        if not await ledger.transition(attempt, "submitted"):
            await ledger.transition(attempt, "released")
            raise ModelPolicyError("funding_submit_denied")
        return attempt, cap

    async def submit(
        self,
        hop: int,
        create: Callable[..., Awaitable[Any]],
        args: dict[str, Any],
    ) -> Any:
        """Charge before parsing or dispatching tools, including refusals."""
        if not self.active:
            return await create(**args)
        try:
            attempt, cap = await self._reserve(hop, args)
        except Exception:
            meter.record("budget", "ai.text.reserve", "denied")
            logger.warning("ai funding denied provider=%s", self.provider)
            raise ModelPolicyError("funding_unavailable") from None
        try:
            response = await create(**args)
            cost = _charge(response, self.provider, args["model"], cap)
            if (
                not await ledger.transition(attempt, "settled", cost)
                or cost > attempt.bound
            ):
                raise ModelPolicyError("funding_reconciliation")
        except (Exception, asyncio.CancelledError) as exc:
            # A failed write still leaves the entire submitted hold in PostgreSQL.
            try:
                await ledger.transition(attempt, "uncertain")
            except Exception:
                logger.error(
                    "ai funding reconciliation failed provider=%s", self.provider
                )
            meter.record("budget", "ai.text.reconcile", "error")
            logger.warning("ai funding unresolved provider=%s", self.provider)
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise ModelPolicyError("funding_unresolved") from None
        meter.record("budget", "ai.text.settled")
        return response
