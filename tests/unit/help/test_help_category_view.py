"""Unit tests for HelpCategoryView (the Help category index).

Pins the behaviour:

- ``!help`` opens a category-grouped view of the mother hubs.
- The dropdown shows one option per visible mother hub. Hub children
  never appear at this level. (The legacy "All Commands / Advanced"
  fallback was removed once every subsystem was homed into a hub —
  PR #1294.)
- Selecting a hub category opens the hub's ``build_help_menu_view``
  and attaches Back-to-Help (which rebuilds the category view).
- Permission/role matrix: admin-restricted hubs hide from non-admin
  users.
- Failure paths surface as ephemerals; the message is never left
  half-edited.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs import help_cog
from cogs.help_cog import (
    HelpCategoryView,
    build_categories_overview_embed,
)


def _interaction() -> MagicMock:
    interaction = MagicMock(spec=discord.Interaction)
    interaction.client = MagicMock()
    interaction.user = MagicMock()
    interaction.user.id = 7
    interaction.response = MagicMock()
    interaction.response.send_message = AsyncMock()
    interaction.response.edit_message = AsyncMock()
    return interaction


def _select(view: HelpCategoryView) -> discord.ui.Select:
    return next(c for c in view.children if isinstance(c, discord.ui.Select))


# ---------------------------------------------------------------------------
# Embed shape — orientation rule from the mother-hub map
# ---------------------------------------------------------------------------


def test_categories_embed_lists_each_visible_hub_with_purpose_and_entry_cmd():
    """Per the orientation rule: every category states what it is for,
    who/what it includes, and its typed entry command.
    """
    embed = build_categories_overview_embed(member_tier="administrator")
    field_names = [f.name for f in embed.fields]
    field_values = [f.value for f in embed.fields]

    # Top-level sections after the help-menu regrouping (PR #1290): Games and
    # the consolidated Server & Admin section must each appear as a field.
    # Settings / Platform / Server Management are now children of Server &
    # Admin, not top-level fields.
    assert any("Games" in n for n in field_names)
    assert any("Server & Admin" in n for n in field_names)
    assert not any("Settings / Configuration" in n for n in field_names)
    assert not any("Platform / Diagnostics" in n for n in field_names)

    # Each field value contains the typed entry command.
    joined = "\n".join(field_values)
    assert "!games" in joined
    assert "!adminmenu" in joined


def test_categories_embed_has_no_all_commands_fallback():
    # The redundant "All Commands / Advanced" row was removed (PR #1294).
    embed = build_categories_overview_embed(member_tier="user")
    field_names = [f.name for f in embed.fields]
    assert not any("All Commands" in n for n in field_names)
    assert not any("Advanced" in n for n in field_names)


def test_categories_embed_hides_admin_only_hubs_from_normal_users():
    embed = build_categories_overview_embed(member_tier="user")
    field_names = [f.name for f in embed.fields]
    # Normal-tier users must not see administrator-restricted hubs as
    # top-level categories.
    assert not any("Admin" in n for n in field_names)
    assert not any("Settings" in n for n in field_names)
    assert not any("Platform" in n for n in field_names)
    # But Games (user tier) is still visible.
    assert any("Games" in n for n in field_names)


def test_categories_embed_uses_uniform_row_shape_with_no_includes_line():
    """Each hub row must be the uniform two-line shape — purpose +
    typed entry command — with no ``Includes:`` line. Child rosters
    live inside each hub panel, not on Help Home.
    """
    embed = build_categories_overview_embed(member_tier="user")
    for field in embed.fields:
        assert "Includes:" not in field.value, (
            f"Help Home row {field.name!r} still has an Includes: line: "
            f"{field.value!r}"
        )
    games_field = next(f for f in embed.fields if "Games" in f.name)
    # Purpose + entry command, both present and on their own lines.
    assert "Game" in games_field.value or "game" in games_field.value
    assert "!games" in games_field.value


# ---------------------------------------------------------------------------
# View shape
# ---------------------------------------------------------------------------


def test_view_has_one_select_with_visible_hubs():
    view = HelpCategoryView(member_tier="administrator")
    select = _select(view)
    values = {opt.value for opt in select.options}
    # The hubs with a button for an administrator (Project Moon opens with !pm) — no "All Commands" sentinel
    # (removed PR #1294). Help-menu regrouping (PR #1290): Settings,
    # Diagnostics/Platform, and Server Management are children of the
    # consolidated Server & Admin (``admin``) section.
    assert values == {
        "games",
        "btd6",
        "economy",
        "moderation",
        "community",
        "utility",
        "admin",
    }


def test_user_tier_view_omits_admin_hubs():
    view = HelpCategoryView(member_tier="user")
    select = _select(view)
    values = {opt.value for opt in select.options}
    assert "games" in values
    assert "btd6" in values
    assert "community" in values
    assert "utility" in values
    # Moderation is moderator-tier — must not surface for normal users.
    assert "moderation" not in values
    assert "admin" not in values
    assert "settings" not in values
    assert "diagnostic" not in values


def test_view_has_no_individual_hub_child_options():
    """Hub children (Blackjack, RPS, Mining, etc.) must never appear at
    the top level — they're reachable only through their parent hub.
    """
    view = HelpCategoryView(member_tier="owner")
    select = _select(view)
    values = {opt.value for opt in select.options}
    for hub_child in (
        "blackjack",
        "rps_tournament",
        "deathmatch",
        "mining",
        "counting",
        "chain",
    ):
        assert (
            hub_child not in values
        ), f"hub child {hub_child!r} leaked into HelpCategoryView top-level"


def test_view_default_member_tier_is_user_when_unspecified():
    view = HelpCategoryView()
    # Default audience is "user" — admin hubs must not surface. (HLP-2:
    # the view holds a registry-defaults projection, not a bare tier.)
    assert view._projection.member_tier == "user"  # type: ignore[attr-defined]
    assert view._projection.source == "registry_defaults"  # type: ignore[attr-defined]
    select = _select(view)
    values = {opt.value for opt in select.options}
    assert "admin" not in values


# ---------------------------------------------------------------------------
# Routing — Hub category opens host cog's build_help_menu_view
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_selecting_hub_category_opens_host_cog_panel(monkeypatch):
    interaction = _interaction()
    interaction.data = {"values": ["games"]}

    vis_result = MagicMock()
    # HLP-2: the hub route checks its host subsystem against the
    # projection at click time, so the target must be governance-visible
    # (pre-seam an empty set here went unnoticed — that was the gap).
    vis_result.visible_subsystems = {"games"}
    vis_result.member_tier = "owner"

    monkeypatch.setattr(
        help_cog.governance_service,
        "resolve_visibility",
        AsyncMock(return_value=vis_result),
    )
    monkeypatch.setattr(
        help_cog.GovernanceContext,
        "from_interaction",
        lambda i: MagicMock(),
    )

    fake_panel_view = discord.ui.View()
    fake_panel_embed = discord.Embed(title="Games Hub")
    fake_cog = MagicMock()
    fake_cog.build_help_menu_view = AsyncMock(
        return_value=(fake_panel_embed, fake_panel_view),
    )

    with patch("cogs.help_cog._cog_for_subsystem", return_value=fake_cog):
        view = HelpCategoryView(member_tier="owner")
        await view._on_select(interaction)

    fake_cog.build_help_menu_view.assert_awaited_once()
    interaction.response.edit_message.assert_awaited_once()
    _args, kwargs = interaction.response.edit_message.call_args
    assert kwargs["embed"] is fake_panel_embed
    assert kwargs["view"] is fake_panel_view

    # Back-to-Help must be attached to the hub panel so the user can
    # return to the category index.
    back_buttons = [
        c
        for c in fake_panel_view.children
        if isinstance(c, discord.ui.Button) and c.custom_id == "help:back"
    ]
    assert len(back_buttons) == 1


@pytest.mark.asyncio
async def test_selecting_hub_forwards_help_nav_card(monkeypatch):
    """Forward-path pin (help-nav attachment seam, H3): selecting a hub whose
    panel carries a ``help_nav_card`` must forward it as ``attachments=[card]``
    on the in-place edit, so a card-bearing hub (the XP hub) shows its image
    card when opened from the Help category index — not just from its command."""
    import io

    interaction = _interaction()
    interaction.data = {"values": ["games"]}

    vis_result = MagicMock()
    vis_result.visible_subsystems = {"games"}
    vis_result.member_tier = "owner"
    monkeypatch.setattr(
        help_cog.governance_service,
        "resolve_visibility",
        AsyncMock(return_value=vis_result),
    )
    monkeypatch.setattr(
        help_cog.GovernanceContext,
        "from_interaction",
        lambda i: MagicMock(),
    )

    panel_view = discord.ui.View()
    card = discord.File(io.BytesIO(b"\x89PNG\r\n\x1a\nfake"), filename="rank.png")
    panel_view.help_nav_card = card  # type: ignore[attr-defined]
    fake_cog = MagicMock()
    fake_cog.build_help_menu_view = AsyncMock(
        return_value=(discord.Embed(title="XP Hub"), panel_view),
    )

    with patch("cogs.help_cog._cog_for_subsystem", return_value=fake_cog):
        view = HelpCategoryView(member_tier="owner")
        await view._on_select(interaction)

    kwargs = interaction.response.edit_message.call_args.kwargs
    assert kwargs["attachments"] == [card]


@pytest.mark.asyncio
async def test_selecting_unknown_hub_sends_ephemeral(monkeypatch):
    interaction = _interaction()
    interaction.data = {"values": ["not_a_real_hub"]}

    vis_result = MagicMock()
    vis_result.visible_subsystems = set()
    vis_result.member_tier = "owner"

    monkeypatch.setattr(
        help_cog.governance_service,
        "resolve_visibility",
        AsyncMock(return_value=vis_result),
    )
    monkeypatch.setattr(
        help_cog.GovernanceContext,
        "from_interaction",
        lambda i: MagicMock(),
    )

    view = HelpCategoryView(member_tier="owner")
    await view._on_select(interaction)

    interaction.response.send_message.assert_awaited_once()
    interaction.response.edit_message.assert_not_called()


@pytest.mark.asyncio
async def test_hub_cog_missing_send_ephemeral(monkeypatch):
    interaction = _interaction()
    interaction.data = {"values": ["games"]}

    vis_result = MagicMock()
    vis_result.visible_subsystems = set()
    vis_result.member_tier = "owner"

    monkeypatch.setattr(
        help_cog.governance_service,
        "resolve_visibility",
        AsyncMock(return_value=vis_result),
    )
    monkeypatch.setattr(
        help_cog.GovernanceContext,
        "from_interaction",
        lambda i: MagicMock(),
    )

    with patch("cogs.help_cog._cog_for_subsystem", return_value=None):
        view = HelpCategoryView(member_tier="owner")
        await view._on_select(interaction)

    interaction.response.send_message.assert_awaited_once()
    interaction.response.edit_message.assert_not_called()


@pytest.mark.asyncio
async def test_hub_build_help_menu_view_exception_sends_ephemeral(monkeypatch):
    interaction = _interaction()
    interaction.data = {"values": ["games"]}

    vis_result = MagicMock()
    vis_result.visible_subsystems = set()
    vis_result.member_tier = "owner"

    monkeypatch.setattr(
        help_cog.governance_service,
        "resolve_visibility",
        AsyncMock(return_value=vis_result),
    )
    monkeypatch.setattr(
        help_cog.GovernanceContext,
        "from_interaction",
        lambda i: MagicMock(),
    )

    fake_cog = MagicMock()
    fake_cog.build_help_menu_view = AsyncMock(side_effect=RuntimeError("boom"))

    with patch("cogs.help_cog._cog_for_subsystem", return_value=fake_cog):
        view = HelpCategoryView(member_tier="owner")
        await view._on_select(interaction)

    interaction.response.send_message.assert_awaited_once()
    interaction.response.edit_message.assert_not_called()


# ---------------------------------------------------------------------------
# Persistent-view registration
# ---------------------------------------------------------------------------


def test_help_category_view_registered_as_help_subsystem():
    """``HelpCategoryView`` is the canonical Help view after S3, so it
    must claim the ``"help"`` subsystem key in the persistent-view
    registry.
    """
    from core.runtime.persistent_views import get_view_class

    assert get_view_class("help") is HelpCategoryView


# ---------------------------------------------------------------------------
# Custom IDs are stable and follow <subsystem>:<action>
# ---------------------------------------------------------------------------


def test_category_select_custom_id_is_stable():
    """Custom ID must remain ``help_categories:select`` so that any
    future persistent-view registrations or click handlers continue
    to resolve.
    """
    view = HelpCategoryView(member_tier="owner")
    select = _select(view)
    assert select.custom_id == "help_categories:select"
