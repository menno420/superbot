"""Character screen: its card, its buttons, and editing in place.

The Character button opens the card itself; what belongs to you is one button
away (owner ask 2026-12-24: less complicated, and good on a phone).
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from views.mining.character_hub import MiningCharacterHubView

_AUTHOR = SimpleNamespace(id=1, name="Digger", display_name="Digger")


def _find_button(view: discord.ui.View, label_substr: str) -> discord.ui.Button:
    for child in view.children:
        if isinstance(child, discord.ui.Button) and label_substr in (child.label or ""):
            return child
    raise AssertionError(f"No button with label containing {label_substr!r}")


def test_screen_has_everything_that_is_yours_plus_back():
    view = MiningCharacterHubView(_AUTHOR, 99)
    labels = " | ".join(
        b.label or "" for b in view.children if isinstance(b, discord.ui.Button)
    )
    for token in (
        "Pack",
        "Gear",
        "Skills",
        "Vault",
        "Titles",
        "Home",
        "Mining Hub",
    ):
        assert token in labels, f"missing {token!r} button"


def test_hub_constructor_matches_workshop_template():
    # Same (author, guild_id) shape as MiningWorkshopHubView (the template).
    view = MiningCharacterHubView(_AUTHOR, 77)
    assert view.guild_id == 77
    assert view._author is _AUTHOR


@pytest.mark.asyncio
async def test_character_button_opens_the_card_itself():
    from views.mining.main_panel import MiningHubView

    hub = MiningHubView()
    btn = _find_button(hub, "Character")
    interaction = MagicMock()
    interaction.user = _AUTHOR
    interaction.guild_id = 99
    card = MagicMock(spec=discord.File)
    with (
        patch(
            "views.mining.main_panel.safe_defer",
            new_callable=AsyncMock,
            return_value=True,
        ),
        patch(
            "views.mining.character_panel.build_character_card",
            new_callable=AsyncMock,
            return_value=(discord.Embed(title="🧍 Digger"), card),
        ),
        patch(
            "views.mining.main_panel.safe_edit",
            new_callable=AsyncMock,
        ) as safe_edit,
    ):
        await btn.callback(interaction)
    kwargs = safe_edit.await_args.kwargs
    assert kwargs["embed"].title == "🧍 Digger"
    assert kwargs["attachments"] == [card]
    assert isinstance(kwargs["view"], MiningCharacterHubView)


@pytest.mark.asyncio
async def test_back_button_returns_to_main_hub():
    view = MiningCharacterHubView(_AUTHOR, 99)
    btn = _find_button(view, "Mining Hub")
    interaction = MagicMock()
    interaction.response.edit_message = AsyncMock()
    with patch(
        "views.mining.main_panel.build_overview_embed",
        new_callable=AsyncMock,
        return_value=discord.Embed(title="⛏️ Mining Hub"),
    ):
        await btn.callback(interaction)
    interaction.response.edit_message.assert_awaited_once()
    swapped = interaction.response.edit_message.await_args.kwargs["view"]
    assert type(swapped).__name__ == "MiningHubView"


@pytest.mark.asyncio
async def test_skills_and_vault_open_their_panels_in_place():
    view = MiningCharacterHubView(_AUTHOR, 99)
    for label, mod, view_cls, embed_fn in (
        ("Skills", "skills_panel", "MiningSkillsView", "build_skills_embed"),
        ("Vault", "vault_panel", "MiningVaultView", "build_vault_embed"),
    ):
        btn = _find_button(view, label)
        interaction = MagicMock()
        interaction.user = _AUTHOR
        interaction.guild_id = 99
        with (
            patch(
                "views.mining.character_hub.safe_defer",
                new_callable=AsyncMock,
                return_value=True,
            ),
            patch(
                f"views.mining.{mod}.{embed_fn}",
                new_callable=AsyncMock,
                return_value=discord.Embed(title=label),
            ),
            patch(
                f"views.mining.{mod}.{view_cls}",
                MagicMock(create=AsyncMock(return_value=MagicMock())),
            ),
            patch(
                "views.mining.character_hub.safe_edit", new_callable=AsyncMock,
            ) as safe_edit,
        ):
            await btn.callback(interaction)
        safe_edit.assert_awaited_once()
