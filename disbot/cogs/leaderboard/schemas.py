"""Leaderboard subsystem schema: how rankings and quizzes look here."""

from __future__ import annotations

from core.runtime.subsystem_schema import SettingSpec, SubsystemSchema
from services.score_picture_service import AUTO, CAPABILITY, SETTING, STYLES
from utils.settings_keys import LEADERBOARD_PICTURE_STYLE


def _validate_style(value: object) -> None:
    if value not in STYLES:
        raise ValueError(f"choose from {', '.join(STYLES)}")


LEADERBOARD_SETTINGS: tuple[SettingSpec, ...] = (
    SettingSpec(
        name=SETTING,
        value_type=str,
        default=AUTO,
        settings_key=LEADERBOARD_PICTURE_STYLE,
        capability_required=CAPABILITY,
        hint=(
            "The background of rankings and quizzes. auto: every board and topic "
            "has its own; bars: plain bars; none: no pictures. With examples: "
            "press Style under a leaderboard."
        ),
        validator=_validate_style,
        allowed_values=STYLES,
    ),
)

LEADERBOARD_CONFIG_SCHEMA = SubsystemSchema(
    subsystem="leaderboard",
    bindings=(),
    settings=LEADERBOARD_SETTINGS,
    resource_requirements=(),
    version=1,
)


def register_schemas() -> None:
    """Register the leaderboard subsystem schema. Idempotent."""
    from core.runtime import subsystem_schema

    subsystem_schema.register(LEADERBOARD_CONFIG_SCHEMA)


__all__ = ["LEADERBOARD_CONFIG_SCHEMA", "LEADERBOARD_SETTINGS", "register_schemas"]
