"""Single-use public references for an isolated research turn.

No client, credentials, autonomous requests or paid path. A future adapter
must verify the original publication and date, disallow redirects and retries,
and obtain separate funding approval before any billable implementation.
Never pass a member message, history, attachment or generated query here.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

from core.runtime import usage

_TIMEOUT = 4.0
_LIMIT = 3

# The only outbound payload is the reviewed, fixed string. Links have a
# constrained grammar even after the host, to exclude free text and tracking.
_TOPICS = {
    "btd6_updates": (
        "site:store.steampowered.com/news/app/960090 Bloons TD 6 patch notes",
        re.compile(
            r"https://store\.steampowered\.com/news/app/960090/view/[0-9]{1,20}"
        ),
    ),
    "python_releases": (
        "site:www.python.org/downloads/release Python 3 stable release",
        re.compile(r"https://www\.python\.org/downloads/release/python-3[0-9]{2,5}/"),
    ),
}


@dataclass(frozen=True)
class Access:
    """Fresh decision for this member, guild and explicitly selected topic."""

    topic: str
    server_enabled: bool = False
    member_allowed: bool = False
    user_requested: bool = False
    provider_consented: bool = False
    local_sufficient: bool = True
    funding_approved: bool = False
    # All fees including content and hosted tools. Unknown or paid stays off.
    verified_max_fee_micro: int | None = None

    def allows(self) -> bool:
        return (
            type(self.topic) is str
            and self.topic in _TOPICS
            and self.server_enabled is True
            and self.member_allowed is True
            and self.user_requested is True
            and self.provider_consented is True
            and self.local_sufficient is False
            and self.funding_approved is True
            and type(self.verified_max_fee_micro) is int
            and self.verified_max_fee_micro == 0
        )


@dataclass(frozen=True)
class Source:
    url: str
    published: date


Lookup = Callable[[str, int], Awaitable[tuple[Source, ...]]]


def _references(topic: str, hits: tuple[Source, ...]) -> list[dict[str, str]]:
    """Return only dated publisher links. Drop the entire batch on ambiguity."""
    if type(hits) is not tuple or not 1 <= len(hits) <= _LIMIT:
        return []
    pattern = _TOPICS[topic][1]
    today = datetime.now(timezone.utc).date()
    seen: set[str] = set()
    for hit in hits:
        if (
            type(hit) is not Source
            or type(hit.url) is not str
            or not pattern.fullmatch(hit.url)
            or hit.url in seen
            or type(hit.published) is not date
            or not date(2000, 1, 1) <= hit.published <= today
        ):
            return []
        seen.add(hit.url)
    return [
        {"url": hit.url, "published": hit.published.isoformat()}
        for hit in sorted(hits, key=lambda hit: hit.published, reverse=True)
    ]


class ResearchTurn:
    """Bind one trusted decision reader and one zero-fee lookup per turn."""

    def __init__(
        self, access: Callable[[], Access], lookup: Lookup | None = None
    ) -> None:
        self._access = access
        self._lookup = lookup
        self._used = False
        self._decision = self._read()

    def _read(self) -> Access | None:
        try:
            current = self._access()
            if self._lookup and type(current) is Access and current.allows():
                return current
        except Exception:
            return None
        return None

    def available(self) -> bool:
        if self._used or self._decision is None:
            return False
        if self._read() != self._decision:
            # Revocation or a failed read retires this binding permanently.
            self._used = True
            return False
        return True

    async def lookup(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """Consume once before awaiting, including on timeout or cancellation."""
        with usage.observe("stage", "ai.research.references") as event:
            if (
                type(arguments) is not dict
                or arguments
                or not self.available()
                or self._lookup is None
                or self._decision is None
            ):
                event.outcome = "denied"
                return {"error": "research_denied"}
            self._used = True
            topic = self._decision.topic
            try:
                hits = await asyncio.wait_for(
                    self._lookup(_TOPICS[topic][0], _LIMIT), timeout=_TIMEOUT
                )
                if self._read() != self._decision:
                    event.outcome = "denied"
                    return {"error": "research_denied"}
                sources = _references(topic, hits)
            except (TimeoutError, asyncio.TimeoutError):
                event.outcome = "timeout"
                return {"error": "research_timeout"}
            except Exception:
                event.outcome = "error"
                return {"error": "research_unavailable"}
            if not sources:
                event.outcome = "unavailable"
                return {"error": "research_unavailable"}
            return {"references": sources}
