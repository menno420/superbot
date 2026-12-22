"""Unit tests for the per-subsystem read-only drill-down view — S5."""

from __future__ import annotations

import pytest

from core.runtime import settings_registry
from core.runtime import subsystem_schema as schema_mod
from core.runtime.subsystem_schema import (
    BindingKind,
    BindingSpec,
    SettingSpec,
    SubsystemSchema,
)
from utils.db import settings as settings_db
from views.settings.subsystem_view import (
    SubsystemSettingsView,
    build_subsystem_embed,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _isolated_state(monkeypatch):
    saved_schemas = schema_mod.all_schemas()
    schema_mod._reset_for_tests()
    settings_registry._reset_for_tests()

    # In-memory KV.  Tests pre-populate to drive resolver output.
    _kv: dict[tuple[int, str], str] = {}

    async def _fake_get_setting(
        guild_id: int,
        key: str,
        default: str = "",
    ) -> str:
        return _kv.get((guild_id, key), default)

    monkeypatch.setattr(settings_db, "get_setting", _fake_get_setting)
    # Also patch the re-export at utils.db so the typed accessor sees it.
    from utils import db as db_pkg

    monkeypatch.setattr(db_pkg, "get_setting", _fake_get_setting)

    # Reset guild_config cache between tests so resolutions reflect _kv.
    from core.runtime import guild_config

    guild_config._reset_for_tests()

    yield {"kv": _kv}

    schema_mod._reset_for_tests()
    for schema in saved_schemas.values():
        schema_mod.register(schema)
    settings_registry._reset_for_tests()
    guild_config._reset_for_tests()


class _FakeInteraction:
    def __init__(self, guild_id: int | None = 1):
        self.guild_id = guild_id


def _author():
    class _M:
        id = 1

    return _M()


# ---------------------------------------------------------------------------
# Embed shape
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_embed_titles_with_subsystem_emoji_and_display_name():
    embed = await build_subsystem_embed(_FakeInteraction(), "moderation")
    # The moderation subsystem's emoji is 🔨 per SUBSYSTEMS.
    assert "🔨" in (embed.title or "")
    assert "Moderation" in (embed.title or "")


@pytest.mark.asyncio
async def test_embed_hides_internal_terms():
    """2026-12-20 fresh-server test: owners saw "visibility tier", "subsystem
    key", "scalar" and a raw guild id. The page now speaks plainly.
    """
    embed = await build_subsystem_embed(_FakeInteraction(), "moderation")
    rendered = " ".join(
        [embed.description or "", embed.footer.text or ""]
        + [f"{f.name} {f.value}" for f in embed.fields],
    ).lower()
    for term in ("visibility tier", "subsystem key", "scalar", "guild_id", "legacy_kv"):
        assert term not in rendered, term


@pytest.mark.asyncio
async def test_embed_lists_scalar_settings_with_provenance(_isolated_state):
    schema_mod.register(
        SubsystemSchema(
            subsystem="moderation",
            settings=(
                SettingSpec(
                    name="warn_threshold",
                    value_type=int,
                    default=3,
                    settings_key="WARN_THRESHOLD",
                ),
            ),
        ),
    )
    _isolated_state["kv"][(1, "WARN_THRESHOLD")] = "5"
    embed = await build_subsystem_embed(_FakeInteraction(guild_id=1), "moderation")
    field_names = [f.name for f in embed.fields]
    assert "Settings" in field_names
    block = next(f.value for f in embed.fields if f.name == "Settings")
    # Humanized name + the server's stored value (not marked default).
    assert "Warn threshold" in block
    assert "`5`" in block
    assert "(default)" not in block
    assert "invalid" not in block.lower()


@pytest.mark.asyncio
async def test_embed_marks_default_values_and_renders_booleans(_isolated_state):
    schema_mod.register(
        SubsystemSchema(
            subsystem="moderation",
            settings=(
                SettingSpec(
                    name="dm_on_warn",
                    value_type=bool,
                    default=True,
                    settings_key="DM_ON_WARN",
                ),
            ),
        ),
    )
    embed = await build_subsystem_embed(_FakeInteraction(guild_id=1), "moderation")
    block = next(f.value for f in embed.fields if f.name == "Settings")
    assert "**DM on warn** — On *(default)*" in block


@pytest.mark.asyncio
async def test_embed_lists_bindings_with_current_target(_isolated_state, monkeypatch):
    schema_mod.register(
        SubsystemSchema(
            subsystem="logging",
            bindings=(
                BindingSpec(
                    name="mod_channel",
                    kind=BindingKind.CHANNEL,
                    required=False,
                    hint="The mod log channel.",
                    capability_required="logging.settings.configure",
                ),
            ),
        ),
    )
    from types import SimpleNamespace

    from core.runtime import bindings as bindings_mod

    bound: dict[str, int | None] = {"mod_channel": None}

    async def _fake_get_binding(guild_id, subsystem, name, **_kw):
        return SimpleNamespace(target_id=bound.get(name))

    monkeypatch.setattr(bindings_mod, "get_binding", _fake_get_binding)

    embed = await build_subsystem_embed(_FakeInteraction(), "logging")
    field_names = [f.name for f in embed.fields]
    assert "Channels & roles" in field_names
    block = next(f.value for f in embed.fields if f.name == "Channels & roles")
    assert "**Mod channel** — not set *(optional)*" in block

    bound["mod_channel"] = 555
    embed = await build_subsystem_embed(_FakeInteraction(), "logging")
    block = next(f.value for f in embed.fields if f.name == "Channels & roles")
    assert "<#555>" in block


@pytest.mark.asyncio
async def test_embed_lists_existing_command_panels():
    embed = await build_subsystem_embed(_FakeInteraction(), "moderation")
    field_names = [f.name for f in embed.fields]
    assert "Commands" in field_names
    block = next(f.value for f in embed.fields if f.name == "Commands")
    # SUBSYSTEMS["moderation"].entry_points includes "modmenu".
    assert "modmenu" in block


@pytest.mark.asyncio
async def test_embed_dm_invocation_shows_no_guild_context():
    """guild_id=None (DM) renders schema-declaration shape without
    attempting to resolve per-guild values.
    """
    schema_mod.register(
        SubsystemSchema(
            subsystem="moderation",
            settings=(SettingSpec(name="x", value_type=int, default=42),),
        ),
    )
    embed = await build_subsystem_embed(_FakeInteraction(guild_id=None), "moderation")
    block = next(f.value for f in embed.fields if f.name == "Settings")
    assert "`42` *(default)*" in block


@pytest.mark.asyncio
async def test_embed_for_subsystem_with_no_schema_is_sparse():
    """A subsystem that exists in SUBSYSTEMS but has no schema renders
    an empty-state embed with the title and no scalar-settings rows.
    """
    embed = await build_subsystem_embed(_FakeInteraction(), "blackjack")
    title = embed.title or ""
    assert "Blackjack" in title
    assert "Settings" not in {f.name for f in embed.fields}


# ---------------------------------------------------------------------------
# View shape
# ---------------------------------------------------------------------------


def test_subsystem_view_has_back_button():
    view = SubsystemSettingsView(_author(), "moderation")
    import discord

    buttons = [c for c in view.children if isinstance(c, discord.ui.Button)]
    # PR 3 added an "Open Panel" navigation button next to "Back to Hub".
    assert len(buttons) == 2
    labels = [b.label or "" for b in buttons]
    assert any("Back" in lbl for lbl in labels)
    assert any("Open Panel" in lbl for lbl in labels)


def test_subsystem_view_carries_subsystem_key():
    view = SubsystemSettingsView(_author(), "moderation")
    assert view.subsystem == "moderation"


# ---------------------------------------------------------------------------
# Read-only invariant — view module surface has no mutation imports
# ---------------------------------------------------------------------------


def test_subsystem_view_does_not_import_mutation_pipelines():
    """The view module must not import any mutation surface.  Pinned
    here as a fast sanity check; the broader AST invariant lives in
    tests/unit/invariants/test_settings_cog_read_only.py.
    """
    import ast
    from pathlib import Path

    path = (
        Path(__file__).resolve().parents[3]
        / "disbot"
        / "views"
        / "settings"
        / "subsystem_view.py"
    )
    text = path.read_text()
    tree = ast.parse(text)
    forbidden = (
        "settings_mutation",
        "binding_mutation",
        "resource_provisioning",
        "governance.writes",
        "participation_mutation",
    )
    offenders = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for needle in forbidden:
                if needle in node.module:
                    offenders.append(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                for needle in forbidden:
                    if needle in alias.name:
                        offenders.append(alias.name)
    assert not offenders, f"subsystem_view imports mutation surfaces: {offenders}"


@pytest.mark.asyncio
async def test_embed_renders_declared_domain_panels(_isolated_state):
    """A subsystem whose Settings group exists *because of* a DomainPanelSpec
    (cleanup, help) must say where that configuration lives — before this
    block the page showed bare "*none declared*" scalars and the operator had
    to guess the destination. (Salvaged from the parallel PR A build, #678.)
    """
    from core.runtime.subsystem_schema import DomainPanelSpec

    schema_mod.register(
        SubsystemSchema(
            subsystem="help",
            domain_panels=(
                DomainPanelSpec(
                    name="Help appearance",
                    description="Hide/rename in the Help editor.",
                    capability_required="help.settings.configure",
                ),
            ),
            version=1,
        ),
    )
    embed = await build_subsystem_embed(_FakeInteraction(), "help")
    fields = {f.name: f.value for f in embed.fields}
    name = "More options (buttons below)"
    assert name in fields
    assert "Help appearance" in fields[name]
    assert "Help editor" in fields[name]

    # No declaration → no field (the block never invents destinations).
    embed = await build_subsystem_embed(_FakeInteraction(), "xp")
    assert name not in {f.name for f in embed.fields}
