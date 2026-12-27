"""The limits the website names are the limits the bot keeps (2026-12-25)."""

from __future__ import annotations

import importlib
import json
import re
from pathlib import Path

import pytest

from services.moderation_config import DM_NOTIFY_ACTIONS
from services.quiz.topics import TOPICS

ROOT = Path(__file__).resolve().parents[3]
PLAIN = json.loads(
    (ROOT / "dashboard" / "data" / "plain_settings.json").read_text(encoding="utf-8")
)


def _specs():
    found = {}
    for path in sorted((ROOT / "disbot" / "cogs").glob("*/schemas.py")):
        module = importlib.import_module(f"cogs.{path.parent.name}.schemas")
        for value in vars(module).values():
            if type(value).__name__ == "SubsystemSchema":
                found.update({(value.subsystem, s.name): s for s in value.settings})
    return found


SPECS = _specs()
LIMITS = [
    (key, name, text)
    for key, group in PLAIN.items()
    for name, text in group.get("limits", {}).items()
]


def _takes(spec, value) -> bool:
    try:
        spec.validator(value)
    except (TypeError, ValueError):
        return False
    return True


@pytest.mark.parametrize(("key", "name", "text"), LIMITS)
def test_a_named_limit_is_the_bots_limit(key, name, text):
    spec = SPECS[(key, name)]
    if span := re.match(r"From (\d+) to (\d+)\.", text):
        low, high = map(int, span.groups())
        assert _takes(spec, low) and _takes(spec, high)
        assert not _takes(spec, low - 1) and not _takes(spec, high + 1)
    elif least := re.match(r"(\d+) or more\.", text):
        assert _takes(spec, int(least[1])) and _takes(spec, 100_000)
        assert not _takes(spec, int(least[1]) - 1)
    elif most := re.match(r"At most (\d+) letters", text):
        size = int(most[1])
        assert _takes(spec, "x" * size) and not _takes(spec, "x" * (size + 1))
        assert _takes(spec, "") is not ("Can not be empty" in text)
        if "10 messages" in text:
            assert _takes(spec, "\n---\n".join(["hi"] * 10))
            assert not _takes(spec, "\n---\n".join(["hi"] * 11))
    elif name == "ai_memory_window_minutes":
        choices = [int(n) for n in re.findall(r"\d+", text)]
        assert [n for n in range(200) if _takes(spec, n)] == choices
    else:
        assert (key, name) in {("karma", "reaction_emoji"), ("logging", "ignored_users")}


def test_every_number_with_a_limit_says_so():
    """1000 was refused in a field that never said it takes at most 50."""
    silent = [
        key_name
        for key_name, spec in SPECS.items()
        if key_name[0] in PLAIN
        and spec.value_type is int
        and spec.validator is not None
        and not (_takes(spec, -1) and _takes(spec, 10**9))
        and key_name[1] not in PLAIN[key_name[0]].get("limits", {})
    ]
    assert silent == []


def test_the_fixed_lists_are_the_bots_lists():
    names = PLAIN["moderation"]["settings"]["dm_actions"][2]
    assert set(names) == set(DM_NOTIFY_ACTIONS)
    assert set(PLAIN["quiz"]["settings"]["topics_off"][2]) == set(TOPICS)


def _names(key, name):
    return (PLAIN.get(key, {}).get("settings", {}).get(name) or [None] * 2)[2:] or [{}]


CHOICES = [(key, name) for (key, name), s in SPECS.items() if s.allowed_values]


@pytest.mark.parametrize(("key", "name"), CHOICES)
def test_a_choice_never_shows_a_builders_word(key, name):
    """The AI setting offered "deterministic"."""
    if key not in PLAIN or name not in PLAIN[key]["settings"]:
        pytest.skip("not in plain words yet")
    assert {str(v) for v in SPECS[(key, name)].allowed_values} <= _names(key, name)[0].keys()


def _ai(value, provenance):
    from dashboard import plain

    item = {
        "name": "ai_default_provider",
        "value": value,
        "provenance": provenance,
        "value_type": "str",
        "allowed_values": ["deterministic", "openai", "anthropic"],
    }
    (group,) = plain.setting_groups({"settings": {"ai": [item]}})
    return [p["label"] for p in group["rows"][0]["picks"] if p["chosen"]]


def test_an_ai_nobody_chose_is_not_shown_as_a_choice():
    """Then the bot follows its own choice, not the default of the setting."""
    assert _ai("deterministic", "default") == ["The bot's usual choice"]
    assert _ai("", "legacy_kv") == ["The bot's usual choice"]
    assert _ai("anthropic", "legacy_kv") == ["Anthropic (Claude)"]
    assert _ai("deterministic", "legacy_kv") == ["None: the bot does not answer mentions"]
