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
