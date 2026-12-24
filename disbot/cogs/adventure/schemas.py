"""Adventure subsystem schema — what a server can change (``!settings``)."""

from __future__ import annotations

from core.runtime.subsystem_schema import SettingSpec, SubsystemSchema
from services.adventure.config import (
    DEFAULT_AI_STORYTELLER,
    DEFAULT_MEMBERS_CAN_START,
)
from utils.settings_keys import (
    ADVENTURE_AI_STORYTELLER,
    ADVENTURE_MEMBERS_CAN_START,
)


def _validate_bool(value: object) -> None:
    if not isinstance(value, bool):
        raise ValueError(f"expected bool, got {value!r}")


ADVENTURE_CONFIG_SCHEMA = SubsystemSchema(
    subsystem="adventure",
    bindings=(),
    settings=(
        SettingSpec(
            name="members_can_start",
            value_type=bool,
            default=DEFAULT_MEMBERS_CAN_START,
            settings_key=ADVENTURE_MEMBERS_CAN_START,
            capability_required="adventure.settings.configure",
            hint=(
                "Lets every member start an adventure. Off: only staff can. "
                "Everybody can still join one."
            ),
            validator=_validate_bool,
        ),
        SettingSpec(
            name="ai_storyteller",
            value_type=bool,
            default=DEFAULT_AI_STORYTELLER,
            settings_key=ADVENTURE_AI_STORYTELLER,
            capability_required="adventure.settings.configure",
            hint=(
                "Lets the AI tell in its own words what happened, and lets players "
                "type what they do or have a new story written. The dice and the "
                "rules stay the same. Needs AI to be on in this server (!ai), and "
                "sends the story and what players type to the AI provider, without "
                "names."
            ),
            validator=_validate_bool,
        ),
    ),
    resource_requirements=(),
    version=1,
)


def register_schemas() -> None:
    """Register the adventure subsystem schema. Idempotent."""
    from core.runtime import subsystem_schema

    subsystem_schema.register(ADVENTURE_CONFIG_SCHEMA)


__all__ = ["ADVENTURE_CONFIG_SCHEMA", "register_schemas"]
