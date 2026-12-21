"""Swear jar subsystem schema — operator config for the swear jar.

Five scalar guild settings (keys in :mod:`utils.settings_keys.swearjar`),
editable from ``!settings``. Defaults and bounds come from
:mod:`services.swearjar_config` so a spec default and a policy default can
never drift.
"""

from __future__ import annotations

from core.runtime.subsystem_schema import SettingSpec, SubsystemSchema
from services.swearjar_config import (
    DEFAULT_ENABLED,
    DEFAULT_EXTRA_WORDS,
    DEFAULT_FINE,
    DEFAULT_REACT,
    DEFAULT_USE_DEFAULT_WORDS,
    MAX_EXTRA_WORDS,
    MAX_FINE,
    MIN_FINE,
    validate_extra_words,
)
from utils.settings_keys import (
    SWEARJAR_ENABLED,
    SWEARJAR_EXTRA_WORDS,
    SWEARJAR_FINE,
    SWEARJAR_REACT,
    SWEARJAR_USE_DEFAULT_WORDS,
)

_SWEARJAR_CAPABILITY = "swearjar.settings.configure"


def _validate_bool(value: object) -> None:
    if not isinstance(value, bool):
        raise ValueError(f"expected bool, got {value!r}")


def _validate_fine(value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"expected int, got {value!r}")
    if not (MIN_FINE <= value <= MAX_FINE):
        raise ValueError(f"must be between {MIN_FINE} and {MAX_FINE}")


SWEARJAR_SETTINGS: tuple[SettingSpec, ...] = (
    SettingSpec(
        name="enabled",
        value_type=bool,
        default=DEFAULT_ENABLED,
        settings_key=SWEARJAR_ENABLED,
        capability_required=_SWEARJAR_CAPABILITY,
        hint=(
            "Counts swearing per member into a server swear jar, shown with "
            "/swearjar. It only counts: nothing is deleted (that is the "
            "Prohibited words filter). Off by default."
        ),
        validator=_validate_bool,
    ),
    SettingSpec(
        name="use_default_words",
        value_type=bool,
        default=DEFAULT_USE_DEFAULT_WORDS,
        settings_key=SWEARJAR_USE_DEFAULT_WORDS,
        capability_required=_SWEARJAR_CAPABILITY,
        hint=(
            "Count the built-in list of common English swear words. Turn it "
            "off to count only your own words below."
        ),
        validator=_validate_bool,
    ),
    SettingSpec(
        name="extra_words",
        value_type=str,
        default=DEFAULT_EXTRA_WORDS,
        settings_key=SWEARJAR_EXTRA_WORDS,
        capability_required=_SWEARJAR_CAPABILITY,
        hint=(
            "Your own words to count, separated by commas (up to "
            f"{MAX_EXTRA_WORDS}). End a word with * to also count longer "
            "words that start with it, e.g. heck* also counts hecking."
        ),
        validator=validate_extra_words,
    ),
    SettingSpec(
        name="fine",
        value_type=int,
        default=DEFAULT_FINE,
        settings_key=SWEARJAR_FINE,
        capability_required=_SWEARJAR_CAPABILITY,
        hint=(
            "Coins taken for each counted word and put in the jar "
            f"({MIN_FINE}–{MAX_FINE}; 0 = no fine, just count). A member "
            "never goes below 0 coins."
        ),
        validator=_validate_fine,
        input_hint="numeric_presets",
        presets=(0, 5, 25),
    ),
    SettingSpec(
        name="react",
        value_type=bool,
        default=DEFAULT_REACT,
        settings_key=SWEARJAR_REACT,
        capability_required=_SWEARJAR_CAPABILITY,
        hint="React with 🫙 on a message that went in the jar.",
        validator=_validate_bool,
    ),
)

SWEARJAR_CONFIG_SCHEMA = SubsystemSchema(
    subsystem="swearjar",
    bindings=(),
    settings=SWEARJAR_SETTINGS,
    resource_requirements=(),
    version=1,
)


def register_schemas() -> None:
    """Register the swear jar subsystem schema. Idempotent."""
    from core.runtime import subsystem_schema

    subsystem_schema.register(SWEARJAR_CONFIG_SCHEMA)


__all__ = [
    "SWEARJAR_CONFIG_SCHEMA",
    "SWEARJAR_SETTINGS",
    "register_schemas",
]
