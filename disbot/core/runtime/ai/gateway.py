"""AI gateway — the single chokepoint for provider calls.

Responsibilities (in pipeline order):

1. Feature-flag check (:mod:`feature_flags`) — return degraded
   without invoking a provider when AI is disabled or the task is
   gated off.
2. Safety prechecks (:mod:`safety`) — empty prompt / oversized
   payload → degraded.
3. Redaction (:mod:`redaction`) — scrub the payload before any
   external call.
4. Routing (:mod:`routing`) — task → provider, model, timeout.
5. Provider call wrapped in ``asyncio.wait_for`` for the timeout.
6. Metrics observation (counters + histogram).
7. Parse text into :class:`AIResponse` (JSON parse when
   ``AIResponseMode.JSON``).
8. On any exception or timeout: convert to degraded
   :class:`AIResponse` (never raises to caller).

The gateway is the only place a cog or service should ask "talk to
an AI provider". Consumers import via ``services.ai_gateway`` (the
service-layer shim) — never directly from this module — so the
dependency direction stays cogs → services → core/runtime.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

from core.runtime import usage
from core.runtime.ai import funding, image_fights, image_people, redaction
from core.runtime.ai.contracts import (
    AIRequest,
    AIResponse,
    AIResponseMode,
    AIScope,
    AITask,
)
from core.runtime.ai.diagnostics import DiagnosticsCollector, get_default_collector
from core.runtime.ai.feature_flags import ai_tools_enabled, task_enabled
from core.runtime.ai.image_contracts import (
    AdventureImageRequest,
    ImageRequest,
    ImageResult,
)
from core.runtime.ai.image_gateway import ImageGateway
from core.runtime.ai.providers import (
    AnthropicProvider,
    DeterministicFallbackError,
    DeterministicProvider,
    OpenAIProvider,
    Provider,
    ProviderUnavailableError,
)
from core.runtime.ai.providers.base import ToolDispatch, ToolHandler
from core.runtime.ai.providers.openai_moderation import (
    default_provider as default_moderator,
)
from core.runtime.ai.routing import (
    ModelPolicyError,
    RoutingTarget,
    cross_provider_allowed,
    default_model_for,
    intelligence_rollout,
    model_matches_provider,
    resolve,
    retired,
    select_level,
    task_pinned,
)
from core.runtime.ai.safety import precheck
from services import metrics
from utils.db import ai as ai_db

_FUNDING_STOPS = frozenset(
    {
        "funding_unconfigured",
        "funding_unavailable",
        "funding_unresolved",
        "media_price_unverified",
    }
)
_TERMINAL_STOPS = _FUNDING_STOPS | {"model_retired", "model_policy"}

logger = logging.getLogger("bot.runtime.ai.gateway")


def _classifier_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """A later field must never overwrite an earlier safety flag."""
    data = dict(pairs)
    if len(data) != len(pairs):
        raise json.JSONDecodeError("duplicate classifier field", "", 0)
    return data


def _redact_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Redact secrets from every string value in ``payload``."""
    result = redaction.redact_payload(payload)
    return result.value if isinstance(result.value, dict) else dict(result.value)


def _redact_string(value: str) -> str:
    """Run redaction on a plain string and return the scrubbed value."""
    return redaction.redact_text(value).value


def _degraded_response(
    request: AIRequest,
    *,
    provider_name: str,
    reason: str,
    latency_ms: float | None = None,
) -> AIResponse:
    return AIResponse(
        task=request.context.task,
        provider=provider_name,
        model="",
        text=None,
        data=None,
        suggestions=(),
        latency_ms=latency_ms,
        degraded=True,
        fallback_reason=reason,
    )


# Why a request was refused because this server has AI switched off.
GUILD_AI_OFF = "guild_ai_off"
_VISION_DENIALS = {GUILD_AI_OFF, "vision:disabled", "vision:policy_unavailable"}


async def _vision_denial(request: AIRequest) -> str | None:
    """Recheck permission immediately before visual dispatch."""
    guild_id = request.context.guild_id
    if not request.images or guild_id is None:  # Synthetic evals have no guild.
        return None
    try:
        policy = await ai_db.get_guild_policy(guild_id)
    except Exception:  # noqa: BLE001 - never send pixels without positive consent
        logger.warning("ai gateway: vision policy unavailable")
        return "vision:policy_unavailable"
    if not policy or policy.get("enabled") is not True:
        return GUILD_AI_OFF
    return None if policy.get("see_images") is True else "vision:disabled"


def _provider_failure(request: AIRequest, exc: Exception) -> str:
    """Never expose provider bodies. Only recognized image errors permit text retry."""
    if request.context.task == AITask.SETUP_SUGGEST:
        return "setup provider unavailable"
    if isinstance(exc, ProviderUnavailableError) and str(exc) in {
        "model_retired",
        "images_unsupported",
    }:
        return str(exc)
    unavailable = isinstance(
        exc, (DeterministicFallbackError, ProviderUnavailableError)
    )
    if not request.images:
        return (
            "provider_unavailable"
            if unavailable
            else f"provider_error:{type(exc).__name__}"
        )
    status = getattr(exc, "status_code", None)
    if unavailable or status in (401, 402, 403, 429):
        return "vision:provider_unavailable"
    if status in (413, 415):
        return "vision:provider_rejected"
    if status in (400, 422):
        code = getattr(exc, "code", None)
        if code in ("unsupported_image", "image_input_not_supported"):
            return "vision:provider_incompatible"
        if code == "invalid_image":
            return "vision:provider_rejected"
    return "vision:provider_error"


async def _guild_ai_is_off(guild_id: int) -> bool:
    """True when this server has not switched AI on (``ai_guild_policy.enabled``).

    The one switch every AI caller shares, read here so a caller cannot forget it.
    A server without a row never switched it on. A failed read counts as off: not
    knowing is no reason to send a server's text to a provider.
    """
    try:
        policy = await ai_db.get_guild_policy(guild_id)
    except Exception:  # noqa: BLE001 — execute() must never raise
        logger.warning("ai gateway: could not read the AI switch")
        return True
    return not (policy or {}).get("enabled")


async def _overlay_guild_policy(
    target: RoutingTarget,
    guild_id: int,
    task: AITask,
    *,
    require_enabled: bool = False,
) -> RoutingTarget | None:
    """Apply per-guild provider/model overrides from ``ai_guild_policy``.

    Resolution precedence:

    1. Typed ``ai_guild_policy.default_provider`` / ``default_model``
       (when non-empty).
    2. Env / task routing target from :func:`resolve` (the input).
    3. Hardcoded :data:`routing._DEFAULT_MODELS` (already baked into
       ``target.model`` by the resolver).

    Live dispatch requires the routing read to confirm the switch is still on.
    Return None on revocation, missing row or read failure. Only a standalone
    projection without require_enabled may keep the original target.
    Failure must never raise — the gateway contract requires that
    ``execute`` cannot raise to callers.
    """
    try:
        policy = await ai_db.get_guild_policy(guild_id)
    except Exception:  # noqa: BLE001 — gateway must not raise
        if require_enabled:
            logger.warning("ai gateway: routing policy unavailable")
            return None
        logger.warning(
            "ai gateway: ai_guild_policy read failed for guild_id=%s; "
            "keeping env / default routing",
            guild_id,
            exc_info=True,
        )
        return target
    if require_enabled and (policy or {}).get("enabled") is not True:
        return None
    if not policy:
        return target

    provider = (policy.get("default_provider") or "").strip().lower()
    model = (policy.get("default_model") or "").strip()
    if not provider and not model:
        return target
    resolved_provider = provider or target.provider
    if model:
        resolved_model = model
    elif provider and provider != target.provider:
        # Provider overridden without an explicit model — pick that
        # provider's default for the task so an OpenAI model string never
        # reaches Anthropic (or vice versa).
        resolved_model = default_model_for(resolved_provider, task)
    else:
        resolved_model = target.model
    # Keep explicit pins intact. Dispatch rejects incompatible families without
    # sending the request to a substitute model or exposing the value in logs.
    return RoutingTarget(
        provider=resolved_provider,
        model=resolved_model,
        timeout_seconds=target.timeout_seconds,
    )


class AIGateway:
    """Provider-neutral entry point for AI requests."""

    def __init__(
        self,
        *,
        providers: dict[str, Provider] | None = None,
        collector: DiagnosticsCollector | None = None,
    ) -> None:
        self._providers: dict[str, Provider] = providers or {
            "openai": OpenAIProvider(),
            "anthropic": AnthropicProvider(),
            "deterministic": DeterministicProvider(),
        }
        self._collector = collector or get_default_collector()
        self._image_gateway = ImageGateway(
            self.is_make_believe_fight, self.is_invented_character
        )

    async def execute_image(self, request: ImageRequest) -> ImageResult:
        """Route binary media through the same provider gateway entry point."""
        return await self._image_gateway.execute(request)

    async def execute_adventure_image(
        self, request: AdventureImageRequest
    ) -> ImageResult:
        """Trusted Adventure event ingress, using the same binary-media pipeline."""
        return await self._image_gateway.execute_adventure(request)

    async def is_make_believe_fight(self, description: str, guild_id: int) -> bool:
        """Whether a description is a fantasy fight; no answer is no."""
        provider = self._providers.get(image_fights.PROVIDER)
        if provider is None or not task_enabled(AITask.IMAGE_FIGHT_CHECK):
            return False
        answer = await self.execute(
            image_fights.question(description, guild_id),
            provider_override=provider,
            model_override=image_fights.MODEL,
        )
        return image_fights.is_yes(answer)

    async def is_invented_character(self, description: str, guild_id: int) -> bool:
        """Whether a portrait is of a clearly made-up character; no answer is no."""
        if image_people.is_plainly_self(description):
            return False
        provider = self._providers.get(image_people.PROVIDER)
        if provider is None or not task_enabled(AITask.PORTRAIT_CHECK):
            return False
        answer = await self.execute(
            image_people.question(description, guild_id),
            provider_override=provider,
            model_override=image_people.MODEL,
        )
        return image_people.is_yes(answer)

    async def story_text_allowed(self, text: str) -> bool:
        """Whether text an AI wrote for an adventure may be shown; no answer is no."""
        try:
            return await asyncio.wait_for(default_moderator().story_allowed(text), 5)
        except Exception as exc:  # noqa: BLE001 — unchecked text is not shown
            logger.warning("story text not checked: %s", type(exc).__name__)
            return False

    def get_provider(self, name: str) -> Provider | None:
        return self._providers.get(name)

    def register_provider(self, provider: Provider) -> None:
        """Install or replace a provider by ``provider.name``."""
        self._providers[provider.name] = provider

    async def execute(
        self,
        request: AIRequest,
        *,
        provider_override: Provider | None = None,
        tool_handlers: Mapping[str, ToolHandler] | None = None,
        model_override: str | None = None,
        setup_consent: Callable[[AIRequest], bool] | None = None,
    ) -> AIResponse:
        """Run a request through the pipeline; never raises.

        When ``tool_handlers`` is supplied, ``request.tools`` is
        non-empty, and ``feature_flags.ai_tools_enabled()`` is true, the
        gateway hands the provider a redaction-wrapped dispatch callback
        so the model can call those read-only tools. Tool outputs are
        redacted before they re-enter the model context, and tool faults
        are returned to the model as a JSON error string (the gateway's
        never-raise contract still holds).

        ``model_override`` forces a specific model for this call,
        independent of routing — used to pair a forced ``provider_override``
        with a model that provider actually serves (evals, A/B, fallback
        escalation). Defaults to the routed model.
        """
        ctx = request.context
        scope = usage.child(ctx.guild_id, "member" if ctx.actor_id else "unknown")
        with usage.bind(scope), usage.observe("task", ctx.task.value) as observed:
            target = resolve(request.context.task)
            pinned = task_pinned(ctx.task)
            rollout = (
                intelligence_rollout(ctx.guild_id)
                if ctx.actor_id
                and request.workload != "dedicated"
                and ctx.scope == AIScope.USER
                and not request.images
                and not provider_override
                and not model_override
                else "off"
            )
            setup = ctx.task in (AITask.SETUP_SUGGEST, AITask.SETUP_EXPLAIN)
            if (
                setup or provider_override is None
            ) and request.context.guild_id is not None:
                if await _guild_ai_is_off(request.context.guild_id):
                    observed.outcome = "denied"
                    return _degraded_response(
                        request,
                        provider_name=target.provider,
                        reason=GUILD_AI_OFF,
                    )
                routed = await _overlay_guild_policy(
                    target,
                    request.context.guild_id,
                    request.context.task,
                    require_enabled=True,
                )
                if routed is None:
                    observed.outcome = "denied"
                    return _degraded_response(
                        request,
                        provider_name=target.provider,
                        reason=GUILD_AI_OFF,
                    )
                pinned = pinned or routed is not target
                if rollout != "off":
                    from services.ai_intelligence import resolve_mode

                    mode = await resolve_mode(
                        ctx.guild_id, ctx.actor_id, request.level_override
                    )
                    decision = select_level(
                        ctx.task,
                        routed,
                        request.workload,
                        mode.level,
                        mode.ceiling,
                        pinned=pinned,
                        allow_cross_provider=cross_provider_allowed(ctx.guild_id),
                        shadow=rollout == "shadow",
                    )
                    usage.record(
                        "stage",
                        f"ai.route.{rollout}.{decision.level}.{decision.reason}",
                    )
                    logger.info(
                        "ai route rollout=%s task=%s level=%s reason=%s preference=%s candidate=%s effective=%s",
                        rollout,
                        ctx.task.value,
                        decision.level,
                        decision.reason,
                        mode.reason,
                        decision.target.model
                        if decision.level != "default"
                        else "unchanged",
                        decision.target.model
                        if rollout == "active" and decision.level != "default"
                        else "standard",
                    )
                    if (
                        rollout == "active"
                        and decision.level != "default"
                        and not funding.enabled()
                    ):
                        observed.outcome = "denied"
                        return _degraded_response(
                            request,
                            provider_name=routed.provider,
                            reason="funding_unconfigured",
                        )
                    if rollout == "active":
                        routed = decision.target
                target = routed
            # No setup route, including an override, may bypass the preview.
            # Consume only after all asynchronous routing/policy reads.
            if setup:
                try:
                    allowed = (
                        ctx.task == AITask.SETUP_SUGGEST
                        and task_enabled(ctx.task)
                        and bool(ctx.guild_id and ctx.actor_id)
                        and not request.tools
                        and not request.images
                        and setup_consent is not None
                        and setup_consent(request) is True
                    )
                except Exception:
                    allowed = False
                if not allowed:
                    observed.outcome = "denied"
                    return _degraded_response(
                        request, provider_name=target.provider, reason="setup_consent"
                    )
            result = await self._execute_text(
                request,
                target,
                provider_override=provider_override,
                tool_handlers=tool_handlers,
                model_override=model_override,
                pinned=pinned,
            )
            if result.degraded:
                reason = result.fallback_reason or ""
                if (
                    reason.startswith("feature_flag:")
                    or reason in _FUNDING_STOPS
                    or reason in _VISION_DENIALS
                ):
                    observed.outcome = "denied"
                elif reason.startswith("timeout:"):
                    observed.outcome = "timeout"
                elif reason.startswith(
                    (
                        "provider_missing:",
                        "provider=",
                        "provider_unavailable",
                        "vision:provider_unavailable",
                    )
                ):
                    observed.outcome = "unavailable"
                else:
                    observed.outcome = "degraded"
            return result

    async def _execute_text(
        self,
        request: AIRequest,
        target: RoutingTarget,
        *,
        pinned: bool,
        provider_override: Provider | None = None,
        tool_handlers: Mapping[str, ToolHandler] | None = None,
        model_override: str | None = None,
    ) -> AIResponse:
        provider_name = provider_override.name if provider_override else target.provider
        effective_model = model_override or target.model

        if provider_override is None and not task_enabled(request.context.task):
            return _degraded_response(
                request,
                provider_name=provider_name,
                reason=f"feature_flag:disabled:{request.context.task.value}",
            )

        safety_reason = precheck(request)
        if safety_reason is not None:
            self._collector.record_failure(
                provider_active=provider_name,
                error_type="SafetyCheck",
                fallback_reason=safety_reason,
            )
            return _degraded_response(
                request,
                provider_name=provider_name,
                reason=safety_reason,
            )

        redacted_payload = _redact_payload(request.payload)
        redacted_system = _redact_string(request.system_prompt)
        # Redact only the two free-text fields; ``replace`` carries every other field
        # (tools, tool_choice, tool_budget, and any field added later) through untouched,
        # so a new AIRequest field can never again be silently dropped at the redaction seam.
        redacted_request = replace(
            request,
            system_prompt=redacted_system,
            payload=redacted_payload,
        )

        provider = provider_override or self._providers.get(target.provider)
        if provider is None:
            reason = f"provider_missing:{target.provider}"
            # Surface this loudly: the usual cause is a typo in an
            # ``AI_ROUTING_*`` / ``AI_DEFAULT_PROVIDER`` env var pointing at
            # an unregistered provider, which otherwise silently degrades
            # every reply with no hint as to why.
            logger.warning(
                "ai gateway: resolved provider %r is not registered "
                "(known: %s); degrading. Check AI_DEFAULT_PROVIDER / "
                "AI_ROUTING_* configuration.",
                target.provider,
                ", ".join(sorted(self._providers)),
            )
            self._collector.record_failure(
                provider_active=target.provider,
                error_type="ProviderMissing",
                fallback_reason=reason,
            )
            return _degraded_response(
                request,
                provider_name=target.provider,
                reason=reason,
            )

        timeout = request.timeout_seconds or target.timeout_seconds
        response = await self._attempt(
            request,
            redacted_request,
            provider=provider,
            model=effective_model,
            timeout=timeout,
            tool_handlers=tool_handlers,
        )

        # Only a typed preflight failure may use an explicitly configured
        # secondary. A timeout or failed SDK call can already have been billed.
        if (
            response.degraded
            and response.fallback_reason == "provider_unavailable"
            and provider_override is None
            and model_override is None
            and not pinned
            and request.context.guild_id is None
            and request.context.channel_id is None
            and request.context.actor_id is None
            and not request.images
            and not request.tools
            and request.context.scope == AIScope.USER
            and request.context.task in (AITask.GENERAL_NL_ANSWER, AITask.HELP_ANSWER)
            and not funding.enabled()
            and intelligence_rollout(request.context.guild_id) != "active"
        ):
            fallback = self._resolve_fallback(target.provider, request.context.task)
            if fallback is not None:
                fb_provider, fb_model = fallback
                fb_response = await self._attempt(
                    request,
                    redacted_request,
                    provider=fb_provider,
                    model=fb_model,
                    timeout=timeout,
                    tool_handlers=tool_handlers,
                )
                # Preserve terminal decisions for callers considering a text-only retry.
                if (
                    not fb_response.degraded
                    or fb_response.fallback_reason in _TERMINAL_STOPS
                ):
                    return fb_response
        return response

    def _resolve_fallback(
        self,
        primary_provider: str,
        task: AITask,
    ) -> tuple[Provider, str] | None:
        """Resolve the configured fallback provider + model, or ``None``.

        Returns ``None`` when no fallback is configured, when it equals the
        primary provider, or when the named provider is not registered.
        """
        from core.runtime.ai.routing import fallback_provider

        name = fallback_provider()
        if not name or name == primary_provider:
            return None
        provider = self._providers.get(name)
        if provider is None:
            logger.warning(
                "ai gateway: AI_FALLBACK_PROVIDER=%r is not a registered "
                "provider; skipping fallback",
                name,
            )
            return None
        return provider, default_model_for(name, task)

    async def _attempt(
        self,
        request: AIRequest,
        redacted_request: AIRequest,
        *,
        provider: Provider,
        model: str,
        timeout: float,
        tool_handlers: Mapping[str, ToolHandler] | None,
    ) -> AIResponse:
        """Run one provider attempt and convert every fault to a degraded
        :class:`AIResponse`. Never raises — this is where the gateway's
        never-raise contract is enforced for a single provider call.
        """
        if not model_matches_provider(provider.name, model):
            return _degraded_response(
                request, provider_name=provider.name, reason="model_policy"
            )
        if retired(provider.name, model):
            return _degraded_response(
                request,
                provider_name=provider.name,
                reason="model_retired",
            )
        if denial := await _vision_denial(request):
            return _degraded_response(
                request, provider_name=provider.name, reason=denial
            )
        self._collector.record_request(provider_active=provider.name)
        dispatch: ToolDispatch | None = None
        if tool_handlers is not None and request.tools and ai_tools_enabled():
            dispatch = self._build_dispatch(
                redacted_request,
                tool_handlers,
                provider.name,
            )
        outcome = "success"
        started = time.perf_counter()
        try:
            # Only pass ``dispatch`` when tools are active so the no-tools
            # path stays identical to a provider with the legacy
            # ``execute(request, *, model)`` signature.
            if dispatch is None:
                provider_call = provider.execute(
                    redacted_request,
                    model=model,
                )
            else:
                provider_call = provider.execute(
                    redacted_request,
                    model=model,
                    dispatch=dispatch,
                )
            raw_text = await asyncio.wait_for(provider_call, timeout=timeout)
        except asyncio.TimeoutError:
            latency_ms = (time.perf_counter() - started) * 1000.0
            outcome = "timeout"
            metrics.ai_request_total.labels(
                task=request.context.task.value,
                outcome=outcome,
            ).inc()
            metrics.ai_request_seconds.labels(
                task=request.context.task.value,
                provider=provider.name,
            ).observe(latency_ms / 1000.0)
            self._collector.record_failure(
                provider_active=provider.name,
                error_type="TimeoutError",
                fallback_reason=f"timeout:{timeout}s",
            )
            return _degraded_response(
                request,
                provider_name=provider.name,
                reason=f"timeout:{timeout}s",
                latency_ms=latency_ms,
            )
        except ModelPolicyError as exc:
            latency_ms = (time.perf_counter() - started) * 1000.0
            metrics.ai_request_total.labels(
                task=request.context.task.value, outcome="error"
            ).inc()
            metrics.ai_request_seconds.labels(
                task=request.context.task.value, provider=provider.name
            ).observe(latency_ms / 1000.0)
            # Expose only bounded reason codes, never arbitrary provider text.
            outcome = str(exc) if str(exc) in _FUNDING_STOPS else "model_policy"
            self._collector.record_failure(
                provider_active=provider.name,
                error_type="ModelPolicyError",
                fallback_reason=outcome,
            )
            return _degraded_response(
                request,
                provider_name=provider.name,
                reason=outcome,
                latency_ms=latency_ms,
            )
        except DeterministicFallbackError as exc:
            latency_ms = (time.perf_counter() - started) * 1000.0
            outcome = "deterministic"
            metrics.ai_request_total.labels(
                task=request.context.task.value,
                outcome=outcome,
            ).inc()
            metrics.ai_request_seconds.labels(
                task=request.context.task.value,
                provider=provider.name,
            ).observe(latency_ms / 1000.0)
            self._collector.record_failure(
                provider_active=provider.name,
                error_type="DeterministicFallbackError",
                fallback_reason=_provider_failure(request, exc),
            )
            return _degraded_response(
                request,
                provider_name=provider.name,
                reason=f"provider={provider.name}",
                latency_ms=latency_ms,
            )
        except ProviderUnavailableError as exc:
            reason = _provider_failure(request, exc)
            latency_ms = (time.perf_counter() - started) * 1000.0
            outcome = "unavailable"
            metrics.ai_request_total.labels(
                task=request.context.task.value,
                outcome=outcome,
            ).inc()
            metrics.ai_request_seconds.labels(
                task=request.context.task.value,
                provider=provider.name,
            ).observe(latency_ms / 1000.0)
            self._collector.record_failure(
                provider_active=provider.name,
                error_type=type(exc).__name__,
                fallback_reason=reason,
            )
            return _degraded_response(
                request,
                provider_name=provider.name,
                reason=reason,
                latency_ms=latency_ms,
            )
        except Exception as exc:  # noqa: BLE001 — provider exception boundary
            latency_ms = (time.perf_counter() - started) * 1000.0
            outcome = "error"
            metrics.ai_request_total.labels(
                task=request.context.task.value,
                outcome=outcome,
            ).inc()
            metrics.ai_request_seconds.labels(
                task=request.context.task.value,
                provider=provider.name,
            ).observe(latency_ms / 1000.0)
            failure = _provider_failure(request, exc)
            logger.error(
                "AI provider %r raised on task %s",
                provider.name,
                request.context.task.value,
                exc_info=False,  # SDK exceptions can echo prompts and request bodies.
            )
            self._collector.record_failure(
                provider_active=provider.name,
                error_type=type(exc).__name__,
                fallback_reason=failure,
            )
            return _degraded_response(
                request,
                provider_name=provider.name,
                reason=failure,
                latency_ms=latency_ms,
            )

        latency_ms = (time.perf_counter() - started) * 1000.0
        metrics.ai_request_total.labels(
            task=request.context.task.value,
            outcome=outcome,
        ).inc()
        metrics.ai_request_seconds.labels(
            task=request.context.task.value,
            provider=provider.name,
        ).observe(latency_ms / 1000.0)

        text: str | None = raw_text
        data: dict[str, Any] | None = None
        degraded = False
        fallback_reason: str | None = None
        if request.mode is AIResponseMode.JSON:
            try:
                if request.context.task in (
                    AITask.IMAGE_FIGHT_CHECK,
                    AITask.PORTRAIT_CHECK,
                ):
                    parsed = json.loads(raw_text, object_pairs_hook=_classifier_object)
                else:
                    parsed = json.loads(raw_text)
            except json.JSONDecodeError as exc:
                degraded = True
                fallback_reason = f"invalid_json:{exc}"
                self._collector.record_failure(
                    provider_active=provider.name,
                    error_type="JSONDecodeError",
                    fallback_reason=fallback_reason,
                )
            else:
                data = parsed if isinstance(parsed, dict) else {"value": parsed}
                self._collector.record_success(provider_active=provider.name)
        else:
            self._collector.record_success(provider_active=provider.name)

        return AIResponse(
            task=request.context.task,
            provider=provider.name,
            model=model,
            text=text,
            data=data,
            suggestions=(),
            latency_ms=latency_ms,
            degraded=degraded,
            fallback_reason=fallback_reason,
        )

    def _build_dispatch(
        self,
        request: AIRequest,
        tool_handlers: Mapping[str, ToolHandler],
        provider_name: str,
    ) -> ToolDispatch:
        """Wrap ``tool_handlers`` in a redaction- and fault-safe dispatch.

        Only tools actually offered on ``request.tools`` are callable (a
        model that names an un-offered tool gets an error back). Each
        result is JSON-encoded and run through redaction before it
        re-enters the model context. Handler exceptions are converted to
        a JSON error string so the tool loop never breaks the gateway's
        never-raise contract.
        """
        offered = {spec.name for spec in request.tools}

        async def dispatch(name: str, arguments: dict[str, Any]) -> str:
            if name not in offered or name not in tool_handlers:
                return json.dumps({"error": "tool_not_available", "tool": name})
            try:
                result = await tool_handlers[name](arguments)
            except Exception as exc:  # noqa: BLE001 — tool faults must not break the loop
                logger.warning(
                    "ai gateway: tool %r failed (%s)",
                    name,
                    type(exc).__name__,
                )
                self._collector.record_failure(
                    provider_active=provider_name,
                    error_type="ToolError",
                    fallback_reason=f"tool:{name}",
                )
                return json.dumps({"error": "tool_failed", "tool": name})
            payload = (
                result if isinstance(result, str) else json.dumps(result, default=str)
            )
            return _redact_string(payload)

        return dispatch


_DEFAULT_GATEWAY: AIGateway | None = None


def get_default_gateway() -> AIGateway:
    """Process-wide singleton gateway. Lazy-initialised."""
    global _DEFAULT_GATEWAY
    if _DEFAULT_GATEWAY is None:
        _DEFAULT_GATEWAY = AIGateway()
    return _DEFAULT_GATEWAY


def reset_default_gateway() -> None:
    """Test seam — drop the singleton so tests start with a fresh gateway."""
    global _DEFAULT_GATEWAY
    _DEFAULT_GATEWAY = None
