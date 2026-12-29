"""``!help`` and the website say the same about a command."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from utils.command_texts import SLASH_LIMIT, TEXTS_FILE, command_text, slash_text

SITE_JSON = Path(__file__).resolve().parents[3] / "botsite" / "data" / "site.json"
_DATA = json.loads(TEXTS_FILE.read_text(encoding="utf-8"))


def _cmd(name: str, doc: str | None = "Own words.") -> SimpleNamespace:
    return SimpleNamespace(qualified_name=name, help=doc)


def test_a_listed_command_uses_the_plain_text():
    assert command_text(_cmd("purge-me-not")) == "Own words."
    assert command_text(_cmd("balance")) == _DATA["texts"]["balance"]


def test_a_command_without_any_text_says_so():
    assert command_text(_cmd("purge-me-not", None)) == "No description."


def test_details_add_the_options_only_when_asked():
    more = _DATA["more"]["loadout"]
    assert more not in command_text(_cmd("loadout"))
    assert more in command_text(_cmd("loadout"), details=True)


def test_examples_follow_the_prefix_of_the_server():
    text = command_text(_cmd("sell"), "?")
    assert "?sell diamond 5" in text
    assert "!" not in text


def test_every_text_is_for_a_real_command_and_reaches_the_website():
    site = {
        " ".join(x for x in (c["parent"], c["name"]) if x): c["text"]
        for c in json.loads(SITE_JSON.read_text(encoding="utf-8"))["commands"]
    }
    assert {name: site.get(name) for name in _DATA["texts"]} == _DATA["texts"]
    assert set(_DATA["more"]) <= set(_DATA["texts"])


def test_the_texts_fit_in_a_help_message():
    # A list shows 24 commands in one message of at most 6,000 characters.
    assert max(map(len, _DATA["texts"].values())) <= 130
    assert max(map(len, _DATA["more"].values())) <= 500


def test_no_text_is_too_long_for_the_slash_menu():
    # Discord refuses the whole menu when one description is over 100 characters.
    for name in {**_DATA["texts"], **_DATA["slash"]}:
        assert len(slash_text(name) or "") <= SLASH_LIMIT
    assert all(slash_text(name) == text for name, text in _DATA["slash"].items())
    assert slash_text("cleanuphistory") is None  # 127 characters: keeps its own


def test_public_character_help_describes_progress_without_promising_wealth():
    for name in ("character", "minestats"):
        description = command_text(_cmd(name), details=True).lower()
        assert "character" in description
        assert not any(word in description for word in ("coins", "wealth", "wallet"))
    assert "deeds" in command_text(_cmd("character")).lower()
