"""AI Platform subsystem schemas — Milestone 1.

M1 ships the AI cog's guild-level configuration as plain scalars +
one channel binding + one multiline instruction text. The schema is
modelled on :data:`cogs.xp.schemas.XP_CONFIG_SCHEMA` so the
auto-dispatched settings UI renders the AI section for free.

The instruction profile setting (``ai.guild_instruction_profile``)
is a **transitional scalar seed**: M2 backfills its body into a
typed ``ai_instruction_profile`` row named ``"default"`` and points
``ai_guild_policy.guild_instruction_profile_id`` at it. After the M2
backfill, the typed tables become the runtime source of truth and
the scalar becomes a presentation / backcompat surface.

The ``audit_log_channel`` binding is the **single source of truth**
for the AI audit channel for the rest of this initiative — M2 does
NOT add an ``audit_log_channel_id`` column to ``ai_guild_policy``.
"""

from __future__ import annotations

from core.runtime.subsystem_schema import (
    BindingKind,
    BindingSpec,
    SettingSpec,
    SubsystemSchema,
)
from services.ai_intelligence import LEVELS, PREFERENCE
from utils.settings_keys import (
    AI_COOLDOWN_SECONDS,
    AI_DEFAULT_MODEL,
    AI_DEFAULT_PROVIDER,
    AI_ENABLED,
    AI_FRESH_USER_MENTION_ALLOWANCE,
    AI_GUILD_INSTRUCTION_PROFILE,
    AI_INTELLIGENCE_CEILING,
    AI_MEMORY_CHANNEL_SCAN_ENABLED,
    AI_MEMORY_WINDOW_MINUTES,
    AI_MINIMUM_LEVEL_DEFAULT,
    AI_NATURAL_LANGUAGE_ENABLED,
)

_CAPABILITY = "ai.settings.configure"


def _validate_bool(value: object) -> None:
    if not isinstance(value, bool):
        raise ValueError(f"expected bool, got {type(value).__name__}")


def _validate_ceiling(value: object) -> None:
    if value not in LEVELS:
        raise ValueError("Choose auto, low, medium or high.")


def _validate_provider(value: object) -> None:
    if value not in ("deterministic", "openai", "anthropic"):
        raise ValueError(
            "default_provider must be 'deterministic', 'openai', or "
            f"'anthropic', got {value!r}",
        )


def _validate_str(value: object) -> None:
    if not isinstance(value, str):
        raise ValueError(f"expected str, got {type(value).__name__}")


def _validate_non_negative_int(value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(
            f"expected non-negative int, got {value!r}",
        )


# Hard cap (and discrete choices) for the chat-memory window. Operators
# pick from this set — no free-text — so a typo can't request a wild
# window that explodes the prompt size.
_ALLOWED_MEMORY_WINDOWS = (0, 15, 30, 60, 120)


def _validate_memory_window(value: object) -> None:
    if value not in _ALLOWED_MEMORY_WINDOWS:
        raise ValueError(
            "ai_memory_window_minutes must be one of "
            f"{_ALLOWED_MEMORY_WINDOWS}, got {value!r}",
        )


# ---------------------------------------------------------------------------
# Bindings
# ---------------------------------------------------------------------------


def _inherited_provider_label() -> str:
    """Settings-page text for an unset provider: what replies actually use.

    Unset is stored as "" and the gateway inherits the bot's reply routing
    or default — not the ``"deterministic"`` schema default the page used to
    show (2026-12-21 re-test).
    """
    from services.ai_readiness_service import (
        bot_reply_provider,
        describe_reply_provider,
    )

    name, source = bot_reply_provider()
    return f"not set — follows the bot: {describe_reply_provider(name, source)}"


AI_BINDINGS: tuple[BindingSpec, ...] = (
    BindingSpec(
        name="audit_log_channel",
        kind=BindingKind.CHANNEL,
        required=False,
        hint=(
            "Channel where AI Platform writes audit entries (policy "
            "changes, denials, kill-switch flips, decision-audit "
            "summaries). Single source of truth for the rest of this "
            "initiative — M2 does not duplicate this binding into the "
            "typed AI policy tables."
        ),
        capability_required=_CAPABILITY,
    ),
)


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

AI_SETTINGS: tuple[SettingSpec, ...] = (
    SettingSpec(
        name="ai_enabled",
        value_type=bool,
        default=False,
        settings_key=AI_ENABLED,
        capability_required=_CAPABILITY,
        hint=(
            "Master switch for the AI Platform. When false, no AI "
            "feature runs for this guild — including BTD6 AI "
            "augmentation and the central natural-language stage. "
            "Setup suggestions then come from the built-in rules."
        ),
        validator=_validate_bool,
    ),
    SettingSpec(
        name="ai_natural_language_enabled",
        value_type=bool,
        default=False,
        settings_key=AI_NATURAL_LANGUAGE_ENABLED,
        capability_required=_CAPABILITY,
        hint=(
            "Whether the bot replies to ordinary messages. A channel or "
            "category with its own AI mode keeps that mode when this is "
            "off; only the AI master switch stops every reply. Role and "
            "level rules still apply."
        ),
        validator=_validate_bool,
    ),
    SettingSpec(
        name="ai_default_provider",
        value_type=str,
        default="deterministic",
        settings_key=AI_DEFAULT_PROVIDER,
        capability_required=_CAPABILITY,
        hint=(
            "Which AI answers in this server. Leave it unset to follow "
            "the bot's own choice (shown on the Settings page). "
            "'openai' / 'anthropic' pin this server to that account; "
            "'deterministic' is a local fallback that cannot hold a "
            "conversation, so mentions get no reply."
        ),
        validator=_validate_provider,
        allowed_values=("deterministic", "openai", "anthropic"),
        unset_label=_inherited_provider_label,
    ),
    SettingSpec(
        name="ai_default_model",
        value_type=str,
        default="",
        settings_key=AI_DEFAULT_MODEL,
        capability_required=_CAPABILITY,
        hint=(
            "Default model identifier for the chosen provider. Leave "
            "empty to use the provider's own default."
        ),
        validator=_validate_str,
    ),
    SettingSpec(
        name="ai_intelligence_ceiling",
        value_type=str,
        default="auto",
        settings_key=AI_INTELLIGENCE_CEILING,
        capability_required=_CAPABILITY,
        hint=(
            "Highest AI answer level members can choose. Auto alone keeps "
            "the usual routing. Requires rollout and no server pin. "
            "This does not enable AI or increase allowances."
        ),
        validator=_validate_ceiling,
        # The static dashboard exporter reads literals. Tests enforce parity with LEVELS.
        allowed_values=("auto", "low", "medium", "high"),
    ),
    SettingSpec(
        name="ai_minimum_level_default",
        value_type=int,
        default=2,
        settings_key=AI_MINIMUM_LEVEL_DEFAULT,
        capability_required=_CAPABILITY,
        hint=(
            "Default minimum XP level required to talk to the bot "
            "naturally. Channels, categories, and roles may override "
            "this in M2."
        ),
        validator=_validate_non_negative_int,
        input_hint="numeric_presets",
        presets=(0, 1, 2, 3, 5, 10),
    ),
    SettingSpec(
        name="ai_cooldown_seconds",
        value_type=int,
        default=30,
        settings_key=AI_COOLDOWN_SECONDS,
        capability_required=_CAPABILITY,
        hint=(
            "Seconds between natural-language replies per user. Zero "
            "disables the cooldown."
        ),
        validator=_validate_non_negative_int,
        input_hint="numeric_presets",
        presets=(0, 15, 30, 60, 120, 300),
    ),
    SettingSpec(
        name="ai_fresh_user_mention_allowance",
        value_type=int,
        default=1,
        settings_key=AI_FRESH_USER_MENTION_ALLOWANCE,
        capability_required=_CAPABILITY,
        hint=(
            "How many @-mention replies a fresh user (below the "
            "minimum level) is allowed before the level gate kicks in."
        ),
        validator=_validate_non_negative_int,
        input_hint="numeric_presets",
        presets=(0, 1, 3, 5, 10),
    ),
    SettingSpec(
        name="ai_guild_instruction_profile",
        value_type=str,
        default="",
        settings_key=AI_GUILD_INSTRUCTION_PROFILE,
        capability_required=_CAPABILITY,
        hint=(
            "Free-text guild-wide instruction body that prefixes every "
            "AI prompt for this guild. Transitional scalar seed: M2 "
            "backfills this into a typed ai_instruction_profile row "
            "named 'default' and the typed table becomes the runtime "
            "source of truth."
        ),
        validator=_validate_str,
    ),
    SettingSpec(
        name="ai_memory_window_minutes",
        value_type=int,
        default=0,
        settings_key=AI_MEMORY_WINDOW_MINUTES,
        capability_required=_CAPABILITY,
        hint=(
            "How many minutes of recent channel messages the bot "
            "should keep in its in-process memory and include as "
            "context on each AI reply. ``0`` keeps only the last 10 "
            "messages per channel (the always-on minimum so basic "
            "conversational handles still work). Hard cap 120 "
            "minutes; the cache is in-process only and dropped on "
            "restart."
        ),
        validator=_validate_memory_window,
        input_hint="numeric_presets",
        presets=_ALLOWED_MEMORY_WINDOWS,
    ),
    SettingSpec(
        name="ai_memory_channel_scan_enabled",
        value_type=bool,
        default=False,
        settings_key=AI_MEMORY_CHANNEL_SCAN_ENABLED,
        capability_required=_CAPABILITY,
        hint=(
            "When ON, the bot may scan recent channel history via "
            "Discord's API to backfill its memory cache when the in-"
            "process buffer holds fewer messages than the configured "
            "window requires. OFF means memory is limited to messages "
            "the bot observed since process start."
        ),
        validator=_validate_bool,
    ),
)


AI_CONFIG_SCHEMA = SubsystemSchema(
    subsystem="ai",
    bindings=AI_BINDINGS,
    settings=AI_SETTINGS,
    version=1,
)


def register_schemas() -> None:
    """Register the AI subsystem schema. Called from ``AICog.cog_load``.

    Re-registration-safe (the underlying registry logs and replaces).
    """
    from core.runtime import participation_schema, subsystem_schema

    subsystem_schema.register(AI_CONFIG_SCHEMA)
    participation_schema.register(
        participation_schema.ParticipationSchema(
            subsystem="ai", preference_specs=(PREFERENCE,)
        )
    )


__all__ = [
    "AI_BINDINGS",
    "AI_CONFIG_SCHEMA",
    "AI_SETTINGS",
    "register_schemas",
]
