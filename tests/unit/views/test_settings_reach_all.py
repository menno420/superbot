"""!settings reaches every setting (2026-12-20 fresh-server test follow-up).

The owner found settings that were only reachable from one particular path:
``!settings`` listed channel/role bindings it could not change, never listed
the help desk, counting, word chains or the starboard, and sent Security /
Counters (and three other settings-native features) round in a circle
between their summary and the Settings page. These tests pin the fixes.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from core.runtime import subsystem_schema as schema_mod
from core.runtime.subsystem_schema import (
    BindingKind,
    BindingSpec,
    DomainPanelSpec,
    SettingSpec,
    SubsystemSchema,
)

_COGS_DIR = Path(__file__).resolve().parents[3] / "disbot" / "cogs"


@pytest.fixture()
def isolated_schemas():
    saved = schema_mod.all_schemas()
    schema_mod._reset_for_tests()
    yield
    schema_mod._reset_for_tests()
    for schema in saved.values():
        schema_mod.register(schema)


@pytest.fixture()
def declared_schemas():
    """Every cogs/*/schemas.py registered, as cog_load does at boot."""
    saved = schema_mod.all_schemas()
    schema_mod._reset_for_tests()
    for pkg_dir in sorted(_COGS_DIR.iterdir()):
        if not (pkg_dir / "schemas.py").is_file():
            continue
        module = importlib.import_module(f"cogs.{pkg_dir.name}.schemas")
        register = getattr(module, "register_schemas", None)
        if callable(register):
            register()
    yield schema_mod.all_schemas()
    schema_mod._reset_for_tests()
    for schema in saved.values():
        schema_mod.register(schema)


def _author():
    author = MagicMock()
    author.id = 1
    return author


def _binding(name="log_channel", kind=BindingKind.CHANNEL):
    return BindingSpec(
        name=name,
        kind=kind,
        required=False,
        hint="Where it goes.",
        capability_required="",
    )


# ---------------------------------------------------------------------------
# Coverage: the places that used to be off the Settings map are now on it.
# ---------------------------------------------------------------------------


def test_previously_unreachable_features_are_settings_groups(declared_schemas):
    from services.customization_catalogue import actionable_settings_groups

    groups = {g.subsystem for g in actionable_settings_groups()}
    for sub in ("ticket", "counting", "chain", "community"):
        assert sub in groups, f"{sub} should be listed in !settings"


def test_every_declared_opener_resolves_to_a_coroutine_function(declared_schemas):
    import inspect

    from views.settings.subsystem_view import _resolve_opener

    seen = 0
    for schema in declared_schemas.values():
        for panel in schema.domain_panels:
            if not panel.opener:
                continue
            fn = _resolve_opener(panel.opener)
            assert inspect.iscoroutinefunction(fn), panel.opener
            seen += 1
    assert seen >= 4  # help editor, ticket, starboard, xp


def test_pickers_fit_without_page_navigation(declared_schemas):
    """The page puts the edit, reset and channel/role selects on rows 1-3 and
    shares row 4 for page navigation; that only fits while no declared list
    needs paging (Discord's 25-option cap).
    """
    from views.settings.edit_binding import editable_bindings
    from views.settings.subsystem_view import _editable_specs

    for name in declared_schemas:
        editable = _editable_specs(name)
        assert len(editable) <= 25, name
        assert len(editable_bindings(name)) <= 25, name


def test_every_declared_page_builds(declared_schemas):
    """Building every real subsystem page must not exceed Discord's limits."""
    from views.settings.subsystem_view import SubsystemSettingsView

    for name in declared_schemas:
        view = SubsystemSettingsView(_author(), name)
        assert len(view.children) <= 25, name


# ---------------------------------------------------------------------------
# Channel / role bindings are editable from the page.
# ---------------------------------------------------------------------------


def test_page_offers_binding_select_when_bindings_declared(isolated_schemas):
    from views.settings.subsystem_view import SubsystemSettingsView

    schema_mod.register(SubsystemSchema(subsystem="economy", bindings=(_binding(),)))
    view = SubsystemSettingsView(_author(), "economy")
    placeholders = [
        c.placeholder for c in view.children if isinstance(c, discord.ui.Select)
    ]
    assert "Change a channel or role…" in placeholders


def test_page_has_no_binding_select_without_bindings(isolated_schemas):
    from views.settings.subsystem_view import SubsystemSettingsView

    schema_mod.register(
        SubsystemSchema(
            subsystem="economy",
            settings=(SettingSpec(name="x", value_type=int, default=1, settings_key="X"),),
        ),
    )
    view = SubsystemSettingsView(_author(), "economy")
    placeholders = [
        c.placeholder for c in view.children if isinstance(c, discord.ui.Select)
    ]
    assert "Change a channel or role…" not in placeholders


@pytest.mark.parametrize(
    ("kind", "select_type"),
    [
        (BindingKind.CHANNEL, discord.ui.ChannelSelect),
        (BindingKind.CATEGORY, discord.ui.ChannelSelect),
        (BindingKind.ROLE, discord.ui.RoleSelect),
        (BindingKind.MEMBER, discord.ui.UserSelect),
    ],
)
def test_binding_picker_matches_kind(kind, select_type):
    from views.settings.edit_binding import BindingSelectView

    view = BindingSelectView(_author(), "economy", _binding(kind=kind), None)
    assert any(isinstance(c, select_type) for c in view.children)
    assert any(
        isinstance(c, discord.ui.Button) and c.label == "Clear" for c in view.children
    )


def test_thread_bindings_are_left_to_their_feature(isolated_schemas):
    from views.settings.edit_binding import editable_bindings

    schema_mod.register(
        SubsystemSchema(
            subsystem="economy",
            bindings=(_binding("a"), _binding("t", BindingKind.THREAD)),
        ),
    )
    assert [b.name for b in editable_bindings("economy")] == ["a"]


def _guild_interaction():
    interaction = MagicMock()
    interaction.guild = MagicMock()
    interaction.guild.id = 10
    interaction.user = MagicMock(spec=discord.Member)
    interaction.user.id = 7
    interaction.response.send_message = AsyncMock()
    return interaction


@pytest.mark.asyncio
async def test_binding_set_goes_through_the_pipeline():
    from views.settings import edit_binding

    pipeline = MagicMock()
    pipeline.set_binding = AsyncMock()
    interaction = _guild_interaction()
    with patch("services.binding_mutation.BindingMutationPipeline", return_value=pipeline):
        await edit_binding._commit(interaction, "economy", _binding(), 555, None)

    kwargs = pipeline.set_binding.await_args.kwargs
    assert kwargs["subsystem"] == "economy"
    assert kwargs["binding_name"] == "log_channel"
    assert kwargs["target_id"] == 555
    assert kwargs["actor"] is interaction.user
    msg = interaction.response.send_message.await_args.args[0]
    assert "Log channel" in msg and "<#555>" in msg


@pytest.mark.asyncio
async def test_binding_clear_goes_through_the_pipeline():
    from views.settings import edit_binding

    pipeline = MagicMock()
    pipeline.clear_binding = AsyncMock()
    interaction = _guild_interaction()
    with patch("services.binding_mutation.BindingMutationPipeline", return_value=pipeline):
        await edit_binding._commit(interaction, "economy", _binding(), None, None)

    pipeline.clear_binding.assert_awaited_once()
    assert "no longer set" in interaction.response.send_message.await_args.args[0]


@pytest.mark.asyncio
async def test_binding_edit_refused_for_unauthorized_actor():
    from services.binding_mutation import UnauthorizedBindingMutationError
    from views.settings import edit_binding

    pipeline = MagicMock()
    pipeline.set_binding = AsyncMock(side_effect=UnauthorizedBindingMutationError("no"))
    interaction = _guild_interaction()
    with patch("services.binding_mutation.BindingMutationPipeline", return_value=pipeline):
        await edit_binding._commit(interaction, "economy", _binding(), 555, None)

    msg = interaction.response.send_message.await_args.args[0]
    assert "don't have permission" in msg


# ---------------------------------------------------------------------------
# Domain panels get their own buttons; settings-native pages don't loop.
# ---------------------------------------------------------------------------


def _buttons(view):
    return [c for c in view.children if isinstance(c, discord.ui.Button)]


def test_domain_panels_get_named_buttons(isolated_schemas):
    from views.settings.subsystem_view import SubsystemSettingsView

    schema_mod.register(
        SubsystemSchema(
            subsystem="ticket",
            domain_panels=(DomainPanelSpec(name="Help desk setup", opener="x:y"),),
        ),
    )
    labels = [b.label for b in _buttons(SubsystemSettingsView(_author(), "ticket"))]
    assert "Help desk setup" in labels
    assert "Open Panel" not in labels


@pytest.mark.parametrize(
    "sub",
    ["automod", "counters", "image_moderation", "security", "welcome"],
)
def test_settings_native_pages_do_not_offer_open_panel(isolated_schemas, sub):
    """Their panel is a summary that points back to this page — a loop."""
    from views.settings.subsystem_view import SubsystemSettingsView

    labels = [b.label for b in _buttons(SubsystemSettingsView(_author(), sub))]
    assert "Open Panel" not in labels


def test_other_pages_keep_open_panel(isolated_schemas):
    from views.settings.subsystem_view import SubsystemSettingsView

    labels = [b.label for b in _buttons(SubsystemSettingsView(_author(), "moderation"))]
    assert "Open Panel" in labels


@pytest.mark.asyncio
async def test_domain_button_uses_declared_opener(isolated_schemas):
    from views.settings.subsystem_view import (
        SubsystemSettingsView,
        _OpenDomainPanelButton,
    )

    panel = DomainPanelSpec(name="Starboard", opener="some.module:open_it")
    button = _OpenDomainPanelButton("community", panel)
    button._view = SubsystemSettingsView(_author(), "community")  # type: ignore[attr-defined]
    target_embed = discord.Embed(title="⭐ Starboard config")
    opener = AsyncMock(return_value=(target_embed, discord.ui.View()))
    interaction = MagicMock()
    interaction.user = _author()

    with patch(
        "views.settings.subsystem_view._resolve_opener",
        return_value=opener,
    ), patch(
        "core.runtime.interaction_helpers.safe_defer",
        new_callable=AsyncMock,
        return_value=True,
    ), patch(
        "core.runtime.interaction_helpers.safe_edit",
        new_callable=AsyncMock,
        return_value=True,
    ) as edit:
        await button.callback(interaction)

    opener.assert_awaited_once_with(interaction)
    assert edit.await_args.kwargs["embed"] is target_embed
    back = [
        c
        for c in edit.await_args.kwargs["view"].children
        if isinstance(c, discord.ui.Button) and "Back to Settings" in (c.label or "")
    ]
    assert back


# ---------------------------------------------------------------------------
# The feature summaries carry a "Change settings" button instead of a pointer.
# ---------------------------------------------------------------------------


def test_settings_entry_view_carries_change_button():
    from views.settings.open_settings import (
        CHANGE_SETTINGS_LABEL,
        OpenSettingsPageButton,
        settings_entry_view,
    )

    view = settings_entry_view(_author(), "security")
    buttons = [c for c in view.children if isinstance(c, OpenSettingsPageButton)]
    assert len(buttons) == 1
    assert buttons[0].label == CHANGE_SETTINGS_LABEL
    assert buttons[0].subsystem == "security"


@pytest.mark.asyncio
async def test_change_settings_button_refuses_non_admins():
    from views.settings.open_settings import OpenSettingsPageButton

    interaction = _guild_interaction()
    with patch("views.settings.open_settings.interaction_is_admin", return_value=False):
        await OpenSettingsPageButton("security").callback(interaction)
    msg = interaction.response.send_message.await_args.args[0]
    assert "Only server admins" in msg


@pytest.mark.asyncio
async def test_change_settings_button_opens_the_page_for_admins():
    from views.settings.open_settings import OpenSettingsPageButton

    interaction = _guild_interaction()
    interaction.response.is_done.return_value = False
    interaction.original_response = AsyncMock()
    page = (discord.Embed(title="page"), discord.ui.View())
    with patch(
        "views.settings.open_settings.interaction_is_admin",
        return_value=True,
    ), patch(
        "views.settings.open_settings.settings_manager_enabled",
        new_callable=AsyncMock,
        return_value=True,
    ), patch(
        "views.settings.open_settings.build_settings_page",
        new_callable=AsyncMock,
        return_value=page,
    ) as build:
        await OpenSettingsPageButton("security").callback(interaction)
    build.assert_awaited_once_with(interaction, "security")
    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs["embed"] is page[0]
    assert kwargs["ephemeral"] is True


@pytest.mark.asyncio
async def test_change_settings_button_honours_the_kill_switch():
    """Codex #2486: the button must not bypass ``settings.manager_cog.enabled``."""
    from views.settings.open_settings import OpenSettingsPageButton

    interaction = _guild_interaction()
    with patch(
        "views.settings.open_settings.interaction_is_admin",
        return_value=True,
    ), patch(
        "views.settings.open_settings.settings_manager_enabled",
        new_callable=AsyncMock,
        return_value=False,
    ), patch(
        "views.settings.open_settings.build_settings_page",
        new_callable=AsyncMock,
    ) as build:
        await OpenSettingsPageButton("security").callback(interaction)
    build.assert_not_awaited()
    assert "switched off" in interaction.response.send_message.await_args.args[0]


def test_kill_switch_flag_matches_settings_cog():
    from cogs import settings_cog
    from views.settings.open_settings import SETTINGS_MANAGER_FLAG

    assert settings_cog._FLAG_NAME == SETTINGS_MANAGER_FLAG


@pytest.mark.asyncio
async def test_kill_switch_fails_closed():
    from views.settings import open_settings

    with patch(
        "core.runtime.feature_flags.is_enabled",
        new_callable=AsyncMock,
        side_effect=RuntimeError("boom"),
    ):
        assert await open_settings.settings_manager_enabled(1) is False


@pytest.mark.asyncio
async def test_xp_binding_write_drops_the_xp_config_cache():
    """Codex #2486: a Settings edit of xp.announce_channel must not wait out the cache."""
    from services import binding_mutation

    with patch(
        "utils.guild_config_accessors.invalidate_xp_config",
    ) as inv:
        binding_mutation._invalidate_derived_caches(7, "xp")
        binding_mutation._invalidate_derived_caches(7, "logging")
    inv.assert_called_once_with(7)


@pytest.mark.asyncio
async def test_committed_xp_binding_write_invalidates_cache():
    """The commit path itself calls the invalidation (not just the helper)."""
    from core.resources.status import ResourceStatus
    from core.runtime.subsystem_schema import BindingKind
    from services import binding_mutation

    pipeline = binding_mutation.BindingMutationPipeline()
    pipeline._emit_event = AsyncMock(return_value=True)
    old = MagicMock()
    old.target_id = None
    old.status.value = "missing"
    guild = MagicMock()
    guild.id = 7
    with patch.object(
        binding_mutation.bindings_db, "upsert_with_audit", new_callable=AsyncMock
    ), patch.object(
        binding_mutation, "emit_audit_action", new_callable=AsyncMock
    ), patch.object(
        pipeline, "_resolve_actor_id", return_value=1
    ), patch(
        "utils.guild_config_accessors.invalidate_xp_config",
    ) as inv:
        await pipeline._commit(
            guild=guild,
            subsystem="xp",
            binding_name="announce_channel",
            kind=BindingKind.CHANNEL,
            new_target_id=555,
            new_status=next(iter(ResourceStatus)),
            old=old,
            actor=MagicMock(),
            actor_type="user",
            only_if_absent=False,
        )
    inv.assert_called_once_with(7)


@pytest.mark.parametrize(
    ("cog_module", "cog_class", "sub", "loader"),
    [
        ("cogs.security_cog", "SecurityCog", "security", "security_config"),
        ("cogs.welcome_cog", "WelcomeCog", "welcome", "welcome_config"),
        ("cogs.counters_cog", "CountersCog", "counters", "counter_config"),
    ],
)
@pytest.mark.asyncio
async def test_feature_help_hook_offers_change_settings(cog_module, cog_class, sub, loader):
    from views.settings.open_settings import OpenSettingsPageButton

    module = importlib.import_module(cog_module)
    cog = getattr(module, cog_class)(MagicMock())
    interaction = MagicMock()
    interaction.guild = MagicMock()
    interaction.guild.id = 10
    interaction.user = _author()
    with patch.object(
        getattr(module, loader),
        "load_policy",
        new_callable=AsyncMock,
        return_value=MagicMock(),
    ), patch.object(cog, "_policy_embed", return_value=discord.Embed(title="x")):
        embed, view = await cog.build_help_menu_view(interaction)
    buttons = [c for c in view.children if isinstance(c, OpenSettingsPageButton)]
    assert buttons and buttons[0].subsystem == sub


def test_summary_footers_point_at_the_button():
    from views.settings.open_settings import settings_footer

    text = settings_footer("Security")
    assert "⚙️ Change settings" in text
    assert "!settings → Security" in text
