"""One card per feature: its name, section, stage and text.

The cards live in ``data/json/feature_cards.json``, keyed by the feature's key in
:mod:`utils.subsystem_registry`, which takes the name, emoji and text from here. The
website and the control panel get the same cards through
``scripts/export_dashboard_data.py``.

A stage is information. It switches nothing on or off.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

CARDS_FILE = (
    Path(__file__).resolve().parents[1] / "data" / "json" / "feature_cards.json"
)

READY = "ready"
UNSIGNED = "unsigned"
TRIAL = "trial"
MAKING = "making"
STAGES = frozenset({READY, UNSIGNED, TRIAL, MAKING})


@dataclass(frozen=True)
class FeatureCard:
    key: str
    name: str
    emoji: str
    section: str
    #: ``None`` for a menu or a tool.
    stage: str | None
    text: str
    #: The command to begin with, with an example of what goes after it.
    start: str
    #: Extra words to find it by: old names, everyday words, Dutch.
    words: str
    why_trial: str = ""
    #: The title and emoji where this feature is also a menu with others in it.
    menu: str = ""
    menu_emoji: str = ""
    #: ``(name, stage)`` of parts that are not as far as the feature.
    parts: tuple[tuple[str, str], ...] = ()
    #: The day the owner signed it, for ``ready``.
    signed: str = ""


@lru_cache(maxsize=1)
def cards() -> dict[str, FeatureCard]:
    """Every card. A broken file stops the start of the bot, as the registry does."""
    loaded = json.loads(CARDS_FILE.read_text(encoding="utf-8"))["cards"]
    return {
        key: FeatureCard(
            key=key,
            **{
                **card,
                "parts": tuple(
                    (part["name"], part["stage"]) for part in card.get("parts", ())
                ),
            },
        )
        for key, card in loaded.items()
    }


def described(card: FeatureCard) -> str:
    """The text for a menu; a trial says so."""
    return f"{card.text} · Trial" if card.stage == TRIAL else card.text


def feature_name(key: str) -> str:
    """What the feature is called, also when it has a menu with another title."""
    card = cards().get(key)
    return card.name if card is not None else key.replace("_", " ").capitalize()


__all__ = [
    "CARDS_FILE",
    "MAKING",
    "READY",
    "STAGES",
    "TRIAL",
    "UNSIGNED",
    "FeatureCard",
    "cards",
    "described",
    "feature_name",
]
