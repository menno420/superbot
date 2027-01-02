"""The words of the staff log: the same names as the control panel and the filters."""

import json
from pathlib import Path

import pytest

from services import change_words
from services.message_filters import FILTERS
from utils.action_words import RULES

REPO = Path(__file__).resolve().parents[3]


def test_the_names_of_settings_are_those_of_the_control_panel():
    """``scripts/export_dashboard_data.py`` copies them; this fails when nobody ran it."""
    plain = json.loads((REPO / "dashboard/data/plain_settings.json").read_text("utf-8"))
    copied = json.loads(change_words.NAMES_FILE.read_text("utf-8"))["settings"]
    assert copied == {
        key: {
            name: {"label": words[0], **({"values": words[2]} if len(words) > 2 else {})}
            for name, words in feature.get("settings", {}).items()
        }
        for key, feature in plain.items()
    }


def test_every_filter_has_a_word_for_what_it_removed():
    for f in FILTERS:
        assert f.rule in RULES


@pytest.mark.parametrize(
    ("name", "value", "said"),
    [
        ("caps_enabled", "true", "On"),
        ("caps_enabled", None, "Nobody had chosen"),
        ("exempt_channels", "", "Nothing"),
        ("exempt_channels", "12,34", "<#12> <#34>"),
        ("exempt_roles", "12", "<@&12>"),
        ("spam_count", "5", "5"),
        ("caps_action", "staff", "Only tell staff"),
    ],
)
def test_a_value_is_said_the_way_a_person_would(name, value, said):
    assert change_words.setting_value("automod", name, value) == said


def test_one_filter_has_one_name():
    from services.setup_starters import SPAM_FILTERS as _SPAM_FILTERS

    names = {f.setting: f.name for f in FILTERS}
    assert {key: label for key, label in _SPAM_FILTERS} == {
        key: names[key] for key, _ in _SPAM_FILTERS
    }
    text = (REPO / "dashboard/data/plain_settings.json").read_text("utf-8")
    assert "Shouting" not in text and "Stop shouting" not in text
