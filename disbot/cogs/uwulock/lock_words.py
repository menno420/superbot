"""Read the words typed after ``!speechlock add @member`` and ``!speechlock server``."""

from __future__ import annotations

import re
from collections.abc import Iterable

import discord

from utils.speech_styles import find_style


def read_lock_words(words: Iterable[str]) -> tuple[int | None, str | None]:
    """The length and style in ``words``, in either order.

    Raises :class:`ValueError` with a sentence for the person when a word is not
    understood or something is said twice. Never guesses a length.
    """
    minutes: int | None = None
    style: str | None = None
    typed = re.sub(r"\bpig[\s-]+latin\b", "piglatin", " ".join(words), flags=re.I)
    for word in typed.split():
        length = re.fullmatch(r"([0-9]{1,6})(m|min|mins|h)?", word.lower())
        if length is not None:
            if minutes is not None:
                raise ValueError("Give one length.")
            minutes = int(length[1]) * (60 if length[2] == "h" else 1)
        elif word.lower() in ("minute", "minutes", "min") and minutes is not None:
            continue
        elif (found := find_style(word)) is not None:
            if style is not None:
                raise ValueError("Give one style.")
            style = found
        else:
            shown = discord.utils.escape_markdown(word[:30])
            raise ValueError(f"I don't understand “{shown}”.")
    return minutes, style
