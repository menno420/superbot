"""The picture above a quiz: the topic, how far it is, and the score.

It repeats what the text says, so a quiz without pictures misses nothing. The
bytes are kept instead of a ``discord.File``: an edit that is tried again needs
a fresh file.
"""

from __future__ import annotations

import io
import logging
from collections.abc import Sequence
from typing import Any

import discord

from core.runtime import resources
from services import score_picture_service as pictures
from services.quiz import community, topics
from services.quiz.match import Match
from utils.score_pictures import PictureRow, render_quiz_banner, render_quiz_result
from views.quiz.render import plural

logger = logging.getLogger("bot.views.quiz")

FILENAME = "quiz.jpg"
_ON_RESULT = 6
_MARKS_FIT = 60  # bars on the result; an endless run can have more


def picture_parts(
    embed: discord.Embed,
    picture: bytes | None,
) -> tuple[discord.Embed | None, discord.File | None]:
    """The embed that shows the picture, and its file."""
    if picture is None:
        return None, None
    top = discord.Embed(color=embed.color).set_image(url=f"attachment://{FILENAME}")
    return top, discord.File(io.BytesIO(picture), filename=FILENAME)


def edit_fields(embed: discord.Embed, picture: bytes | None) -> dict[str, Any]:
    """What an edit needs; without a picture the one before it goes away."""
    top, file = picture_parts(embed, picture)
    if top is None or file is None:
        return {"embed": embed, "attachments": []}
    return {"embeds": [top, embed], "attachments": [file]}


def _title(topic: str) -> str:
    if community.is_community(topic):
        return community.title(topic)
    found = topics.TOPICS.get(topic)
    return found.label if found else topics.MIXED_LABEL


def banner(
    match: Match,
    style: str,
    score: str,
    *,
    marks: Sequence[bool | None] = (),
) -> bytes | None:
    """The banner for the round that is on the screen; quick to draw."""
    topic = match.current.question.topic
    scene = pictures.scene_for(style, topics.scene(topic))
    if scene is None:
        return None
    total = match.length if match.mode.uses_length and not match.tiebreaks else 0
    if total == 1:  # trivia: one question has no progress
        total = 0
    progress = (
        "Tiebreak"
        if match.tiebreaks
        else match.mode.label
        if match.mode.uses_length and match.length == 1
        else f"Question {match.asked} of {total}"
        if total
        else f"Question {match.asked}"
    )
    try:
        return render_quiz_banner(
            _title(topic),
            progress,
            score,
            scene,
            marks=marks,
            total=total,
        )
    except Exception:  # noqa: BLE001 — a quiz goes on without its picture
        logger.exception("quiz: banner failed")
        return None


async def solo_result(
    user: discord.abc.User,
    match: Match,
    topic: str,
    style: str,
    marks: Sequence[bool | None],
) -> bytes | None:
    """The score somebody can show to others."""
    player = match.players[user.id]
    scene = pictures.scene_for(style, topics.scene(topic))
    if scene is None or not player.asked:
        return None
    face = await pictures.avatar(user)
    return await pictures.draw(
        lambda: render_quiz_result(
            user.display_name,
            f"{player.correct} of {player.asked} right",
            f"{_title(topic)} · {match.mode.label}",
            scene,
            avatar=face,
            marks=marks if len(marks) <= _MARKS_FIT else (),
            note=(
                f"Best streak: {player.best_streak} in a row"
                if player.best_streak >= 3
                else ""
            ),
        ),
    )


async def group_result(
    guild: discord.Guild,
    match: Match,
    topic: str,
    style: str,
) -> bytes | None:
    """The podium of a duel or a channel quiz."""
    scene = pictures.scene_for(style, topics.scene(topic))
    standings = match.standings()
    if scene is None or not any(s.player.points for s in standings):
        return None
    return await pictures.ranking(
        guild,
        f"{_title(topic)} · {match.mode.label}",
        [
            (
                s.player.user_id,
                PictureRow(
                    s.place,
                    resources.member_display(guild, s.player.user_id),
                    plural(s.player.points, "point", "points"),
                ),
            )
            for s in standings[:_ON_RESULT]
        ],
        scene,
    )
