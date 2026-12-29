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
import re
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


def model_matches_provider(provider: str, model: str) -> bool:
    """Reject malformed or cross-vendor pins before a provider or the meter sees them."""
    prefix = {"anthropic": "claude-", "openai": "gpt-"}.get(provider)
    if prefix is None:
        return True
    return model.startswith(prefix) and bool(
        re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", model[len(prefix) :])
    )


def retiring(provider: str, model: str) -> bool:
    """Published January shutdown list, including stored snapshots."""
    return provider == "openai" and model.strip().lower() in _RETIRING


def retired(provider: str, model: str, today: date | None = None) -> bool:
    """Fail closed from the published shutdown day, including explicit pins."""
    day = today or datetime.now(timezone.utc).date()
    return retiring(provider, model) and day >= date(2027, 1, 14)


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
    AITask.SETUP_SUGGEST: MINI_SUCCESSOR,
    AITask.SETUP_EXPLAIN: MINI_SUCCESSOR,
    AITask.PLATFORM_EXPLAIN_STATUS: MINI_SUCCESSOR,
    AITask.PLATFORM_EXPLAIN_CONSISTENCY: MINI_SUCCESSOR,
    AITask.LOGS_TRIAGE: MINI_SUCCESSOR,
    AITask.SETTINGS_EXPLAIN: MINI_SUCCESSOR,
    AITask.SETTINGS_PROPOSE: MINI_SUCCESSOR,
    AITask.HELP_ANSWER: MINI_SUCCESSOR,
    AITask.CODE_CONTEXT_EXPLAIN: MINI_SUCCESSOR,
    AITask.MODERATION_ASSIST: MINI_SUCCESSOR,
    AITask.VIDEO_DESCRIBE: MINI_SUCCESSOR,
    AITask.VIDEO_COMPARE: MINI_SUCCESSOR,
    AITask.VIDEO_QA: MINI_SUCCESSOR,
    AITask.ADVENTURE_TELL: MINI_SUCCESSOR,
    AITask.ADVENTURE_UNDERSTAND: MINI_SUCCESSOR,
    AITask.IMAGE_FIGHT_CHECK: LEGACY_MINI,
    AITask.PORTRAIT_CHECK: LEGACY_MINI,
    # Keep the existing, independently selected story model.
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
    AITask.BTD6_ANSWER: "claude-haiku-5-5",
    AITask.PROJMOON_ANSWER: "claude-haiku-5-5",
    AITask.GENERAL_NL_ANSWER: "claude-haiku-5-5",
    # Lighter explain / answer tasks → Haiku.
    AITask.SETUP_EXPLAIN: "claude-haiku-4-5",
    AITask.SETTINGS_EXPLAIN: "claude-haiku-4-5",
    AITask.PLATFORM_EXPLAIN_STATUS: "claude-haiku-4-5",
    AITask.PLATFORM_EXPLAIN_CONSISTENCY: "claude-haiku-4-5",
    AITask.HELP_ANSWER: "claude-haiku-5-5",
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

_OPENAI_FALLBACK_MODEL = MINI_SUCCESSOR
_ANTHROPIC_FALLBACK_MODEL = "claude-sonnet-4-6"


def default_model_for(provider: str, task: AITask) -> str:
    """Return the default model for ``task`` under ``provider``.

    Lets an operator switch provider (via env or guild policy) without
    also supplying a model: the right vendor-specific default is chosen so
    an OpenAI model string never reaches Anthropic, or vice versa.
    """
    if provider == "anthropic":
        return _ANTHROPIC_DEFAULT_MODELS.get(task, _ANTHROPIC_FALLBACK_MODEL)
    model = _DEFAULT_MODELS.get(task, _OPENAI_FALLBACK_MODEL)
    # The candidate is dormant even on a worker that already selects OpenAI.
    # A missing or malformed approval never migrates a default or a safety pin.
    if (
        model == MINI_SUCCESSOR
        and os.getenv("AI_OPENAI_MINI_SUCCESSOR", "") != MINI_SUCCESSOR
    ):
        return LEGACY_MINI
    return model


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


# Only bounded, reviewed profiles are selectable. Effort belongs to the adapter.
_PROFILES = {
    "luna": ("openai", MINI_SUCCESSOR),
    "haiku": ("anthropic", "claude-haiku-5-5"),
    "sol": ("openai", "gpt-6.2-sol"),
    "terra": ("openai", "gpt-6.1-terra"),
}
_DEFAULT_PROFILE = {"low": "haiku", "medium": "haiku", "high": "sol"}
_MEMBER_TASKS = {AITask.GENERAL_NL_ANSWER, AITask.BTD6_ANSWER, AITask.PROJMOON_ANSWER}
_BALANCED = {
    "conversation",
    "creative",
    "command",
    "server",
    "tools",
    "game",
    "troubleshooting",
}


def task_pinned(task: AITask) -> bool:
    return task in _OVERRIDES or bool(os.getenv(f"AI_ROUTING_{task.name}", "").strip())


def cross_provider_allowed(guild_id: int | None) -> bool:
    """A level or a spending period alone never grants another vendor access."""
    ids = os.getenv("AI_INTELLIGENCE_CROSS_PROVIDER_GUILDS", "").split(",")
    return bool(guild_id and str(guild_id) in map(str.strip, ids))


def intelligence_rollout(guild_id: int | None) -> str:
    """Explicit guild IDs only. Shadow wins on overlapping configuration."""
    if guild_id:
        for mode, ids in (
            ("shadow", os.getenv("AI_INTELLIGENCE_SHADOW_GUILDS", "")),
            ("active", os.getenv("AI_INTELLIGENCE_ACTIVE_GUILDS", "")),
        ):
            if str(guild_id) in map(str.strip, ids.split(",")):
                return mode
    return "off"


def classify_workload(text: str, task: AITask) -> str:
    """Classify only the current utterance, never its history or tool results."""
    if task not in _MEMBER_TASKS:
        return "dedicated"
    # Match words, not substrings such as "story" inside "history".
    value = (
        " " + " ".join(re.findall(r"[\w']+", text.casefold().replace("’", "'"))) + " "
    )
    if (
        any(
            f" {x} " in value
            for x in (
                "constraints",
                "step by step",
                "stap voor stap",
                "compare sources",
                "compare these sources",
                "vergelijk bronnen",
                "conflicting requirements",
                "conflicting permissions",
                "conflicterende rechten",
                "tegenstrijdige eisen",
                "beperkingen",
                "afhankelijkheden",
                "rolhiërarchie",
                "rol hiërarchie",
                "schritt für schritt",
                "paso a paso",
                "dependencies",
                "role hierarchy",
                "in welke volgorde",
                "in what order",
            )
        )
        or value.count(" then ") + value.count(" daarna ") >= 2
    ):
        return "reasoning"
    if task != AITask.GENERAL_NL_ANSWER:
        return "game"
    for family, hints in (
        (
            "troubleshooting",
            (
                "doesn't work",
                "error",
                "werkt niet",
                "failed",
                "foutmelding",
                "does not work",
                "werkt dit niet",
            ),
        ),
        ("creative", ("story", "poem", "verhaal", "gedicht", "narrate")),
        (
            "command",
            (
                "command",
                "commands",
                "commando",
                "commando's",
                "how do i",
                "hoe kan ik",
                "help",
            ),
        ),
        (
            "server",
            (
                "server",
                "channel",
                "channels",
                "role",
                "roles",
                "permission",
                "permissions",
                "kanaal",
                "kanalen",
                "rechten",
                "rol",
                "rollen",
                "leden",
            ),
        ),
        (
            "tools",
            (
                "lookup",
                "look up",
                "roll",
                "zoek",
                "leaderboard",
                "wallet",
                "saldo",
                "inventaris",
            ),
        ),
    ):
        if any(f" {hint} " in value for hint in hints):
            return family
    if re.search(r"(?<!\S)[!/]\w", text):
        return "command"
    if len(text) <= 150 and value.startswith(
        (
            " what ",
            " wat ",
            " who ",
            " wie ",
            " when ",
            " wanneer ",
            " how many ",
            " hoeveel ",
            " qué es ",
            " was ist ",
            " qui est ",
        )
    ):
        return "fact"
    return "conversation"


@dataclass(frozen=True)
class RouteDecision:
    target: RoutingTarget
    level: str
    reason: str


def select_level(
    task: AITask,
    target: RoutingTarget,
    workload: str,
    level: str,
    ceiling: str,
    *,
    pinned: bool,
    allow_cross_provider: bool = False,
    shadow: bool = False,
) -> RouteDecision:
    """Pure except for operator profile and task configuration. No tool or context changes."""
    if task not in _MEMBER_TASKS or workload not in _BALANCED | {"fact", "reasoning"}:
        return RouteDecision(target, "default", "dedicated")
    if pinned or task_pinned(task) or target.provider not in {"openai", "anthropic"}:
        return RouteDecision(target, "default", "pinned")
    if ceiling not in _DEFAULT_PROFILE or level not in (*_DEFAULT_PROFILE, "auto"):
        return RouteDecision(target, "default", "standard")
    chosen = (
        level
        if level != "auto"
        else {"fact": "low", "reasoning": "high"}.get(workload, "medium")
    )
    reason = "auto" if level == "auto" else "member"
    levels = tuple(_DEFAULT_PROFILE)
    if levels.index(chosen) > levels.index(ceiling):
        chosen, reason = ceiling, "capped"
    profile = {
        "low": os.getenv("AI_INTELLIGENCE_LOW_PROFILE", _DEFAULT_PROFILE["low"]),
        "medium": os.getenv(
            "AI_INTELLIGENCE_MEDIUM_PROFILE", _DEFAULT_PROFILE["medium"]
        ),
        "high": os.getenv("AI_INTELLIGENCE_HIGH_PROFILE", _DEFAULT_PROFILE["high"]),
    }[chosen]
    # An operator typo must never promote a Low-only guild to a reasoning model.
    allowed = {"sol", "terra"} if chosen == "high" else {_DEFAULT_PROFILE[chosen]}
    if profile not in allowed:
        return RouteDecision(target, "default", "invalid_profile")
    provider, model = _PROFILES[profile]
    if provider != target.provider and not allow_cross_provider:
        return RouteDecision(target, "default", "provider_restricted")
    # No Discord payload is eligible for a GPT upgrade until a non-sharing
    # project is bound to the worker and separate funding is verified.
    # A shadow candidate is observational only. The caller never dispatches it.
    if provider == "openai" and not shadow:
        return RouteDecision(target, "default", "project_unverified")
    return RouteDecision(
        RoutingTarget(provider, model, target.timeout_seconds), chosen, reason
    )
