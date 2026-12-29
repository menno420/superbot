"""Quiz subsystem schema — what a server can change (``!settings`` → Quiz)."""

from __future__ import annotations

from core.runtime.subsystem_schema import SettingSpec, SubsystemSchema
from services.quiz.community import check_channels
from services.quiz.config import (
    DEFAULT_MEMBERS_CAN_HOST,
    DEFAULT_QUESTION_SECONDS,
    MAX_QUESTION_SECONDS,
    MIN_QUESTION_SECONDS,
    check_topics_off,
)
from services.quiz.topics import TOPICS
from utils.settings_keys import (
    QUIZ_COMMUNITY_CHANNELS,
    QUIZ_MEMBERS_CAN_HOST,
    QUIZ_QUESTION_SECONDS,
    QUIZ_TOPICS_OFF,
)

_QUIZ_CAPABILITY = "quiz.settings.configure"


def _validate_bool(value: object) -> None:
    if not isinstance(value, bool):
        raise ValueError(f"expected bool, got {value!r}")


def _validate_seconds(value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"expected int, got {value!r}")
    if not (MIN_QUESTION_SECONDS <= value <= MAX_QUESTION_SECONDS):
        raise ValueError(
            f"must be between {MIN_QUESTION_SECONDS} and {MAX_QUESTION_SECONDS}",
        )


QUIZ_SETTINGS: tuple[SettingSpec, ...] = (
    SettingSpec(
        name="members_can_host",
        value_type=bool,
        default=DEFAULT_MEMBERS_CAN_HOST,
        settings_key=QUIZ_MEMBERS_CAN_HOST,
        capability_required=_QUIZ_CAPABILITY,
        hint=(
            "Lets every member start a quiz for the whole channel. Off: only "
            "staff can. Playing alone and challenging one member always work."
        ),
        validator=_validate_bool,
    ),
    SettingSpec(
        name="question_seconds",
        value_type=int,
        default=DEFAULT_QUESTION_SECONDS,
        settings_key=QUIZ_QUESTION_SECONDS,
        capability_required=_QUIZ_CAPABILITY,
        hint=(
            "How long players have to answer a question on Normal (seconds, "
            f"{MIN_QUESTION_SECONDS}–{MAX_QUESTION_SECONDS}). Easy gives half as much "
            "more, Hard gives 40% less."
        ),
        validator=_validate_seconds,
        input_hint="numeric_presets",
        presets=(10, 20, 30, 45),
    ),
    SettingSpec(
        name="topics_off",
        value_type=str,
        default="",
        settings_key=QUIZ_TOPICS_OFF,
        capability_required=_QUIZ_CAPABILITY,
        hint=(
            "Topics that are turned off here, with commas between them: "
            + ", ".join(TOPICS)
            + ". Easier with a menu: `!quizadmin`."
        ),
        validator=check_topics_off,
    ),
    SettingSpec(
        name="community_channels",
        value_type=str,
        default="",
        settings_key=QUIZ_COMMUNITY_CHANNELS,
        capability_required=_QUIZ_CAPABILITY,
        hint=(
            "Channels where quizzes written by members may be played. Empty: "
            "community quizzes are off. Easier with a menu: `!quizadmin`."
        ),
        validator=check_channels,
    ),
)

QUIZ_CONFIG_SCHEMA = SubsystemSchema(
    subsystem="quiz",
    bindings=(),
    settings=QUIZ_SETTINGS,
    resource_requirements=(),
    version=1,
)


def register_schemas() -> None:
    """Register the quiz subsystem schema. Idempotent."""
    from core.runtime import subsystem_schema

    subsystem_schema.register(QUIZ_CONFIG_SCHEMA)


__all__ = ["QUIZ_CONFIG_SCHEMA", "QUIZ_SETTINGS", "register_schemas"]
