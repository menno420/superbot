"""Switching a feature off says what happens to what is already running.

ChatGPT's third live test (2026-12-21): turning giveaways off only answered
"now off", while running giveaways went on (by design) and still drew winners.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cogs.proof_channel.schemas import PROOF_CHANNEL_SETTINGS
from core.runtime.subsystem_schema import SettingSpec
from views.settings.edit_boolean import toggle_setting
from views.settings.reset_button import reset_setting

# ruff: noqa: S101


def _interaction():
    interaction = MagicMock()
    interaction.guild = SimpleNamespace(id=1)
    interaction.response.send_message = AsyncMock()
    return interaction


async def _change(editor, note, *, current=True, projection=True):
    """Run a settings editor on a boolean with ``note``; return its reply."""
    order = []

    async def _note(guild_id, new_value):
        order.append(("note", guild_id, new_value))
        return await note(guild_id, new_value)

    async def _set(_guild, _subsystem, _name, value, _actor):
        order.append(("save", value))
        return SimpleNamespace(new_value=value, projection_committed=projection)

    spec = SettingSpec(
        name="feature_enabled", value_type=bool, default=False, change_note=_note
    )
    interaction = _interaction()
    with (
        patch(
            "core.runtime.subsystem_schema.get_schema",
            return_value=SimpleNamespace(settings=(spec,)),
        ),
        patch(
            "services.settings_resolution.resolve_setting",
            new=AsyncMock(return_value=SimpleNamespace(value=current)),
        ),
        patch(
            "services.settings_mutation.SettingsMutationPipeline",
            return_value=SimpleNamespace(set_value=_set),
        ),
    ):
        await editor(interaction, "feature", "feature_enabled")
    return interaction.response.send_message.await_args.args[0], order


@pytest.mark.asyncio
@pytest.mark.parametrize("editor", [toggle_setting, reset_setting])
async def test_saved_but_not_synchronized_is_not_confirmed_as_effective(editor):
    text, order = await _change(editor, AsyncMock(return_value=None), projection=False)
    assert text.startswith("Saved.") and "AI replies" in text
    assert "✅" not in text
    assert order.count(("save", False)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("editor", [toggle_setting, reset_setting])
async def test_the_note_is_asked_before_saving_and_shown_after(editor):
    text, order = await _change(editor, AsyncMock(return_value="2 things still run."))
    assert text.startswith("✅ **Feature enabled**")
    assert text.endswith("**off**.\n2 things still run.")
    assert order == [("note", 1, False), ("save", False)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "note", [AsyncMock(return_value=None), AsyncMock(side_effect=RuntimeError("db"))]
)
async def test_no_note_or_a_failing_note_never_blocks_the_change(note):
    text, order = await _change(toggle_setting, note)
    assert text == "✅ **Feature enabled** is now **off**."
    assert ("save", False) in order


@pytest.mark.asyncio
async def test_giveaways_off_names_the_ones_still_running():
    spec = next(s for s in PROOF_CHANNEL_SETTINGS if s.name == "giveaways_enabled")
    running = AsyncMock(return_value=[])
    with patch("services.giveaway_service.running_for_guild", new=running):
        assert await spec.change_note(1, False) is None
        running.return_value = [object()]
        one = await spec.change_note(1, False)
        running.return_value = [object(), object()]
        two = await spec.change_note(1, False)
        assert await spec.change_note(1, True) is None
    assert one.startswith("1 giveaway is still running") and "stop it" in one
    assert two.startswith("2 giveaways are still running") and "stop them" in two
    assert "/giveaway cancel" in two
