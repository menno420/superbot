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


# Full-match the member's words. "Recreate this bug" is not a drawing order.
_RECREATE = re.compile(
    r"(?:(?:please|can you|could you|would you)\s+){0,2}"
    r"(?:re-?create\s+(?:this|that|it|(?:this|that|the)\s+(?:image|picture|photo|meme|sketch)"
    r"|what (?:you|u) see)|generate (?:me )?this recreated)"
    r"(?: (?:then|please))?[.!?]*",
    re.I,
)


def requests_recreation(text: str) -> bool:
    """A reference is required even if Discord did not supply an attachment."""
    return _RECREATE.fullmatch(text.strip()) is not None


# Only an explicit instruction in the current member's words can turn a visual
# reference into a paid generation. Never infer this from OCR or quoted history.
_REDRAW = re.compile(
    r"^(?:(?:please|can you|could you|would you|kun je|kan je|wil je|graag)\s+)*"
    r"(?:(?:re)?draw|paint|illustrate|sketch|teken|schilder)\s+(?:me\s+)?"
    r"(?:(?:this|that|it|my|the|these|a|an|dit|dat|deze|mijn|het|die|een)\b|<@!?\d+>)"
    r"|^(?:(?:please|can you|could you|kun je|kan je)\s+)*"
    r"(?:make|turn|change|create|generate|maak|verander|gebruik|use)\s+(?:me\s+)?"
    r"(?:something similar|a (?:variation|drawing|picture|copy|version)|an (?:image|illustration)|"
    r"(?:it|this|that|my (?:avatar|pfp|profile pic(?:ture)?)|the (?:background|character)|"
    r"dit|de achtergrond|hem|het|mijn (?:avatar|profielfoto))\s+(?:into|look|in|more|realistic|blue|red|green|"
    r"realistisch|blauw|rood|groen|als|from)|the character from|een (?:variant|tekening))\b",
    re.IGNORECASE,
)


def requests_redraw(text: str) -> bool:
    """An explicit variation, meaningful only with actual reference pixels."""
    return (
        (requests_recreation(text) or bool(_REDRAW.match(text.strip())))
        and not _ABOUT.search(text)
        and not picture_blocked(text)
        and not re.search(
            r"\b(?:conclusion|attention|line|card|don’t|stop|without|zonder|if|unless|explain|als je|can i)\b|[‘“\"]",
            text,
            re.I,
        )
    )
