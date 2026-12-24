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


def asks_for_picture(text: str) -> bool:
    """True for "make a picture of a cat", False for "how do I make a picture of it"."""
    return bool(_ASKS.search(text)) and not _ABOUT.search(text)
