"""Re-test 2026-12-21, batch B4 — counting, Word Chain and setup wording.

* ``!counting`` typed in the counting channel opened the manager *and* was
  deleted and logged as ``counting.invalid``.
* Word Chain's create form asked for an "Allowed word" and only said "only
  apple is allowed" after submitting; the manager kept saying "No active
  chains" until Refresh.
* Setup: the Staff role created in step 3 had to be picked again in step 7,
  and opening Advanced alone printed ``in_progress`` / step ``depth``.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from cogs.counting import handler
from core.runtime.message_pipeline import is_bot_command


class _Bot:
    def __init__(self, *names: str) -> None:
        self._names = set(names)

    def get_command(self, name: str):
        return object() if name in self._names else None


# --- counting ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("!counting", True),
        ("!Counting", True),
        ("!counting reset", True),
        ("!notacommand", False),
        ("12", False),
        ("2+3", False),
        ("", False),
        (None, False),
    ],
)
def test_is_bot_command(content, expected):
    assert is_bot_command(_Bot("counting"), content) is expected


@pytest.mark.asyncio
async def test_command_in_counting_channel_is_not_a_move(monkeypatch):
    from cogs.counting_cog import CountingCog

    cog = CountingCog(_Bot("counting"))
    cog.count_data = {"1": {"channels": {"2": {"mode": "normal", "current_count": 4}}}}
    decide = MagicMock()
    apply = AsyncMock()
    monkeypatch.setattr(handler, "compute_decision", decide)
    monkeypatch.setattr(handler, "apply_decision", apply)
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = 2
    message = SimpleNamespace(
        content="!counting",
        channel=channel,
        guild=SimpleNamespace(id=1),
        author=SimpleNamespace(id=3),
    )
    assert await cog._process_counting_message(message) is False
    decide.assert_not_called()
    apply.assert_not_called()


# --- Word Chain ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_chain_form_states_the_rule_before_submit():
    from cogs.chain_cog import _CreateChainModal

    modal = _CreateChainModal(cog=MagicMock())
    assert "only word" in modal.word_input.label.lower()
    assert "deleted" in (modal.word_input.placeholder or "")
    assert len(modal.word_input.label) <= 45


@pytest.mark.asyncio
async def test_chain_manager_explains_the_rule_when_empty(monkeypatch):
    from cogs import chain_cog

    monkeypatch.setattr(
        chain_cog.db, "get_all_chain_channels", AsyncMock(return_value=[])
    )
    ctx = SimpleNamespace(author=MagicMock(id=1), guild=SimpleNamespace(id=5))
    view = chain_cog._ChainMenuView(ctx, cog=MagicMock())
    embed = await view.build_embed()
    assert "anything else is deleted" in embed.description
    assert "Create Chain" in embed.description


def _create_interaction():
    response = SimpleNamespace(
        send_message=AsyncMock(),
        edit_message=AsyncMock(),
        is_done=MagicMock(return_value=False),
    )
    return SimpleNamespace(
        guild_id=5,
        user=SimpleNamespace(id=1),
        response=response,
        followup=SimpleNamespace(send=AsyncMock()),
        message=SimpleNamespace(edit=AsyncMock()),
    )


def _patch_create(monkeypatch):
    from cogs import chain_cog

    channel = SimpleNamespace(id=9, mention="#meeting-plans")
    monkeypatch.setattr(chain_cog, "_resolve_channel", lambda i, raw: channel)
    monkeypatch.setattr(
        chain_cog.chain_service,
        "create_chain",
        AsyncMock(return_value=SimpleNamespace(status="created", new_value="apple")),
    )
    return chain_cog


@pytest.mark.asyncio
async def test_chain_create_refreshes_the_manager_through_the_interaction(monkeypatch):
    chain_cog = _patch_create(monkeypatch)
    panel = SimpleNamespace(build_embed=AsyncMock(return_value="EMBED"))
    modal = chain_cog._CreateChainModal(cog=MagicMock(), panel=panel)
    modal.channel_input._value = ""
    modal.word_input._value = "apple"
    interaction = _create_interaction()
    await modal.on_submit(interaction)
    # Interaction edit, not the channel-message endpoint: works on an
    # ephemeral panel opened from slash Help too (Codex P2 on #2492).
    interaction.response.edit_message.assert_awaited_once_with(
        embed="EMBED", view=panel
    )
    interaction.message.edit.assert_not_called()
    assert "apple" in interaction.followup.send.await_args.args[0]


@pytest.mark.asyncio
async def test_chain_create_without_panel_still_confirms(monkeypatch):
    chain_cog = _patch_create(monkeypatch)
    modal = chain_cog._CreateChainModal(cog=MagicMock())
    modal.channel_input._value = ""
    modal.word_input._value = "apple"
    interaction = _create_interaction()
    await modal.on_submit(interaction)
    interaction.response.edit_message.assert_not_called()
    assert "apple" in interaction.response.send_message.await_args.args[0]


# --- setup -----------------------------------------------------------------------


def _flow():
    from views.setup.essential_setup import EssentialFlow

    author = MagicMock(spec=discord.Member)
    author.id = 1
    role = SimpleNamespace(id=77)
    guild = SimpleNamespace(
        id=5,
        get_role={77: role}.get,
        me=SimpleNamespace(guild_permissions=discord.Permissions.none()),
    )
    return EssentialFlow(author, guild)


@pytest.mark.asyncio
async def test_moderator_role_is_offered_again_in_the_help_desk_step(monkeypatch):
    from views.setup.essential_setup import HelpDeskStep, ModeratorsStep

    flow = _flow()
    step3 = ModeratorsStep(flow)
    step3.mod_role_id = 77
    monkeypatch.setattr(step3, "_set", AsyncMock())
    monkeypatch.setattr(step3, "complete", AsyncMock())
    await step3.apply(MagicMock())
    assert flow.staff_role_id == 77

    step7 = HelpDeskStep(flow)
    assert step7.staff_role_id == 77
    assert "already picked" in step7.render().description


@pytest.mark.asyncio
async def test_help_desk_step_without_moderators_offers_only_feasible_choices():
    from views.setup.essential_setup import HelpDeskStep

    step7 = HelpDeskStep(_flow())
    assert step7.staff_role_id is None
    assert "Pick an existing staff role" in step7.render().description
    assert "Create a Staff role for me" not in step7.render().description
    flow = _flow()
    flow.guild.me.guild_permissions.manage_roles = True
    assert "Create a Staff role for me" in HelpDeskStep(flow).render().description


def test_setup_status_uses_plain_words():
    from cogs.setup._helpers import build_status_embed
    from services.setup_session import SetupSession

    session = SetupSession(
        guild_id=1,
        guild_name="x",
        owner_id=99,
        setup_status="in_progress",
        setup_channel_id=None,
        setup_message_id=None,
        last_readiness_score=None,
        current_step="depth",
        delegated_admins=(),
    )
    embed = build_status_embed(session, pending_ops=0)
    # Neutral: Essential Setup shares these states (Codex P2 on #2492).
    assert "Started, not finished" in embed.description
    assert "in_progress" not in embed.description
    assert "Advanced" not in embed.description
    step = next(f for f in embed.fields if f.name == "Current step")
    assert step.value.startswith("advanced editor open")
    assert "depth" not in step.value
