"""Timed prize access asks for everything in one form.

The prize panel's **Timed Access** button used to ask for the winner, then
answer that submitted form with a second form for the minutes. Discord refuses
that response type for a form submission, so the button could never finish.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services.giveaway_config import MAX_PROOF_MINUTES
from views import proof_channel as pc

# ruff: noqa: S101

DISBOT = Path(__file__).resolve().parents[3] / "disbot"
PROOF = SimpleNamespace(mention="#proof")
WINNER = SimpleNamespace(id=99, mention="<@99>")


def _interaction(*, manager: bool = True) -> MagicMock:
    i = MagicMock(spec=discord.Interaction)
    i.user = SimpleNamespace(
        id=7, guild_permissions=discord.Permissions(manage_channels=manager)
    )
    i.guild = SimpleNamespace(id=1, owner_id=1)
    i.response = MagicMock()
    i.response.is_done = MagicMock(return_value=False)
    i.response.send_message = AsyncMock()
    i.response.send_modal = AsyncMock()
    i.response.defer = AsyncMock()
    i.followup = MagicMock()
    i.followup.send = AsyncMock()
    return i


def _cog(error: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        get_proof_channel=AsyncMock(return_value=PROOF),
        _grant_or_explain=AsyncMock(return_value=error),
    )


async def _open(cog, button: str) -> discord.ui.Modal:
    """Click a panel button and hand back the form it opened."""
    view = pc.PrizeManagerView(SimpleNamespace(author=SimpleNamespace(id=7)), cog)
    i = _interaction()
    await getattr(view, button).callback(i)
    return i.response.send_modal.await_args.args[0]


def _fill(modal: discord.ui.Modal, **values: str) -> None:
    for name, value in values.items():
        getattr(modal, name)._value = value


@pytest.mark.asyncio
async def test_timed_access_grants_for_the_given_minutes_from_one_form():
    cog = _cog()
    modal = await _open(cog, "btn_timed")
    _fill(modal, winner_input="<@99>", duration_input=" 15 ")
    i = _interaction()
    with patch.object(pc, "_parse_member", return_value=WINNER):
        await modal.on_submit(i)

    i.response.send_modal.assert_not_awaited()
    cog._grant_or_explain.assert_awaited_once_with(
        PROOF, WINNER, actor_id=7, minutes=15
    )
    assert "15" in i.followup.send.await_args.args[0]


@pytest.mark.asyncio
async def test_plain_access_asks_for_no_minutes_and_sets_none():
    cog = _cog()
    modal = await _open(cog, "btn_grant")
    assert [c.label for c in modal.children] == ["Winner (mention, ID, or name)"]
    _fill(modal, winner_input="<@99>")
    i = _interaction()
    with patch.object(pc, "_parse_member", return_value=WINNER):
        await modal.on_submit(i)
    cog._grant_or_explain.assert_awaited_once_with(
        PROOF, WINNER, actor_id=7, minutes=None
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("raw", ["", "0", "-5", "ten", "²", str(MAX_PROOF_MINUTES + 1)])
async def test_a_bad_duration_is_explained_and_grants_nothing(raw):
    cog = _cog()
    modal = await _open(cog, "btn_timed")
    _fill(modal, winner_input="<@99>", duration_input=raw)
    i = _interaction()
    with patch.object(pc, "_parse_member", return_value=WINNER):
        await modal.on_submit(i)
    cog._grant_or_explain.assert_not_awaited()
    assert "whole number of minutes" in i.response.send_message.await_args.args[0]


@pytest.mark.asyncio
async def test_a_failed_grant_is_reported_instead_of_a_success():
    cog = _cog(error="❌ no")
    modal = await _open(cog, "btn_timed")
    _fill(modal, winner_input="<@99>", duration_input="15")
    i = _interaction()
    with patch.object(pc, "_parse_member", return_value=WINNER):
        await modal.on_submit(i)
    assert i.followup.send.await_args.args[0] == "❌ no"


def _forms_opened_from_forms() -> tuple[int, list[str]]:
    """Every ``on_submit`` in the bot, and those that open a form themselves."""
    seen, bad = 0, []
    for path in sorted(DISBOT.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.AsyncFunctionDef) or node.name != "on_submit":
                continue
            seen += 1
            bad += [
                f"{path.relative_to(DISBOT)}:{call.lineno}"
                for call in ast.walk(node)
                if isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and call.func.attr == "send_modal"
            ]
    return seen, bad


def test_no_submitted_form_is_answered_with_another_form():
    seen, bad = _forms_opened_from_forms()
    assert seen > 50, "the scan found almost no forms; it is probably broken"
    assert not bad, f"Discord refuses a form in reply to a form: {bad}"
