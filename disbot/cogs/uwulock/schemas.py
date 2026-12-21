"""Uwulock subsystem schema — operator config for the uwu speech lock.

Three scalar guild settings (keys in :mod:`utils.settings_keys.uwulock`),
editable from ``!settings``. Defaults and bounds come from
:mod:`services.uwulock_config` so a spec default and a policy default can
never drift.
"""

from __future__ import annotations

from core.runtime.subsystem_schema import SettingSpec, SubsystemSchema
from services.uwulock_config import (
    DEFAULT_ENABLED,
    DEFAULT_MAX_LOCKED,
    DEFAULT_MINUTES,
    MAX_MAX_LOCKED,
    MAX_MINUTES,
    MIN_MAX_LOCKED,
    MIN_MINUTES,
)
from utils.settings_keys import (
    UWULOCK_DEFAULT_MINUTES,
    UWULOCK_ENABLED,
    UWULOCK_MAX_LOCKED,
)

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


UWULOCK_SETTINGS: tuple[SettingSpec, ...] = (
    SettingSpec(
        name="enabled",
        value_type=bool,
        default=DEFAULT_ENABLED,
        settings_key=UWULOCK_ENABLED,
        capability_required=_UWULOCK_CAPABILITY,
        hint=(
            "Lets staff uwulock a member with /uwulock add: for a set time the "
            "bot deletes that member's messages and reposts them in uwu speak "
            "under their name. Off by default. The bot needs Manage Messages "
            "and Manage Webhooks in the channel."
        ),
        validator=_validate_bool,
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
            "How many members can be uwulocked at the same time "
            f"({MIN_MAX_LOCKED}–{MAX_MAX_LOCKED})."
        ),
        validator=_validate_max_locked,
        input_hint="numeric_presets",
        presets=(3, 10, 25),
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
