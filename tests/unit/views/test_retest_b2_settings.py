"""2026-12-21 re-test, batch B2 (settings and logging): regression tests.

* #2  a public log destination is flagged at save time and on the Settings
      page, and the "Missing channels/roles" check lists it;
* §2  owner-facing wording: no raw setting paths, reprs or True/False;
* §2  prohibited words reachable from Cleanup in one click; Starboard named.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from core.runtime.subsystem_schema import BindingKind, BindingSpec
from utils import channel_privacy
from views.settings.labels import plain_value, setting_label


def _channel(public: bool, guild=None):
    return SimpleNamespace(
        id=55,
        name="announcements",
        mention="<#55>",
        guild=guild or SimpleNamespace(default_role=object()),
        permissions_for=lambda _r: SimpleNamespace(view_channel=public),
    )


def _spec(name: str, kind=BindingKind.CHANNEL) -> BindingSpec:
    return BindingSpec(name=name, kind=kind, required=False, hint="", capability_required="x")


def test_log_destination_classification():
    assert channel_privacy.is_log_destination("logging", "events_channel")
    assert channel_privacy.is_log_destination("economy", "log_channel")
    assert channel_privacy.is_log_destination("ticket", "transcript_channel")
    assert not channel_privacy.is_log_destination("xp", "announce_channel")
    assert not channel_privacy.is_log_destination("moderation", "public_log_channel")


def test_steps_name_advanced_permissions():
    assert "Advanced permissions" in channel_privacy.PUBLIC_LOG_WARNING
    assert "Advanced permissions" in channel_privacy.MAKE_STAFF_ONLY_STEPS


def test_save_time_warning_for_public_log_channel():
    from views.settings import edit_binding

    guild = SimpleNamespace(default_role=object())
    with patch("core.runtime.resources.resolve_channel", return_value=_channel(True, guild)):
        warn = edit_binding._public_log_warning(guild, "logging", _spec("events_channel"), 55)
    assert warn and "everyone" in warn


def test_no_save_time_warning_for_private_or_non_log_channel():
    from views.settings import edit_binding

    guild = SimpleNamespace(default_role=object())
    with patch("core.runtime.resources.resolve_channel", return_value=_channel(False, guild)):
        assert edit_binding._public_log_warning(guild, "logging", _spec("events_channel"), 55) is None
    with patch("core.runtime.resources.resolve_channel", return_value=_channel(True, guild)):
        assert edit_binding._public_log_warning(guild, "xp", _spec("announce_channel"), 55) is None
        assert (
            edit_binding._public_log_warning(guild, "logging", _spec("staff_role", BindingKind.ROLE), 55)
            is None
        )


def test_settings_page_marks_public_log_channel():
    from views.settings import subsystem_view

    guild = SimpleNamespace(default_role=object())
    with patch("core.runtime.resources.resolve_channel", return_value=_channel(True, guild)):
        assert subsystem_view._is_public_log(guild, "logging", _spec("mod_channel"), 55)
    with patch("core.runtime.resources.resolve_channel", return_value=_channel(False, guild)):
        assert not subsystem_view._is_public_log(guild, "logging", _spec("mod_channel"), 55)


def test_plain_values_and_labels():
    assert setting_label("total_channel") == "Total channel"
    assert plain_value("") == "not set"
    assert plain_value(None) == "not set"
    assert plain_value(True) == "on" and plain_value(False) == "off"
    assert plain_value("123", "channel") == "<#123>"
    assert plain_value("123", "role") == "<@&123>"
    assert plain_value(35) == "35"


def test_no_internal_jargon_in_feature_descriptions():
    from utils.subsystem_registry import SUBSYSTEMS

    for key in ("logging", "settings", "ai", "admin"):
        desc = SUBSYSTEMS[key]["description"]
        for term in ("S7", "S5", "Per-guild", "Read-only", "core/runtime", "Cog "):
            assert term not in desc, (key, term)
    assert "Starboard" in SUBSYSTEMS["community"]["description"]


def test_prohibited_words_shortcut_in_cleanup():
    from cogs.cleanup.schemas import CLEANUP_CONFIG_SCHEMA

    first = CLEANUP_CONFIG_SCHEMA.domain_panels[0]
    assert first.name == "Prohibited words"
    assert first.opener == "views.settings.domain_openers:open_prohibited_words"


def test_logging_routing_in_plain_words():
    from cogs.logging_cog import _routing_label

    assert "one channel" in _routing_label("combined")
    assert "separate" in _routing_label("per_category")
