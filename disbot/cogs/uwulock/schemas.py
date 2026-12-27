"""Uwulock subsystem schema — operator config for the uwu speech lock.

Five scalar guild settings (keys in :mod:`utils.settings_keys.uwulock`),
editable from ``!settings``. Defaults and bounds come from
:mod:`services.uwulock_config` so a spec default and a policy default can
never drift.
"""

from __future__ import annotations

from core.runtime.subsystem_schema import SettingSpec, SubsystemSchema
from services import uwulock_service
from services.uwulock_config import (
    DEFAULT_ENABLED,
    DEFAULT_MAX_LOCKED,
    DEFAULT_MINUTES,
    DEFAULT_STRENGTH,
    DEFAULT_STYLE,
    MAX_MAX_LOCKED,
    MAX_MINUTES,
    MIN_MAX_LOCKED,
    MIN_MINUTES,
)
from utils.settings_keys import (
    UWULOCK_DEFAULT_MINUTES,
    UWULOCK_DEFAULT_STYLE,
    UWULOCK_ENABLED,
    UWULOCK_MAX_LOCKED,
    UWULOCK_STRENGTH,
)
from utils.speech_engine import STRENGTHS
from utils.speech_styles import STYLE_KEYS, STYLES

_UWULOCK_CAPABILITY = "uwulock.settings.configure"


def _validate_bool(value: object) -> None:
    if not isinstance(value, bool):
        raise ValueError(f"expected bool, got {value!r}")


def _bounded_int(value: object, lo: int, hi: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"expected int, got {value!r}")
    if not (lo <= value <= hi):
        raise ValueError(f"must be between {lo} and {hi}")


def _validate_minutes(value: object) -> None:
    _bounded_int(value, MIN_MINUTES, MAX_MINUTES)


def _validate_max_locked(value: object) -> None:
    _bounded_int(value, MIN_MAX_LOCKED, MAX_MAX_LOCKED)


def _validate_style(value: object) -> None:
    if value not in STYLE_KEYS:
        raise ValueError(f"must be one of {', '.join(STYLE_KEYS)}")


def _validate_strength(value: object) -> None:
    if value not in STRENGTHS:
        raise ValueError(f"must be one of {', '.join(STRENGTHS)}")


async def _enabled_change_note(guild_id: int, new_value: object) -> str | None:
    """Which running locks switching uwulock off ends."""
    if new_value:
        return None
    ending = []
    if uwulock_service.get_server_lock(guild_id) is not None:
        ending.append("the whole-server lock")
    members = len(uwulock_service.active_for_guild(guild_id))
    if members:
        ending.append(f"{members} member lock{'' if members == 1 else 's'}")
    if not ending:
        return None
    return (
        f"Ending now: {' and '.join(ending)}. Each recap is posted in the channel "
        "where the lock was started."
    )


UWULOCK_SETTINGS: tuple[SettingSpec, ...] = (
    SettingSpec(
        name="enabled",
        value_type=bool,
        default=DEFAULT_ENABLED,
        settings_key=UWULOCK_ENABLED,
        capability_required=_UWULOCK_CAPABILITY,
        hint=(
            "Lets staff lock a member into a speech style (uwu, pirate, gangster or Pig Latin) "
            "with /speechlock add: for a set time the bot deletes that member's "
            "messages and reposts them in the style, under their name. Off by default; turning it off ends every running "
            "lock. The bot needs Manage Messages and Manage Webhooks in the "
            "channel."
        ),
        validator=_validate_bool,
        change_note=_enabled_change_note,
    ),
    SettingSpec(
        name="default_minutes",
        value_type=int,
        default=DEFAULT_MINUTES,
        settings_key=UWULOCK_DEFAULT_MINUTES,
        capability_required=_UWULOCK_CAPABILITY,
        hint=(
            "How long a lock lasts when no length is given (minutes, "
            f"{MIN_MINUTES}–{MAX_MINUTES})."
        ),
        validator=_validate_minutes,
        input_hint="numeric_presets",
        presets=(5, 10, 30),
    ),
    SettingSpec(
        name="max_locked",
        value_type=int,
        default=DEFAULT_MAX_LOCKED,
        settings_key=UWULOCK_MAX_LOCKED,
        capability_required=_UWULOCK_CAPABILITY,
        hint=(
            "How many members can be speechlocked at the same time "
            f"({MIN_MAX_LOCKED}–{MAX_MAX_LOCKED})."
        ),
        validator=_validate_max_locked,
        input_hint="numeric_presets",
        presets=(3, 10, 25),
    ),
    SettingSpec(
        name="default_style",
        value_type=str,
        default=DEFAULT_STYLE,
        settings_key=UWULOCK_DEFAULT_STYLE,
        capability_required=_UWULOCK_CAPABILITY,
        hint=(
            "How a locked member talks when no style is picked (the member "
            "menu, or /speechlock add without a style): "
            + ", ".join(f"{s.key} ({s.speak})" for s in STYLES.values())
            + "."
        ),
        validator=_validate_style,
        allowed_values=STYLE_KEYS,
    ),
    SettingSpec(
        name="strength",
        value_type=str,
        default=DEFAULT_STRENGTH,
        settings_key=UWULOCK_STRENGTH,
        capability_required=_UWULOCK_CAPABILITY,
        hint=(
            "How far the styles go: light changes a few words, standard reads "
            "easily, strong is the full act. Works at once, also for running locks."
        ),
        validator=_validate_strength,
        allowed_values=STRENGTHS,
    ),
)

UWULOCK_CONFIG_SCHEMA = SubsystemSchema(
    subsystem="uwulock",
    bindings=(),
    settings=UWULOCK_SETTINGS,
    resource_requirements=(),
    version=1,
)


def register_schemas() -> None:
    """Register the uwulock subsystem schema. Idempotent."""
    from core.runtime import subsystem_schema

    subsystem_schema.register(UWULOCK_CONFIG_SCHEMA)


__all__ = [
    "UWULOCK_CONFIG_SCHEMA",
    "UWULOCK_SETTINGS",
    "register_schemas",
]
