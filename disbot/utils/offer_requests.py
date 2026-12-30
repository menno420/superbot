"""Do these words ask to open something, or to change a setting?

:func:`asks_to_open` makes the AI use its menu tool for a plain "open the shop".
:func:`asks_to_change` decides whether the AI hears of its settings tool at all, and
looks only at the words of the person asking: a text of somebody else, however it is
worded, can never start a proposal.
"""

from __future__ import annotations

import re
from typing import Any
from weakref import WeakValueDictionary

ROLE_TEXT_EDIT = re.compile(
    r"(?:change|set|wijzig|verander|zet) (?:the |de )?"
    r"(title|titel|description|beschrijving) (?:to|naar|op|in) (.+)",
    re.I,
)


# Weak ownership: the Discord editor controls lifetime and checks permission.
role_drafts: WeakValueDictionary[tuple[int, int, int], Any] = WeakValueDictionary()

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
        r"maak (?:een )?rollenmenu\b|"
        r"(?:use|gebruik) (?:buttons|dropdown|knoppen) (?:instead|on the role menu))",
        own,
        re.I,
    )
    return bool(_OPENS.search(own) or role_request)


def asks_to_change(text: str) -> bool:
    """True for "turn the welcome picture off", False for a question about it."""
    words = _words(text)
    return bool(_CHANGES.search(words)) and not _ASKS_HOW.search(words)


def role_words(text: str) -> tuple[str, list[str]]:
    """Keep double-quoted titles as data only, never as commands or role names."""
    titles: list[str] = []
    raw = text.replace("\0", " ")

    def literal(match: re.Match[str]) -> str:
        if match[0][0] in '"“„' and re.search(
            r"\b(?:title|titel)(?:\s+(?:to|naar|op|in))?\s*[:=]?\s*$",
            raw[: match.start()],
            re.I,
        ):
            titles.append(match[0][1:-1].strip())
            return "\0"
        return " "

    return _words(_QUOTED.sub(literal, raw)), titles


def role_style_edit(own: str) -> str | None:
    """Recognize a complete replacement instruction, never a list of role names."""
    if re.fullmatch(r"(?:please )?use a dropdown instead of buttons[.!]?", own, re.I):
        return "dropdown"
    if re.fullmatch(
        r"(?:please )?use buttons instead of (?:a )?dropdown[.!]?"
        r"|maak er knoppen van(?:,? maar verander verder niets)?[.!]?",
        own,
        re.I,
    ):
        return "button"
    return None


def role_revision(message: Any) -> bool:
    """Force only a narrowly worded edit of the author's current draft."""
    raw = getattr(message, "content", None)
    if not isinstance(raw, str):
        return False
    guild = getattr(message, "guild", None)
    if not guild or not role_drafts:
        return False
    draft = role_drafts.get((guild.id, message.channel.id, message.author.id))
    if draft is None or draft.is_finished() or draft.menu_id is not None:
        return False
    own, _ = role_words(raw)
    remove = re.fullmatch(
        r"(?:please )?(?:remove|drop|verwijder|haal) (.+?)(?: weg)?[.!]?", own, re.I
    )
    if remove:
        return any(r.name.casefold() == remove[1].casefold() for r in draft.draft.roles)
    return bool(
        role_style_edit(own)
        or ROLE_TEXT_EDIT.fullmatch(own)
        or re.fullmatch(
            r"(?:please )?(?:(?:change|switch|set|wijzig|verander|zet) "
            r"(?:(?:my|the|mijn|het) )?(?:(?:role menu|rollenmenu) )?(?:draft|concept) "
            r"(?:to|naar|op|in) (?:a |een )?(?:buttons?|dropdown|knoppen)"
            r"|(?:use|gebruik) (?:buttons?|dropdown|knoppen)(?: instead)?"
            r"|(?:let members pick up to|laat leden maximaal) \d+(?: kiezen)?)[.!]?",
            own,
            re.I,
        )
    )
