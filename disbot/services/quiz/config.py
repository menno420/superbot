"""What a server chose for its quizzes, and the defaults."""

from __future__ import annotations

from dataclasses import dataclass

from services import score_picture_service as pictures
from services.quiz import community
from services.quiz.match import Mode
from services.quiz.topics import TOPICS

SUBSYSTEM = "quiz"

DEFAULT_MEMBERS_CAN_HOST = True
DEFAULT_QUESTION_SECONDS = 20
MIN_QUESTION_SECONDS = 10
MAX_QUESTION_SECONDS = 60
DEFAULT_LENGTH = 10

MIN_PLAYERS = 2
MAX_PLAYERS = 50
MAX_GROUP_QUIZZES = 3  # running at the same time in one server
SPARE_QUESTIONS = 3  # for tiebreaks


@dataclass(frozen=True)
class QuizPolicy:
    """The effective settings of one server."""

    members_can_host: bool = DEFAULT_MEMBERS_CAN_HOST
    question_seconds: int = DEFAULT_QUESTION_SECONDS
    topics: tuple[str, ...] = tuple(TOPICS)
    style: str = pictures.AUTO  # the background, shared with the leaderboards
    community_channels: tuple[int, ...] = ()  # empty: community quizzes are off


def parse_topics_off(raw: object) -> frozenset[str]:
    """The turned-off topics in a stored value; unknown names are ignored."""
    parts = {part.strip() for part in str(raw or "").split(",")}
    return frozenset(parts & set(TOPICS))


def check_topics_off(raw: object) -> None:
    """Refuse a value that names an unknown topic or leaves nothing to play."""
    if not isinstance(raw, str):
        raise ValueError("expected text")
    parts = {part.strip() for part in raw.split(",") if part.strip()}
    unknown = parts - set(TOPICS)
    if unknown:
        raise ValueError(
            f"unknown topic {', '.join(sorted(unknown))}; "
            f"choose from {', '.join(TOPICS)}",
        )
    if parts == set(TOPICS):
        raise ValueError("at least one topic must stay on")


async def load_policy(guild_id: int) -> QuizPolicy:
    from services.settings_resolution import resolve_value

    off = parse_topics_off(await resolve_value(guild_id, SUBSYSTEM, "topics_off", ""))
    return QuizPolicy(
        members_can_host=bool(
            await resolve_value(
                guild_id,
                SUBSYSTEM,
                "members_can_host",
                DEFAULT_MEMBERS_CAN_HOST,
            ),
        ),
        question_seconds=int(
            await resolve_value(
                guild_id,
                SUBSYSTEM,
                "question_seconds",
                DEFAULT_QUESTION_SECONDS,
            ),
        ),
        topics=tuple(key for key in TOPICS if key not in off),
        style=await pictures.load_style(guild_id),
        community_channels=community.parse_channels(
            await resolve_value(guild_id, SUBSYSTEM, "community_channels", ""),
        ),
    )


def questions_needed(mode: Mode, length: int) -> int:
    """How many questions to draw, spare ones for a tiebreak included."""
    return (length if mode.uses_length else mode.max_questions) + SPARE_QUESTIONS
