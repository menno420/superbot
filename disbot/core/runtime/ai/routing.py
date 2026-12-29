"""Task → tier → (provider, model, timeout) resolution.

Every task belongs to one of three tiers (:class:`AITier`), and a tier has one
default model per provider. There are no per-task model tables.

Routing keeps provider/model decisions out of the gateway core so
the gateway stays focused on safety, redaction, and fault handling.
Each :class:`AITask` resolves to a typed :class:`RoutingTarget`.

Resolution order:

1. Explicit override stored via :func:`override` (test seam; cleared
   by :func:`clear_overrides`).
2. Per-task env var: ``AI_ROUTING_<TASK_NAME>=<provider>:<model>``. Deprecated;
   still read so that a variable set before the tiers keeps its effect.
3. Tier env var: ``AI_ROUTING_QUICK`` or ``AI_ROUTING_SMART``.
4. The tier's model for :func:`feature_flags.ai_default_provider`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

from core.runtime.ai.contracts import AITask
from core.runtime.ai.feature_flags import ai_default_provider

DEFAULT_TIMEOUT_SECONDS = 20.0
#: Nobody is waiting on a live reply, and the smart models think before they write.
SMART_TIMEOUT_SECONDS = 60.0


class ModelPolicyError(RuntimeError):
    """Terminal refusal or incompatible model. Never cascade to another vendor."""


#: OpenAI's recommended replacement for the models it shuts down on 14 January 2027.
#: On Chat Completions it takes function tools only with ``reasoning_effort="none"``.
LUNA_MODEL = "gpt-6-luna"
SOL_MODEL = "gpt-6.2-sol"
HAIKU_MODEL = "claude-haiku-5-5"
SONNET_MODEL = "claude-sonnet-5-6"

# https://developers.openai.com/api/docs/deprecations, checked 2026-12-29. The page
# gives a date only, so stop at the start of that day, UTC.
_RETIRES_AT = datetime(2027, 1, 14, tzinfo=timezone.utc)
_RETIRING = frozenset(
    {
        "gpt-4o-mini",
        "gpt-4o-mini-2024-07-18",
        "gpt-4o",
        "gpt-4o-2024-08-06",
        "gpt-4o-2024-11-20",
        "gpt-4.1",
        "gpt-4.1-2025-04-14",
        "gpt-4.1-mini",
        "gpt-4.1-mini-2025-04-14",
    }
)


class AITier(str, Enum):
    """The only kinds of request a model is chosen for."""

    #: Somebody is waiting, or there are many small calls.
    QUICK = "quick"
    #: Considered work nobody waits on a live reply for. No tools.
    SMART = "smart"
    #: Picture safety checks. Their model is the one they were measured with.
    SAFETY = "safety"


_SMART_TASKS = frozenset(
    {
        AITask.SETUP_SUGGEST,
        AITask.SETTINGS_PROPOSE,
        AITask.LOGS_TRIAGE,
        AITask.CODE_CONTEXT_EXPLAIN,
        AITask.MODERATION_ASSIST,
        AITask.BTD6_STRATEGY_REVIEW,
        AITask.ADVENTURE_INVENT,
    }
)

# Another model may not refuse what the measured one refuses, so a retiring choice
# for a safety check is never answered by a replacement; each check names the model
# it was measured with.
_MEASURED_CHECKS = frozenset({AITask.IMAGE_FIGHT_CHECK, AITask.PORTRAIT_CHECK})

_TIER_MODELS: dict[str, dict[AITier, str]] = {
    "openai": {
        AITier.QUICK: LUNA_MODEL,
        AITier.SMART: SOL_MODEL,
        AITier.SAFETY: LUNA_MODEL,
    },
    "anthropic": {
        AITier.QUICK: HAIKU_MODEL,
        AITier.SMART: SONNET_MODEL,
        AITier.SAFETY: HAIKU_MODEL,
    },
}

# Older models a variable or a server's stored choice may still name. They are
# answered by the tier's model; the stored choice is left as it is.
_OUTDATED: dict[str, frozenset[str]] = {
    "openai": _RETIRING | {"gpt-5.4-mini"},
    "anthropic": frozenset(
        {
            "claude-haiku-4-5",
            "claude-haiku-4-5-20251001",
            "claude-sonnet-4-5",
            "claude-sonnet-4-5-20250929",
            "claude-sonnet-4-6",
        }
    ),
}


def tier_for(task: AITask) -> AITier:
    """Return the tier ``task`` belongs to."""
    if task in _MEASURED_CHECKS:
        return AITier.SAFETY
    return AITier.SMART if task in _SMART_TASKS else AITier.QUICK


def usable_model(provider: str, model: str, task: AITask) -> str | None:
    """The model to send for a chosen one, or ``None`` when nothing may be sent.

    An outdated model, from an ``AI_ROUTING_*`` variable or a server's stored
    choice, is answered by the tier's model. A safety check that names a retiring
    model keeps it until the shutdown and then gets no model at all, which its
    caller reads as a refusal.
    """
    name = model.strip().lower()
    # A fine-tune (``ft:<base>:...``) is shut down with its base model.
    if name.startswith("ft:"):
        name = name.split(":")[1]
    if name not in _OUTDATED.get(provider, frozenset()):
        return model
    if task not in _MEASURED_CHECKS:
        return default_model_for(provider, task)
    if name not in _RETIRING:
        return model
    return model if datetime.now(timezone.utc) < _RETIRES_AT else None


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


def default_model_for(provider: str, task: AITask) -> str:
    """Return the default model for ``task`` under ``provider``.

    Lets an operator switch provider (via env or guild policy) without
    also supplying a model: the right vendor-specific default is chosen so
    an OpenAI model string never reaches Anthropic, or vice versa.
    """
    models = _TIER_MODELS.get(provider, _TIER_MODELS["openai"])
    return models[tier_for(task)]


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

    tier = tier_for(task)
    timeout = SMART_TIMEOUT_SECONDS if tier is AITier.SMART else DEFAULT_TIMEOUT_SECONDS
    env_value = (
        os.getenv(f"AI_ROUTING_{task.name}", "").strip()
        or os.getenv(f"AI_ROUTING_{tier.name}", "").strip()
    )
    provider, _, model = env_value.partition(":")
    provider = provider.strip().lower() or ai_default_provider()
    if not env_value.partition(":")[0].strip():
        model = ""
    return RoutingTarget(
        provider=provider,
        model=model.strip() or default_model_for(provider, task),
        timeout_seconds=timeout,
    )
