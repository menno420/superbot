"""Task → (provider, model, timeout) resolution.

Routing keeps provider/model decisions out of the gateway core so
the gateway stays focused on safety, redaction, and fault handling.
Each :class:`AITask` resolves to a typed :class:`RoutingTarget`.

Resolution order:

1. Explicit override stored via :func:`override` (test seam; cleared
   by :func:`clear_overrides`).
2. Per-task env var: ``AI_ROUTING_<TASK_NAME>=<provider>:<model>``.
3. Default registry built from :func:`feature_flags.ai_default_provider`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime, timezone

from core.runtime.ai.contracts import AITask
from core.runtime.ai.feature_flags import ai_default_provider

DEFAULT_TIMEOUT_SECONDS = 20.0

LEGACY_MINI = "gpt-4o-mini"
MINI_SUCCESSOR = "gpt-6-luna"
_RETIRING = frozenset(
    {
        LEGACY_MINI,
        "gpt-4o-mini-2024-07-18",
        "gpt-4o",
        "gpt-4o-2024-08-06",
        "gpt-4o-2024-11-20",
        "gpt-4.1",
        "gpt-4.1-2025-04-14",
        "gpt-4.1-mini",
        "gpt-4.1-mini-2025-04-14",
    },
)


class ModelPolicyError(RuntimeError):
    """Terminal refusal or incompatible model. Never cascade to another vendor."""


def retired(provider: str, model: str, today: date | None = None) -> bool:
    """Fail closed from the published shutdown day, including explicit pins."""
    day = today or datetime.now(timezone.utc).date()
    return provider == "openai" and model in _RETIRING and day >= date(2027, 1, 14)


@dataclass(frozen=True)
class OpenAITransport:
    """Reviewed stateless transport and fixed effort for explicit selections."""

    responses: bool
    effort: str


OPENAI_TRANSPORTS = {
    MINI_SUCCESSOR: OpenAITransport(False, "none"),
    "gpt-6.1-terra": OpenAITransport(True, "low"),
    "gpt-6.2-sol": OpenAITransport(True, "low"),
    "gpt-6.3-astra": OpenAITransport(True, "low"),
}

_DEFAULT_MODELS: dict[AITask, str] = {
    AITask.SETUP_SUGGEST: LEGACY_MINI,
    AITask.SETUP_EXPLAIN: LEGACY_MINI,
    AITask.PLATFORM_EXPLAIN_STATUS: LEGACY_MINI,
    AITask.PLATFORM_EXPLAIN_CONSISTENCY: LEGACY_MINI,
    AITask.LOGS_TRIAGE: LEGACY_MINI,
    AITask.SETTINGS_EXPLAIN: LEGACY_MINI,
    AITask.SETTINGS_PROPOSE: LEGACY_MINI,
    AITask.HELP_ANSWER: LEGACY_MINI,
    AITask.CODE_CONTEXT_EXPLAIN: LEGACY_MINI,
    AITask.MODERATION_ASSIST: LEGACY_MINI,
    AITask.VIDEO_DESCRIBE: LEGACY_MINI,
    AITask.VIDEO_COMPARE: LEGACY_MINI,
    AITask.VIDEO_QA: LEGACY_MINI,
    AITask.ADVENTURE_TELL: LEGACY_MINI,
    AITask.ADVENTURE_UNDERSTAND: LEGACY_MINI,
    AITask.IMAGE_FIGHT_CHECK: LEGACY_MINI,
    AITask.PORTRAIT_CHECK: LEGACY_MINI,
    # Three times a day at most, and gpt-4o-mini writes dull stories.
    AITask.ADVENTURE_INVENT: "gpt-5.4-mini",
}


@dataclass(frozen=True)
class RoutingTarget:
    """Resolved provider + model + timeout for a single AI call."""

    provider: str
    model: str
    timeout_seconds: float


_OVERRIDES: dict[AITask, RoutingTarget] = {}


def override(task: AITask, target: RoutingTarget) -> None:
    """Install a routing override; primarily a test seam.

    Production code does not call this; tests use it to direct a
    task at a fake provider without touching env vars.
    """
    _OVERRIDES[task] = target


def clear_overrides() -> None:
    """Reset every routing override; restores env/default resolution."""
    _OVERRIDES.clear()


# Default per-task Claude model when the resolved provider is Anthropic.
#
# Routing policy: the user is WAITING on a live reply for the
# conversational tasks (general chat, BTD6 chat answers), and those are
# also the heaviest tool users — a slow model there stacks tool-loop
# round-trips and blows the gateway timeout. So real-time tasks default
# to fast Haiku; their accuracy comes from the grounding tools + data,
# not model size. Non-real-time tasks the user is NOT blocked on
# (strategy review, setup/settings proposals, log triage, code/mod
# analysis) default to the stronger Sonnet, where a few extra seconds is
# fine. Lighter explain/answer tasks stay on Haiku.
_ANTHROPIC_DEFAULT_MODELS: dict[AITask, str] = {
    # Non-real-time / considered tasks → Sonnet.
    AITask.SETUP_SUGGEST: "claude-sonnet-4-6",
    AITask.SETTINGS_PROPOSE: "claude-sonnet-4-6",
    AITask.LOGS_TRIAGE: "claude-sonnet-4-6",
    AITask.CODE_CONTEXT_EXPLAIN: "claude-sonnet-4-6",
    AITask.MODERATION_ASSIST: "claude-sonnet-4-6",
    AITask.BTD6_STRATEGY_REVIEW: "claude-sonnet-4-6",
    # Live chat (user is waiting) → fast Haiku.
    AITask.BTD6_ANSWER: "claude-haiku-4-5",
    AITask.GENERAL_NL_ANSWER: "claude-haiku-4-5",
    # Lighter explain / answer tasks → Haiku.
    AITask.SETUP_EXPLAIN: "claude-haiku-4-5",
    AITask.SETTINGS_EXPLAIN: "claude-haiku-4-5",
    AITask.PLATFORM_EXPLAIN_STATUS: "claude-haiku-4-5",
    AITask.PLATFORM_EXPLAIN_CONSISTENCY: "claude-haiku-4-5",
    AITask.HELP_ANSWER: "claude-haiku-4-5",
    AITask.VIDEO_DESCRIBE: "claude-haiku-4-5",
    AITask.VIDEO_COMPARE: "claude-haiku-4-5",
    AITask.VIDEO_QA: "claude-haiku-4-5",
    # Many small calls while people play → Haiku.
    AITask.ADVENTURE_TELL: "claude-haiku-4-5",
    AITask.ADVENTURE_UNDERSTAND: "claude-haiku-4-5",
    AITask.IMAGE_FIGHT_CHECK: "claude-haiku-4-5",
    AITask.PORTRAIT_CHECK: "claude-haiku-4-5",
    AITask.ADVENTURE_INVENT: "claude-haiku-4-5",
}

_OPENAI_FALLBACK_MODEL = LEGACY_MINI
_ANTHROPIC_FALLBACK_MODEL = "claude-sonnet-4-6"


def default_model_for(provider: str, task: AITask) -> str:
    """Return the default model for ``task`` under ``provider``.

    Lets an operator switch provider (via env or guild policy) without
    also supplying a model: the right vendor-specific default is chosen so
    an OpenAI model string never reaches Anthropic, or vice versa.
    """
    if provider == "anthropic":
        return _ANTHROPIC_DEFAULT_MODELS.get(task, _ANTHROPIC_FALLBACK_MODEL)
    return _DEFAULT_MODELS.get(task, _OPENAI_FALLBACK_MODEL)


def fallback_provider() -> str:
    """Optional secondary provider name for the gateway's fault cascade.

    Read from ``AI_FALLBACK_PROVIDER`` (e.g. ``openai`` when the primary
    is ``anthropic``). Empty / unset means no fallback — the gateway
    keeps its single-attempt behaviour. The gateway ignores a fallback
    equal to the primary provider.
    """
    return os.getenv("AI_FALLBACK_PROVIDER", "").strip().lower()


def resolve(task: AITask) -> RoutingTarget:
    """Resolve the provider, model, and timeout for ``task``."""
    if task in _OVERRIDES:
        return _OVERRIDES[task]

    env_name = f"AI_ROUTING_{task.name}"
    env_value = os.getenv(env_name, "").strip()
    if env_value:
        provider, _, model = env_value.partition(":")
        if provider:
            provider = provider.strip().lower()
            return RoutingTarget(
                provider=provider,
                model=(model.strip() or default_model_for(provider, task)),
                timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
            )

    provider = ai_default_provider()
    return RoutingTarget(
        provider=provider,
        model=default_model_for(provider, task),
        timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
    )
