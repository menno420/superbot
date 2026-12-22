"""2026-12-21 re-test, batch B2 (settings and logging): regression tests.

* #2  a public log destination is flagged at save time and on the Settings
      page, and the "Missing channels/roles" check lists it;
* §2  owner-facing wording: no raw setting paths, reprs or True/False;
* §2  prohibited words reachable from Cleanup in one click; Starboard named.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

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


def test_log_destination_classification():
    assert channel_privacy.is_log_destination("logging", "events_channel")
    assert channel_privacy.is_log_destination("economy", "log_channel")
    assert channel_privacy.is_log_destination("ticket", "transcript_channel")
    assert channel_privacy.is_log_destination("security", "alert_channel")
    assert not channel_privacy.is_log_destination("xp", "announce_channel")
    assert not channel_privacy.is_log_destination("moderation", "public_log_channel")


def test_steps_name_advanced_permissions():
    assert "Advanced permissions" in channel_privacy.PUBLIC_LOG_WARNING
    assert "Advanced permissions" in channel_privacy.MAKE_STAFF_ONLY_STEPS


def test_save_time_warning_for_public_log_channel():
    from views.settings import edit_binding

    guild = SimpleNamespace(default_role=object())
    with patch("core.runtime.resources.resolve_channel", return_value=_channel(True, guild)):
        warn = edit_binding.public_channel_warning(guild, "logging", "events_channel", 55)
    assert warn and "everyone" in warn


def test_no_save_time_warning_for_private_or_non_log_channel():
    from views.settings import edit_binding

    guild = SimpleNamespace(default_role=object())
    with patch("core.runtime.resources.resolve_channel", return_value=_channel(False, guild)):
        assert edit_binding.public_channel_warning(guild, "logging", "events_channel", 55) is None
    with patch("core.runtime.resources.resolve_channel", return_value=_channel(True, guild)):
        assert edit_binding.public_channel_warning(guild, "xp", "announce_channel", 55) is None


def test_settings_page_marks_public_log_channel():
    from views.settings import subsystem_view

    guild = SimpleNamespace(default_role=object())
    with patch("core.runtime.resources.resolve_channel", return_value=_channel(True, guild)):
        assert subsystem_view._is_public_log(guild, "logging", "mod_channel", 55)
    with patch("core.runtime.resources.resolve_channel", return_value=_channel(False, guild)):
        assert not subsystem_view._is_public_log(guild, "logging", "mod_channel", 55)


async def test_the_alert_channel_setting_warns_when_everyone_can_read_it():
    """A channel kept as a plain setting gets the same warning as a channel slot."""
    from views.settings import edit_channel

    guild = SimpleNamespace(id=1, default_role=object())
    interaction = SimpleNamespace(
        guild=guild,
        user=object(),
        response=SimpleNamespace(send_message=AsyncMock()),
    )
    saved = AsyncMock(return_value=SimpleNamespace(old_value=""))
    for public in (True, False):
        with (
            patch("services.settings_mutation.SettingsMutationPipeline.set_value", saved),
            patch(
                "core.runtime.resources.resolve_channel",
                return_value=_channel(public, guild),
            ),
        ):
            await edit_channel._write_channel_value(
                interaction, "security", "alert_channel", "55", None
            )
        text = interaction.response.send_message.await_args.args[0]
        assert ("can be read by **everyone**" in text) is public


async def test_the_settings_page_line_names_the_public_log_channel():
    import cogs.logging.schemas as logging_schemas
    from views.settings import subsystem_view

    logging_schemas.register_schemas()
    guild = SimpleNamespace(id=1, default_role=object())
    bound = SimpleNamespace(target_id=55)
    with (
        patch("core.runtime.bindings.get_binding", AsyncMock(return_value=bound)),
        patch("core.runtime.resources.resolve_channel", return_value=_channel(True, guild)),
    ):
        lines = await subsystem_view._bindings_block(1, "logging", guild)
    assert lines and all("everyone can read this" in line for line in lines)


async def test_the_settings_page_marks_a_public_alert_channel():
    import cogs.security.schemas as security_schemas
    from views.settings import subsystem_view

    security_schemas.register_schemas()
    guild = SimpleNamespace(id=1, default_role=object())
    stored = SimpleNamespace(value="55", provenance="guild", valid=True)
    with (
        patch("services.settings_resolution.resolve_setting", AsyncMock(return_value=stored)),
        patch("core.runtime.resources.resolve_channel", return_value=_channel(True, guild)),
    ):
        lines = await subsystem_view._resolve_settings_block(1, "security", guild)
    marked = [line for line in lines if "everyone can read this" in line]
    assert len(marked) == 1 and "Alert channel" in marked[0]


def test_plain_values_and_labels():
    assert setting_label("total_channel") == "Total channel"
    assert setting_label("ai_enabled") == "AI enabled"
    assert setting_label("enabled") == "This feature"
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
