"""Fixed answers to "what is the current race / boss / odyssey / CT?".

The stored index holds past, running and planned events side by side. Asked in the
live test of 2026-12-23, the model listed five races as running and refused to name
the boss. The dates decide, so code answers.
"""

from __future__ import annotations

import re

from services import btd6_live_query_service
from services.btd6_live_query_service import ActiveEventHeadline

_KINDS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("btd6_race", "race", re.compile(r"\braces?\b", re.I)),
    ("btd6_boss", "boss", re.compile(r"\bboss(?:es)?\b", re.I)),
    ("btd6_odyssey", "odyssey", re.compile(r"\bodysse?ys?\b|\bodysseys\b", re.I)),
    (
        "btd6_ct",
        "Contested Territory",
        re.compile(r"\bct\b|\bcontested territor(?:y|ies)\b", re.I),
    ),
)
_EVENTS_RE = re.compile(r"\bevents?\b", re.I)
_NOW_RE = re.compile(
    r"\bcurrent(?:ly)?\b|\bright now\b|\bnow\b|\btoday\b|\bthis week\b|\bactive\b"
    r"|\blive\b|\brunning\b|\bongoing\b",
    re.I,
)
_NEXT_RE = re.compile(r"\bnext\b|\bupcoming\b|\bcoming up\b", re.I)
# A question about something inside the event is not "which event is it".
_DETAIL_RE = re.compile(
    r"\bleader\w*\b|\bboards?\b|\bscores?\b|\btimes?\b|\bwon\b|\bwinn\w*\b|\bbanned\b"
    r"|\bbans?\b|\ballowed\b|\bmaps?\b|\brules?\b|\brelics?\b|\btiles?\b|\bteams?\b"
    r"|\bhp\b|\bhealth\b|\btiers?\b|\bimmun\w*\b|\bbeat\b|\bbest\b|\bstrateg\w*\b"
    r"|\btowers?\b|\bhero(?:es)?\b|\bmodes?\b|\brounds?\b|\brewards?\b|\bprevious\b"
    r"|\blast\b|\bpast\b|\bhow (?:do|can|to|many|much)\b|\bwhy\b|\bcash\b|\bmodifiers?\b",
    re.I,
)
_MENTION_RE = re.compile(r"<@[!&]?\d+>")
_MAX_WORDS = 12


def _name(event: ActiveEventHeadline) -> str:
    # The index names a boss by type and number ("Lych63"), and a CT by a code.
    if event.entity_kind == "btd6_boss":
        return re.sub(r"\d+$", "", event.name) or event.name
    return event.name


def _when(stamp_ms: int) -> str:
    return f"<t:{stamp_ms // 1000}:R>"


def _title(word: str, label: str, event: ActiveEventHeadline) -> str:
    # A Contested Territory has only a code, which says nothing to a player.
    if event.entity_kind == "btd6_ct":
        return f"{word} {label}"
    return f"{word} {label}: **{_name(event)}**"


def _line(
    label: str,
    running: list[ActiveEventHeadline],
    upcoming: list[ActiveEventHeadline],
    *,
    want_next: bool,
) -> str:
    if running and not want_next:
        return " ".join(
            f"{_title('Current', label, event)}, ends {_when(event.end_ms or 0)}."
            for event in running
        )
    parts = [] if want_next else [f"No {label} is running right now."]
    if upcoming:
        event = upcoming[0]
        starts = _when(event.start_ms or 0)
        parts.append(f"{_title('Next', label, event)}, starts {starts}.")
    elif want_next:
        parts.append(f"No next {label} has been announced yet.")
    return " ".join(parts)


async def current_event_reply(text: str) -> str | None:
    """Which event runs now (or comes next), or ``None`` for any other question."""
    text = _MENTION_RE.sub(" ", text or "")
    if len(text.split()) > _MAX_WORDS or _DETAIL_RE.search(text):
        return None
    want_next = bool(_NEXT_RE.search(text))
    if not want_next and not _NOW_RE.search(text):
        return None
    wanted = [(kind, label) for kind, label, cue in _KINDS if cue.search(text)]
    if not wanted:
        if not _EVENTS_RE.search(text):
            return None
        wanted = [(kind, label) for kind, label, _cue in _KINDS]
    kinds = tuple(kind for kind, _label in wanted)
    running = await btd6_live_query_service.get_active_events(kinds)
    upcoming = await btd6_live_query_service.get_upcoming_events(kinds)
    # Without a date the index cannot say what runs now.
    dated = [event for event in running if event.end_ms]
    if not dated and not upcoming:
        return None
    lines = [
        _line(
            label,
            [event for event in dated if event.entity_kind == kind],
            [event for event in upcoming if event.entity_kind == kind],
            want_next=want_next,
        )
        for kind, label in wanted
    ]
    if len(lines) > 1:
        lines = [f"• {line}" for line in lines]
    return "\n".join([*lines, "_(From Ninja Kiwi's event data.)_"])


__all__ = ["current_event_reply"]
