"""Adventure subsystem schema — what a server can change (``!settings``)."""

from __future__ import annotations

from core.runtime.subsystem_schema import SettingSpec, SubsystemSchema
from services.adventure.config import (
    DEFAULT_AI_STORYTELLER,
    DEFAULT_MEMBERS_CAN_START,
)
from services.adventure.modes import DEFAULT_PICTURE_LEVEL, DEFAULT_STORY_MODE
from services.ai_gateway import PictureLevel, StoryMode
from utils.settings_keys import (
    ADVENTURE_AI_STORYTELLER,
    ADVENTURE_MEMBERS_CAN_START,
    ADVENTURE_PICTURE_LEVEL,
    ADVENTURE_STORY_MODE,
)


def _validate_bool(value: object) -> None:
    if not isinstance(value, bool):
        raise ValueError(f"expected bool, got {value!r}")


_STORY_MODES = tuple(mode.value for mode in StoryMode)
_PICTURE_LEVELS = tuple(level.value for level in PictureLevel)


def _validate_story_mode(value: object) -> None:
    if value not in _STORY_MODES:
        raise ValueError(f"expected one of {_STORY_MODES}, got {value!r}")


def _validate_picture_level(value: object) -> None:
    if value not in _PICTURE_LEVELS:
        raise ValueError(f"expected one of {_PICTURE_LEVELS}, got {value!r}")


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
        SettingSpec(
            name="story_mode",
            value_type=str,
            default=DEFAULT_STORY_MODE.value,
            settings_key=ADVENTURE_STORY_MODE,
            capability_required="adventure.settings.configure",
            hint=(
                "How rough the AI's adventure stories may get: gentle for children, "
                "standard without blood, mature with blood and death, open for nearly "
                "anything. /adventuremode explains them."
            ),
            allowed_values=_STORY_MODES,
            validator=_validate_story_mode,
        ),
        SettingSpec(
            name="picture_level",
            value_type=str,
            default=DEFAULT_PICTURE_LEVEL.value,
            settings_key=ADVENTURE_PICTURE_LEVEL,
            capability_required="adventure.settings.configure",
            hint=(
                "How rough the bot's pictures may get, in adventures and with /imagine: "
                "gentle without fights, standard without blood, bold with some blood. "
                "Never gore."
            ),
            allowed_values=_PICTURE_LEVELS,
            validator=_validate_picture_level,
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
