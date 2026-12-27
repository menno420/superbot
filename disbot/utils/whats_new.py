"""News about SuperBot, from the changelog people already read on the website.

``data/json/whats_new.json`` is written by ``scripts/export_dashboard_data.py`` from
``docs/bot-changelog.md``. An entry without a mark for everyone is for staff only.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger("bot.utils.whats_new")

NEWS_FILE = Path(__file__).resolve().parents[1] / "data" / "json" / "whats_new.json"


@dataclass(frozen=True)
class News:
    date: str  # YYYY-MM-DD
    title: str
    kind: str  # feature, fix, improvement or ""
    summary: str
    everyone: bool
    #: Paragraphs and points after the first one.
    points: tuple[str, ...] = ()
    #: Keys of the feature cards it is about.
    features: tuple[str, ...] = ()

    @property
    def text(self) -> str:
        """All of it, with the points on lines of their own."""
        return "\n".join([self.summary, *(f"• {point}" for point in self.points)])

    @property
    def key(self) -> str:
        return f"{self.date} {self.title}"[:200]


@lru_cache(maxsize=1)
def _load() -> tuple[News, ...]:
    try:
        loaded = json.loads(NEWS_FILE.read_text(encoding="utf-8"))
        return tuple(
            News(
                date=str(entry["date"]),
                title=str(entry["title"]),
                kind=str(entry.get("kind", "")),
                summary=str(entry["summary"]),
                everyone=entry.get("audience") == "everyone",
                points=tuple(map(str, entry.get("points") or ())),
                features=tuple(map(str, entry.get("features") or ())),
            )
            for entry in loaded["news"]
        )
    except (OSError, ValueError, KeyError, TypeError):
        logger.exception("whats_new: could not read %s", NEWS_FILE)
        return ()


def news(*, staff: bool) -> tuple[News, ...]:
    """Newest first; without *staff* only what every member can use."""
    return tuple(item for item in _load() if staff or item.everyone)


__all__ = ["NEWS_FILE", "News", "news"]
