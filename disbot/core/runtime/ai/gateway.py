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
from core.runtime.ai import image_fights, image_people, redaction
from core.runtime.ai.content_levels import StoryMode
from core.runtime.ai.contracts import (
    AIRequest,
    AIResponse,
    AIResponseMode,
    AITask,
    VisualSourceChangedError,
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
    default_model_for,
    resolve,
    usable_model,
)
from core.runtime.ai.safety import precheck
from services import metrics
from utils.db import ai as ai_db

logger = logging.getLogger("bot.runtime.ai.gateway")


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


def _model_matches_provider(provider: str, model: str) -> bool:
    """True if ``model`` looks like it belongs to ``provider``'s family.

    A crude prefix check used to catch a stored model that can't work
    with the resolved provider — a stale cross-provider value
    (``gpt-4o-mini`` under ``anthropic``) or a typo'd id (``sonnet-4-6``
    instead of ``claude-sonnet-4-6``). Either 404s at the provider and
    degrades the response.

    Only the two real network providers are constrained; ``deterministic``
    (and any unknown provider) impose no constraint — deterministic
    ignores the model entirely. An empty model is treated as a match;
    "auto-pick" is handled by the caller.
    """
    if not model:
        return True
    if provider == "anthropic":
        return model.startswith("claude")
    if provider == "openai":
        return model.startswith("gpt")
    return True


# Why a request was refused because this server has AI switched off.
GUILD_AI_OFF = "guild_ai_off"
_VISION_DENIALS = {
    GUILD_AI_OFF,
    "vision:disabled",
    "vision:policy_unavailable",
    "vision:source_changed",
}
_VISION_REJECTIONS = {"vision:provider_rejected", "vision:provider_incompatible"}


async def _vision_denial(request: AIRequest) -> str | None:
    """Recheck permission immediately before each provider, including fallback."""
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
    """Never put visual provider bodies, URLs or encoded images in diagnostics."""
    if request.context.task == AITask.SETUP_SUGGEST:
        return "setup provider unavailable"
    if not request.images:
        if isinstance(exc, (DeterministicFallbackError, ProviderUnavailableError)):
            return str(exc)
        return f"{type(exc).__name__}: {exc}"
    status = getattr(exc, "status_code", None)
    if isinstance(
        exc, (DeterministicFallbackError, ProviderUnavailableError)
    ) or status in (
        401,
        402,
        403,
        429,
    ):
        return "vision:provider_unavailable"
    if getattr(exc, "code", None) in ("unsupported_image", "image_input_not_supported"):
        return "vision:provider_incompatible"
    if status in (400, 413, 415, 422):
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
        logger.warning(
            "ai gateway: could not read the AI switch for guild_id=%s",
            guild_id,
            exc_info=True,
        )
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

    Live dispatch requires a fresh enabled row and compatible pins.
    A read-only projection can request the original target on a missing row.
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
    # Provider-aware safety net: a stored model that doesn't belong to the
    # resolved provider's family (stale cross-provider value, or a typo'd
    # id) would 404 at the provider. Deny live dispatch. Non-dispatching
    # previews retain the legacy per-task suggestion.
    if not _model_matches_provider(resolved_provider, resolved_model):
        logger.warning("ai gateway: incompatible provider and model")
        if require_enabled:
            return None
        resolved_model = default_model_for(resolved_provider, task)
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

    async def is_make_believe_fight(
        self, description: str, guild_id: int, *, bold: bool = False
    ) -> bool:
        """Whether a description is a fantasy fight; no answer is no."""
        provider = self._providers.get(image_fights.PROVIDER)
        if provider is None or not task_enabled(AITask.IMAGE_FIGHT_CHECK):
            return False
        answer = await self.execute(
            image_fights.question(description, guild_id, bold=bold),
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

    async def story_text_allowed(
        self, text: str, mode: StoryMode = StoryMode.STANDARD, *, deferred: bool = False
    ) -> bool:
        """Only explicit approval permits display. Deferred callers handle timeouts."""
        try:
            # Deferred, private previews can wait for a cold connection without
            # delaying a public Adventure turn. Never retry a failed check.
            return await asyncio.wait_for(
                default_moderator().story_allowed(text, mode), 12 if deferred else 5
            )
        except Exception as exc:  # noqa: BLE001 — unchecked text is not shown
            logger.warning("story text not checked: %s", type(exc).__name__)
            if deferred and isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
                raise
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
            )
            if result.degraded:
                reason = result.fallback_reason or ""
                if reason.startswith("feature_flag:") or reason in _VISION_DENIALS:
                    observed.outcome = "denied"
                elif reason.startswith("timeout:"):
                    observed.outcome = "timeout"
                elif reason.startswith(
                    ("provider_missing:", "provider=", "vision:provider_unavailable")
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

        # Provider-fault fallback. When no explicit ``provider_override``
        # pins the provider and a distinct ``AI_FALLBACK_PROVIDER`` is
        # configured, retry once on a transport fault (timeout /
        # unavailable / provider exception) so a single-provider outage
        # does not take AI down for the whole guild. A bad-JSON degrade is
        # a model-output problem, not an outage, so it is not retried.
        if (
            provider_override is None
            and request.context.task != AITask.SETUP_SUGGEST
            and response.degraded
            and response.fallback_reason != "model_policy"
            and (
                (
                    usable_model(provider.name, effective_model, request.context.task)
                    or effective_model
                )
                != "claude-haiku-5-5"
                or (
                    request.context.guild_id is None
                    and request.context.actor_id is None
                    and request.context.channel_id is None
                )
            )
            and response.fallback_reason not in _VISION_DENIALS
            and not (response.fallback_reason or "").startswith("invalid_json")
        ):
            fallback = self._resolve_fallback(target.provider, request.context.task)
            if fallback is not None:
                fb_provider, fb_model = fallback
                # Nobody saw what the first model's tools did: a die it rolled
                # must not be shown next to the second model's.
                start_again = getattr(tool_handlers, "start_again", None)
                if start_again is not None:
                    start_again()
                fb_response = await self._attempt(
                    request,
                    redacted_request,
                    provider=fb_provider,
                    model=fb_model,
                    timeout=timeout,
                    tool_handlers=tool_handlers,
                )
                # Only a refusal can justify trying again without pixels. Do
                # not hide a later timeout, permission or funding failure behind it.
                if (
                    not fb_response.degraded
                    or fb_response.fallback_reason == "model_policy"
                    or fb_response.fallback_reason in _VISION_DENIALS
                    or response.fallback_reason in _VISION_REJECTIONS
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
        if denial := await _vision_denial(request):
            return _degraded_response(
                request, provider_name=provider.name, reason=denial
            )
        try:
            request.verify_visual_source()
        except VisualSourceChangedError:
            return _degraded_response(
                request, provider_name=provider.name, reason="vision:source_changed"
            )
        # The one place every route passes: defaults, variables, a server's stored
        # choice, a forced model and the second provider.
        usable = usable_model(provider.name, model, request.context.task)
        if usable is None:
            self._collector.record_failure(
                provider_active=provider.name,
                error_type="ModelRetired",
                fallback_reason="model_retired",
            )
            return _degraded_response(
                request, provider_name=provider.name, reason="model_retired"
            )
        model = usable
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
        except VisualSourceChangedError:
            return _degraded_response(
                request, provider_name=provider.name, reason="vision:source_changed"
            )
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
        except ModelPolicyError:
            latency_ms = (time.perf_counter() - started) * 1000.0
            metrics.ai_request_total.labels(
                task=request.context.task.value, outcome="error"
            ).inc()
            metrics.ai_request_seconds.labels(
                task=request.context.task.value, provider=provider.name
            ).observe(latency_ms / 1000.0)
            self._collector.record_failure(
                provider_active=provider.name,
                error_type="ModelPolicyError",
                fallback_reason="model_policy",
            )
            return _degraded_response(
                request,
                provider_name=provider.name,
                reason="model_policy",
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
            failure = _provider_failure(request, exc)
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
            setup = request.context.task == AITask.SETUP_SUGGEST
            failure = _provider_failure(request, exc)
            logger.error(
                "AI provider %r raised on task %s reason=%s",
                provider.name,
                request.context.task.value,
                failure if request.images else type(exc).__name__,
                exc_info=not (setup or request.images),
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
                    "ai gateway: tool %r raised: %s",
                    name,
                    type(exc).__name__ if request.images else exc,
                    exc_info=not request.images,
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
