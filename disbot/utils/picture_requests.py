"""Does somebody clearly ask for a new picture?

Only a plain request ("make me a picture of a castle") counts. Everything else is
left to the model, which may still use the tool when the words ask for a picture in
another way.
"""

from __future__ import annotations

import re

_ASKS = re.compile(
    r"\b(?:make|create|generate|draw|paint|imagine|maak|teken|genereer|schilder)\b"
    r".{0,40}?"
    r"\b(?:picture|image|pic|drawing|painting|illustration|photo|wallpaper"
    r"|plaatje|afbeelding|tekening|schilderij|illustratie|foto)\b"
    r"\s+(?:of|with|where|showing|van|met|waar)\b",
    re.IGNORECASE | re.DOTALL,
)
_ABOUT = re.compile(
    r"\b(?:how|why|explain|code|script|not|never|don'?t|did|hoe|waarom|niet|geen)\b",
    re.IGNORECASE,
)


_WITHDRAWN = re.compile(
    r"\b(?:cancel(?: that| it)?|never mind|nevermind|laat maar|annuleer|"
    r"toch niet|do not (?:draw|generate|make|create)|don['’]?t (?:draw|generate|make|create)|"
    r"maak geen|teken geen)\b",
    re.IGNORECASE,
)
_MOTION = re.compile(
    r"\b(?:into|to|naar|tot|generate|create|make|maak|genereer)\s+"
    r"(?:(?:a|an|een)\s+)?(?:(?:five|vijf|\d+)[ -](?:seconds?|seconden|s)\s+)?"
    r"(?:video|gif|animation|filmpje|animatie)\b"
    r"(?![ -](?:game|thumbnail|cover|poster|still|camera|icon)\b)",
    re.IGNORECASE,
)


def picture_blocked(text: str) -> bool:
    """Avoid a paid still when the request was withdrawn or asks for motion."""
    return bool(_WITHDRAWN.search(text) or _MOTION.search(text))


def asks_for_picture(text: str) -> bool:
    """True for "make a picture of a cat", False for "how do I make a picture of it"."""
    return (
        bool(_ASKS.search(text))
        and not _ABOUT.search(text)
        and not picture_blocked(text)
    )
