"""One changelog for the bot and the website: labels, whole text, right readers."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
_TEXT = (_ROOT / "docs" / "bot-changelog.md").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def export():
    path = _ROOT / "scripts" / "export_dashboard_data.py"
    spec = importlib.util.spec_from_file_location("_export_labels", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_entry_since_december_is_labelled(export):
    cards = export.load_feature_cards(_ROOT)["cards"]
    for entry in export.parse_bot_changelog(_TEXT):
        assert set(entry["features"]) <= set(cards), entry["title"]
        if entry["date"] >= "2026-12":
            assert entry["where"], f"say bot or website: {entry['title']}"
            assert entry["features"], f"say which feature: {entry['title']}"
            assert entry["kind"] and entry["summary"], entry["title"]


def test_an_unknown_place_is_a_mistake():
    """``> For everyone · bto · quiz`` would lose its place without a word."""
    for line in _TEXT.splitlines():
        if line.startswith("> For ") and "·" in line:
            _who, where, _features = (part.strip() for part in line[2:].split("·"))
            assert set(where.split(", ")) <= {"bot", "website"}, line


SAMPLE = """\
## 2026-12-26 — Two things (fix)

> For everyone · bot, website · quiz, xp

The first paragraph
goes on here.

- A **point**
  on two lines.
- Another.

A closing paragraph.

---

## 2026-12-25 — Only the site (feature)

> For everyone · website · channel

Members can look.

## 2026-12-24 — The panel (feature)

> For staff · website · channel

Staff can do more.

## 2026-06-01 — Old

Without a mark.
"""


def test_nothing_of_an_entry_is_lost(export):
    first = export.parse_bot_changelog(SAMPLE)[0]
    assert first["summary"] == "The first paragraph goes on here."
    assert first["points"] == ["A point on two lines.", "Another.", "A closing paragraph."]
    assert first["where"] == ["bot", "website"]
    assert first["features"] == ["quiz", "xp"]


def test_the_bot_leaves_out_what_is_only_on_the_website(export):
    titles = [entry["title"] for entry in export.parse_bot_news(SAMPLE)]
    assert titles == ["Two things", "The panel", "Old"]


def test_without_a_mark_it_is_for_staff(export):
    old = export.parse_bot_changelog(SAMPLE)[-1]
    assert (old["audience"], old["where"], old["features"]) == ("staff", [], [])


def test_the_committed_data_is_what_the_changelog_says(export):
    site = json.loads((_ROOT / "botsite/data/site.json").read_text(encoding="utf-8"))
    news = json.loads(
        (_ROOT / "disbot/data/json/whats_new.json").read_text(encoding="utf-8")
    )
    assert site["bot_changelog"] == export.parse_bot_changelog(_TEXT)
    assert news["news"] == export.parse_bot_news(_TEXT)
