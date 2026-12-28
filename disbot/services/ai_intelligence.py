"""Per-server intelligence targets. This never grants access to AI or its tools."""

from __future__ import annotations

from dataclasses import dataclass, replace

from core.runtime.participation_schema import PreferenceSpec, PreferenceValueType
from utils.db import ai as ai_db
from utils.db.settings import get_setting
from utils.settings_keys import AI_INTELLIGENCE_CEILING
from utils.user_config_accessors import get_preference, preference_key

LEVELS = ("auto", "low", "medium", "high")
PREFERENCE = PreferenceSpec(
    name="intelligence",
    description="AI answer level",
    value_type=PreferenceValueType.ENUM,
    default="auto",
    allowed_values=LEVELS,
    value_labels=(
        "Auto - let SuperBot choose",
        "Low - quick everyday answers",
        "Medium - more involved questions",
        "High - difficult reasoning",
    ),
)


@dataclass(frozen=True)
class Mode:
    level: str = "auto"
    ceiling: str = "auto"
    reason: str = "default"
    saved: str | None = None
    available: tuple[str, ...] | None = None

    @property
    def allowed(self) -> tuple[str, ...]:
        return self.available or LEVELS[: LEVELS.index(self.ceiling) + 1]


async def resolve_mode(
    guild_id: int | None, actor_id: int | None, override: str | None = None
) -> Mode:
    """Resolve the current guild cap before any preference, including request hints.

    Auto as a ceiling preserves legacy routing. Never silently revive a higher
    target on a failed read. The gateway applies pins and rollout separately.
    """
    if not guild_id or not actor_id:
        return Mode(reason="unavailable")
    try:
        cap = await get_setting(guild_id, AI_INTELLIGENCE_CEILING, default="auto")
        pref = await get_preference(
            actor_id, guild_id, preference_key("ai", PREFERENCE.name)
        )
    except Exception:
        return Mode(reason="unavailable")
    saved = pref.value if pref.found and pref.value in LEVELS else None
    if cap not in LEVELS:
        return Mode(reason="unavailable", saved=saved)
    desired = override if override is not None else saved or "auto"
    if desired not in LEVELS or LEVELS.index(desired) > LEVELS.index(cap):
        return Mode("auto", cap, "restricted", saved)
    reason = "override" if override is not None else "member" if saved else "default"
    return Mode(desired, cap, reason, saved)


async def member_options(
    guild_id: int, actor_id: int, *, member: bool = True
) -> tuple[Mode, str]:
    """Explain non-member constraints without exposing provider or model details."""
    from core.runtime.ai import funding, routing
    from core.runtime.ai.contracts import AITask
    from core.runtime.ai.feature_flags import task_enabled

    mode = await resolve_mode(guild_id, actor_id)
    if mode.reason == "unavailable":
        return mode, "I couldn't check your choices. Please try again."
    if not member:
        return mode, "Staff answers keep the standard AI settings."
    if routing.intelligence_rollout(guild_id) != "active":
        return mode, "AI answer levels aren't available in this server yet."
    try:
        policy = await ai_db.get_guild_policy(guild_id)
    except Exception:
        return mode, "I couldn't check this server's AI settings. Please try again."
    if not policy or not policy.get("enabled"):
        return mode, "AI is off in this server."
    if any(
        (policy.get(key) or "").strip() for key in ("default_provider", "default_model")
    ):
        return mode, "This server has fixed how AI answers."
    if mode.ceiling == "auto":
        return mode, "This server keeps the standard AI settings."
    task = AITask.GENERAL_NL_ANSWER
    if not task_enabled(task):
        return mode, "AI chat is switched off."
    if not funding.enabled():
        return mode, "AI answer levels aren't ready here yet."
    target = routing.resolve(task)
    available = ["auto"]
    for level in mode.allowed[1:]:
        route = routing.select_level(
            task,
            target,
            "conversation",
            level,
            mode.ceiling,
            pinned=False,
            allow_cross_provider=routing.cross_provider_allowed(guild_id),
        )
        if route.level != "default":
            available.append(level)
    if len(available) == 1:
        return mode, "AI chat currently uses fixed settings."
    if mode.level not in available:
        mode = replace(mode, level="auto", reason="restricted")
    return replace(mode, available=tuple(available)), ""
