"""Do these words ask to open something, or to change a setting?

:func:`asks_to_open` makes the AI use its menu tool for a plain "open the shop".
:func:`asks_to_change` decides whether the AI hears of its settings tool at all, and
looks only at the words of the person asking: a text of somebody else, however it is
worded, can never start a proposal.
"""

from __future__ import annotations

import re

_OPENS = re.compile(
    r"^(?:(?:can|could|will|kun|kan|wil)\s+(?:you|je|jij)\s+)?(?:please\s+)?"
    r"(?:open|show\s+me|laat)\b(?=.*(?:menu|panel|shop|store|setting|winkel|paneel"
    r"|instelling|inventory|farm|boerderij|games|spelletjes|profile|profiel))",
    re.IGNORECASE | re.DOTALL,
)
_CHANGES = re.compile(
    r"\b(?:set|change|turn|switch|enable|disable|update|edit|put|make|use|stop|start|post|give|let|want"
    r"|zet|verander|wijzig|schakel|stel|pas|maak|gebruik|doe|plaats|stuur|geef|laat|wil"
    r"|(?:aan|uit)?zetten|veranderen|wijzigen|instellen|aanpassen|(?:in|uit)schakelen"
    r"|on|off|aan|uit)\b",
    re.IGNORECASE,
)
_ASKS_HOW = re.compile(
    r"^\W*(?:how|why|what|where|who|when|which|hoe|waarom|wat|waar|wie|wanneer|welke?)\b",
    re.IGNORECASE,
)


_FENCE = re.compile(r"<<<\w+>>>")
_QUOTED = re.compile(
    r"[\"“„][^\"”“]*[\"”“]|^>.*$|```.*?```",
    re.MULTILINE | re.DOTALL,
)


def _words(text: str) -> str:
    """The person's own words: no fence, no quoted text, no name of the bot in front."""
    own = _QUOTED.sub(" ", _FENCE.sub(" ", text))
    named = re.compile(r"^\s*(?:<@!?\d+>|@\S+|superbot)[\s,:]*", re.IGNORECASE)
    return named.sub("", own).strip()


def asks_to_open(text: str) -> bool:
    """True for "open the shop", False for "how do I open the shop"."""
    own = _words(text)
    role_request = re.search(
        r"^(?:please )?(?:(?:make|build|create|maak)\b.*\bmenu\b.*(?:#|roles?|pick|choose|rollen)|"
        r"(?:use|gebruik) (?:buttons|dropdown|knoppen) (?:instead|on the role menu))",
        own,
        re.I,
    )
    return bool(_OPENS.search(own) or role_request)


def asks_to_change(text: str) -> bool:
    """True for "turn the welcome picture off", False for a question about it."""
    words = _words(text)
    return bool(_CHANGES.search(words)) and not _ASKS_HOW.search(words)
