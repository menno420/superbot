"""One switch per feature: which one it is, and what pressing it writes."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import command_routing, feature_switch, settings_mutation
from utils.subsystem_registry import SUBSYSTEMS

GUILD, MEMBER = SimpleNamespace(id=1), SimpleNamespace(id=2)


@pytest.fixture()
def wrote(monkeypatch):
    """What was written, in order; ``rules`` is what the server chose before."""
    done, rules = [], {}

    async def setting(_self, _guild, feature, name, value, _member):
        done.append(("setting", feature, name, value))

    async def policy(**row):
        done.append(("commands", row["cog_name"], row["enabled"]))

    monkeypatch.setattr(
        settings_mutation.SettingsMutationPipeline, "set_value", setting
    )
    monkeypatch.setattr(command_routing, "set_policy", policy)
    monkeypatch.setattr(
        command_routing,
        "get_rules",
        AsyncMock(side_effect=lambda _id: {("guild", None): rules}),
    )
    return done, rules


@pytest.mark.parametrize(
    ("feature", "on", "before", "expected"),
    [
        # Its own setting is the switch; the commands are left alone.
        ("swearjar", True, {}, [("setting", "swearjar", "enabled", True)]),
        ("swearjar", False, {}, [("setting", "swearjar", "enabled", False)]),
        # An old "off", its own or its menu's, goes when somebody switches it on.
        (
            "swearjar",
            True,
            {"swearjar": False},
            [("setting", "swearjar", "enabled", True), ("commands", "swearjar", True)],
        ),
        (
            "swearjar",
            True,
            {SUBSYSTEMS["swearjar"]["parent_hub"]: False},
            [("setting", "swearjar", "enabled", True), ("commands", "swearjar", True)],
        ),
        # Without a setting of its own its commands are the switch.
        ("quiz", False, {}, [("commands", "quiz", False)]),
        ("quiz", True, {"quiz": False}, [("commands", "quiz", True)]),
    ],
)
async def test_one_press_is_enough(wrote, feature, on, before, expected):
    done, rules = wrote
    rules.update(before)
    await feature_switch.switch(GUILD, MEMBER, feature, on)
    assert done == expected


async def test_a_feature_that_needs_another_one_says_so(wrote):
    done, rules = wrote
    needy, needed = next(
        (key, meta["dependencies"][0])
        for key, meta in SUBSYSTEMS.items()
        if meta.get("dependencies")
        and meta["dependencies"][0] not in command_routing.GROUPS
    )
    rules[needed] = False
    with pytest.raises(feature_switch.NeedsAnotherFeatureError) as said:
        await feature_switch.switch(GUILD, MEMBER, needy, True)
    assert said.value.feature == needed
    assert done == []


async def test_a_refused_setting_leaves_the_commands_alone(wrote, monkeypatch):
    done, rules = wrote
    rules["swearjar"] = False
    monkeypatch.setattr(
        settings_mutation.SettingsMutationPipeline,
        "set_value",
        AsyncMock(side_effect=PermissionError),
    )
    with pytest.raises(PermissionError):
        await feature_switch.switch(GUILD, MEMBER, "swearjar", True)
    assert done == []


def test_no_feature_gets_a_second_switch_again():
    """A new main setting belongs in ``OWN_SWITCH``, or the panel shows two answers."""
    import importlib
    from pathlib import Path

    from core.runtime import subsystem_schema

    cogs = Path(__file__).resolve().parents[3] / "disbot" / "cogs"
    for schema in cogs.glob("*/schemas.py"):
        module = importlib.import_module(f"cogs.{schema.parent.name}.schemas")
        getattr(module, "register_schemas", lambda: None)()
    names = {
        key: {
            s.name
            for s in subsystem_schema.get_schema(key).settings
            if s.value_type is bool
        }
        for key in SUBSYSTEMS
        if subsystem_schema.get_schema(key) is not None
    }
    main = {key for key, have in names.items() if have & {"enabled", "ai_enabled"}}
    assert main <= feature_switch.OWN_SWITCH.keys()
    for key, name in feature_switch.OWN_SWITCH.items():
        assert name in names[key], key


def test_what_goes_on_without_commands_is_not_stopped_by_them():
    stopped = set(command_routing.STAGE_FEATURES.values())
    assert not feature_switch.RUNS_WITHOUT_COMMANDS & stopped
    assert feature_switch.RUNS_WITHOUT_COMMANDS <= SUBSYSTEMS.keys()


@pytest.mark.asyncio
async def test_failed_projection_does_not_open_commands(wrote, monkeypatch):
    done, rules = wrote
    rules["ai"] = False
    saved = AsyncMock(return_value=SimpleNamespace(projection_committed=False))
    monkeypatch.setattr(settings_mutation.SettingsMutationPipeline, "set_value", saved)
    warning = await feature_switch.switch(GUILD, MEMBER, "ai", True)
    assert "Saved" in warning and "AI" in warning
    saved.assert_awaited_once()
    assert not done


@pytest.mark.asyncio
async def test_routing_failure_after_save_is_partial(wrote, monkeypatch):
    done, rules = wrote
    rules["swearjar"] = False
    monkeypatch.setattr(command_routing, "set_policy", AsyncMock(side_effect=RuntimeError))
    warning = await feature_switch.switch(GUILD, MEMBER, "swearjar", True)
    assert "setting was saved" in warning and "Command access" in warning
    assert done == [("setting", "swearjar", "enabled", True)]
