"""Every feature has one card, and the card tells the truth about it."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from utils import feature_cards
from utils.subsystem_registry import SUBSYSTEMS

_ROOT = Path(__file__).resolve().parents[3]
_LOADED = json.loads(feature_cards.CARDS_FILE.read_text(encoding="utf-8"))
CARDS = feature_cards.cards()

#: Names a feature had before; search still knows them.
_OLD_NAMES = (
    "Karma", "Automod", "Server Security", "Image moderation", "Server Logging",
    "Server Counters", "Deathmatch", "BTD6 Assistant", "Project Moon", "AI Platform",
    "Settings Manager",
)


def test_every_feature_has_a_card_and_every_card_a_feature():
    assert set(CARDS) == set(SUBSYSTEMS)


def test_a_card_is_complete():
    names = [card.name for card in CARDS.values()]
    assert len(set(names)) == len(names)
    for key, card in CARDS.items():
        assert card.section in _LOADED["sections"], key
        assert card.stage is None or card.stage in feature_cards.STAGES, key
        assert card.name and card.emoji and card.text.endswith("."), key
        assert len(card.text) <= 110, key
        assert bool(card.why_trial) is (card.stage == feature_cards.TRIAL), key
        assert all(stage in feature_cards.STAGES for _, stage in card.parts), key


def test_only_a_signed_feature_is_ready():
    for key, card in CARDS.items():
        signed = bool(re.fullmatch(r"\d{4}-\d\d-\d\d", card.signed))
        assert signed is (card.stage == feature_cards.READY), key


def test_the_command_to_start_with_exists():
    """The first words of ``start`` are a command with a text of its own."""
    texts = json.loads(
        (_ROOT / "disbot/data/json/command_texts.json").read_text(encoding="utf-8")
    )
    known = set(texts["texts"]) | set(texts["slash"])
    for key, card in CARDS.items():
        assert card.start.startswith("!"), key
        words = card.start[1:].split()
        assert words[0] in known or " ".join(words[:2]) in known, (key, card.start)


def test_the_bot_calls_a_feature_what_its_card_says():
    for key, card in CARDS.items():
        assert SUBSYSTEMS[key]["display_name"] == (card.menu or card.name)
        assert SUBSYSTEMS[key]["description"].startswith(card.text)
        assert ("Trial" in SUBSYSTEMS[key]["description"]) is (card.stage == "trial")


def test_the_old_name_still_finds_it():
    from services.task_finder import find

    for words, key in {
        "karma": "karma", "automod": "automod", "deathmatch": "deathmatch",
        "project moon": "project_moon", "raids": "security", "reputatie": "karma",
        "vissen": "fishing", "kippen": "farm",
    }.items():
        assert any(entry.subsystem == key for entry in find(words)), words


def test_no_screen_uses_an_old_name_as_its_title():
    """Titles, buttons and field names; running text may still say "karma"."""
    old = re.compile(rf"\b({'|'.join(_OLD_NAMES)})\b")
    found = []
    for folder in ("cogs", "views", "services"):
        for path in (_ROOT / "disbot" / folder).rglob("*.py"):
            if "ux_lab" in path.parts:
                continue  # made-up screens for builders
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.keyword) and node.arg in ("title", "label", "name"):
                    said = " ".join(
                        part.value
                        for part in ast.walk(node.value)
                        if isinstance(part, ast.Constant) and isinstance(part.value, str)
                    )
                    if old.search(said):
                        found.append(f"{path.name}:{node.value.lineno} {said}")
    assert found == []


def test_the_websites_have_the_same_cards():
    """Fails when somebody changes a card without ``export_dashboard_data.py``."""
    panel = json.loads(
        (_ROOT / "dashboard/data/feature_cards.json").read_text(encoding="utf-8")
    )["cards"]
    site = json.loads((_ROOT / "botsite/data/site.json").read_text(encoding="utf-8"))
    public = {entry["key"]: entry for entry in site["catalogue"]}
    assert set(panel) == set(public) == set(CARDS)
    for key, card in CARDS.items():
        assert (panel[key]["name"], panel[key]["stage"]) == (card.name, card.stage)
        entry = public[key]
        assert (entry["display_name"], entry["section"]) == (card.name, card.section)
        assert entry["description"] == card.text


def test_the_public_site_does_not_say_what_waits_for_the_owner():
    site = (_ROOT / "botsite/data/site.json").read_text(encoding="utf-8")
    entries = json.loads(site)["catalogue"]
    assert {entry["stage"] for entry in entries} <= {"", "trial", "ready"}
    assert {part["stage"] for entry in entries for part in entry["parts"]} <= {"trial"}
