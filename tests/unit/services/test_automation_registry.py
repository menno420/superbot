"""Phase 9g / Track 6 PR 15 — automation_registry tests.

Pins:

* Every documented trigger / action kind appears exactly once in
  the registry tuples.
* Lookup helpers (``get_trigger`` / ``get_action``) return the
  matching spec or ``None``.
* Validation surfaces missing required keys.
* The known kinds and run statuses match the last SQL CHECK constraints —
  pinned by reading the migrations directly.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from services.automation_registry import (
    ACTIONS,
    KNOWN_ACTION_KINDS,
    KNOWN_TRIGGER_KINDS,
    TRIGGERS,
    UNSUPPORTED_INSTALLABLE_ACTION_KINDS,
    UNSUPPORTED_INSTALLABLE_TRIGGER_KINDS,
    ActionSpec,
    TriggerSpec,
    get_action,
    get_trigger,
    validate_action_config,
    validate_trigger_config,
)
from utils.db.automation import KNOWN_RUN_STATUSES


def test_trigger_kinds_are_unique():
    kinds = [t.kind for t in TRIGGERS]
    assert len(set(kinds)) == len(kinds)


def test_action_kinds_are_unique():
    kinds = [a.kind for a in ACTIONS]
    assert len(set(kinds)) == len(kinds)


def test_known_trigger_kinds_set_matches_registry():
    assert KNOWN_TRIGGER_KINDS == frozenset(t.kind for t in TRIGGERS)


def test_known_action_kinds_set_matches_registry():
    assert KNOWN_ACTION_KINDS == frozenset(a.kind for a in ACTIONS)


def test_get_trigger_returns_spec_for_known_kind():
    spec = get_trigger("scheduled_time")
    assert isinstance(spec, TriggerSpec)
    assert spec.kind == "scheduled_time"


def test_get_trigger_returns_none_for_unknown():
    assert get_trigger("does_not_exist") is None


def test_get_action_returns_spec_for_known_kind():
    spec = get_action("send_message")
    assert isinstance(spec, ActionSpec)
    assert spec.kind == "send_message"


def test_get_action_returns_none_for_unknown():
    assert get_action("eat_a_sandwich") is None


def test_validate_trigger_config_rejects_unknown_kind():
    errors = validate_trigger_config("garbage", {})
    assert errors and "unknown trigger_kind" in errors[0]


def test_validate_trigger_config_reports_missing_required_keys():
    errors = validate_trigger_config("interval", {})  # missing interval_minutes
    assert errors and "interval_minutes" in errors[0]


def test_validate_trigger_config_passes_when_all_required_present():
    errors = validate_trigger_config("interval", {"interval_minutes": 30})
    assert errors == []


def test_validate_action_config_rejects_unknown_kind():
    errors = validate_action_config("garbage", {})
    assert errors and "unknown action_kind" in errors[0]


def test_validate_action_config_reports_missing_required_keys():
    errors = validate_action_config("send_message", {"channel_id": 1})
    # template still missing
    assert errors and "template" in errors[0]


def test_validate_action_config_passes_when_all_required_present():
    errors = validate_action_config(
        "send_message",
        {"channel_id": 1, "template": "hi"},
    )
    assert errors == []


def test_action_kinds_owner_only_subset():
    """``bind_channel`` and ``create_channel`` require owner."""
    owner_only = {a.kind for a in ACTIONS if a.requires_owner}
    assert owner_only == {"bind_channel", "create_channel"}


def test_reserved_kinds_are_known_and_can_not_be_installed():
    assert "btd6_event" in UNSUPPORTED_INSTALLABLE_TRIGGER_KINDS <= KNOWN_TRIGGER_KINDS
    assert "post_btd6_event" in UNSUPPORTED_INSTALLABLE_ACTION_KINDS
    assert UNSUPPORTED_INSTALLABLE_ACTION_KINDS <= KNOWN_ACTION_KINDS


@pytest.mark.parametrize(
    "config",
    [
        {},
        {"repeat": "daily"},
        {"time": "08:00"},
        {"repeat": "daily", "time": "8 uur"},
        {"repeat": "weekly", "time": "08:00"},
        {"repeat": "weekly", "time": "08:00", "days": [7]},
        {"repeat": "once", "time": "08:00"},
    ],
)
def test_scheduled_time_needs_a_repeat_and_a_time(config):
    assert validate_trigger_config("scheduled_time", config)


# ---------------------------------------------------------------------------
# Alignment with the CHECK constraints: the last migration that sets one counts
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("column", "known"),
    [
        ("trigger_kind", KNOWN_TRIGGER_KINDS),
        ("action_kind", KNOWN_ACTION_KINDS),
        ("status", KNOWN_RUN_STATUSES),
    ],
)
def test_python_and_sql_know_the_same_kinds(column, known):
    folder = Path(__file__).resolve().parents[3] / "disbot" / "migrations"
    found = []
    for path in sorted(folder.glob("*.sql")):
        sql = path.read_text(encoding="utf-8")
        if "automation_r" not in path.name + sql:
            continue
        for check in re.finditer(
            rf"automation_\w+_{column}_check CHECK \(\s*{column} IN \((.*?)\)",
            sql,
            re.DOTALL,
        ):
            found.append(frozenset(re.findall(r"'(\w+)'", check[1])))
    assert found, f"no CHECK for {column} in any migration"
    assert found[-1] == known
