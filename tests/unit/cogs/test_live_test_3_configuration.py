"""Configuration that agrees with itself (ChatGPT's third live test, batch 3).

* Time Roles listed XP-only rewards at "0 day(s)" while Diagnostics counted
  none, and nothing said how a role with both rules is given.
* The Word Chain manager still showed a chain after deleting it.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs import chain_cog
from services import role_automation
from views.roles.time_roles_panel import TimeRolesPanel
from views.roles.xp_roles_panel import XpRolesPanel

# ruff: noqa: S101


def _row(name, days=0, level=None, auto=False):
    return {
        "role_name": name, "role_id": None, "days_required": days,
        "level_required": level, "xp_auto_assign": auto,
    }


OCEAN = _row("Ocean", level=2, auto=True)          # XP only
PAUSED = _row("Reef", level=4, auto=False)         # XP only, paused
REGULAR = _row("Regular", 30, level=10, auto=True)  # both
SUNSET = _row("Sunset", 1)                         # days only
MEMBER = _row("Member", 0)                         # days only, from day 0
ROWS = [OCEAN, PAUSED, REGULAR, SUNSET, MEMBER]


@pytest.fixture
def ctx():
    guild = MagicMock(spec=discord.Guild)
    guild.id = 7
    # discord.utils.get dispatches to an async iterator for an unconstrained mock.
    guild.roles = [SimpleNamespace(name=row["role_name"]) for row in ROWS]
    guild.me = None
    with (
        patch("utils.db.get_role_thresholds", new=AsyncMock(return_value=ROWS)) as rows,
        patch("views.roles.time_roles_panel._row_is_stale", return_value=False),
        patch("views.roles.xp_roles_panel._row_is_stale", return_value=False),
    ):
        yield SimpleNamespace(guild=guild, author=MagicMock(id=1), rows=rows)


@pytest.mark.asyncio
async def test_time_roles_lists_exactly_the_tiers_the_engine_uses(ctx):
    text = (await TimeRolesPanel(ctx).build_embed()).description
    tiers = [t.role_name for t in role_automation.time_thresholds_from_rows(ROWS)]
    assert tiers == ["Regular", "Sunset", "Member"]
    assert [line.split("**")[1] for line in text.splitlines()] == tiers
    assert "Ocean" not in text and "Reef" not in text


@pytest.mark.asyncio
async def test_a_role_with_both_rules_says_how_they_combine(ctx):
    roles = {i: SimpleNamespace(id=i, name=row["role_name"]) for i, row in enumerate(ROWS, 101)}
    ctx.guild.roles = list(roles.values())
    ctx.guild.get_role.side_effect = roles.get
    ctx.rows.return_value = [{**row, "role_id": i} for i, row in enumerate(ROWS, 101)]
    time_text = (await TimeRolesPanel(ctx).build_embed()).description
    assert "**Regular** — 30 days **or** level 10, whichever comes first" in time_text
    assert "**Sunset** — 1 day\n" in time_text
    xp_text = (await XpRolesPanel(ctx).build_embed()).description
    assert "**Regular** — or after 30 days in the server" in xp_text
    assert "**Ocean**\n" in xp_text  # nothing about days


@pytest.mark.asyncio
async def test_namesakes_without_links_are_paused_in_both_panels(ctx):
    time_text = (await TimeRolesPanel(ctx).build_embed()).description
    xp_text = (await XpRolesPanel(ctx).build_embed()).description
    assert "**Sunset** — 1 day — *paused, no role ID*" in time_text
    assert "**Ocean** — *paused, no role ID*" in xp_text
    assert "**Regular** — *paused, no role ID*" in xp_text
    assert "or after" not in xp_text


@pytest.mark.asyncio
async def test_a_paused_level_is_not_promised_in_time_roles(ctx):
    ctx.rows.return_value = [_row("Regular", 30, level=10, auto=False)]
    text = (await TimeRolesPanel(ctx).build_embed()).description
    assert "30 days (its level 10 reward is paused)" in text


@pytest.mark.asyncio
async def test_only_xp_rewards_means_no_time_roles(ctx):
    ctx.rows.return_value = [OCEAN]
    panel = TimeRolesPanel(ctx)
    assert "XP Roles" in (await panel.build_embed()).description
    interaction = MagicMock()
    interaction.response.send_message = AsyncMock()
    await panel.remove_btn.callback(interaction)
    assert "No thresholds" in interaction.response.send_message.await_args.args[0]


@pytest.mark.asyncio
async def test_clear_missing_leaves_xp_rewards_alone(ctx):
    ctx.rows.return_value = [OCEAN]
    interaction = MagicMock()
    interaction.response.send_message = AsyncMock()
    with (
        patch("views.roles.time_roles_panel._row_is_stale", return_value=True),
        patch.object(role_automation, "clear_time_threshold", new=AsyncMock()) as clear,
    ):
        await TimeRolesPanel(ctx).clear_missing_btn.callback(interaction)
    clear.assert_not_awaited()
    assert "No missing-role" in interaction.response.send_message.await_args.args[0]


def test_a_paused_xp_reward_is_never_handed_out_on_day_zero():
    """It has no day rule; treating 0 as one would give it to everybody."""
    assert not role_automation.is_time_tier(PAUSED)
    assert role_automation.time_thresholds_from_rows([PAUSED]) == ()


# ---------------------------------------------------------------- Word Chain


def _interaction():
    state = {"done": False}

    async def _edit(**_kw):
        state["done"] = True

    return SimpleNamespace(
        guild_id=5,
        user=SimpleNamespace(id=1),
        response=SimpleNamespace(
            send_message=AsyncMock(),
            edit_message=AsyncMock(side_effect=_edit),
            is_done=lambda: state["done"],
        ),
        followup=SimpleNamespace(send=AsyncMock()),
    )


CHANGES = [
    (chain_cog._DeleteChainModal, "delete_chain", "deleted"),
    (chain_cog._SetLimitModal, "set_word_limit", "limit set to 5"),
    (chain_cog._ClearLimitModal, "set_word_limit", "limit removed"),
]


def _submit(monkeypatch, modal_cls, service_fn, panel):
    channel = SimpleNamespace(id=9, mention="#chain")
    monkeypatch.setattr(chain_cog, "_resolve_channel", lambda i, raw: channel)
    result = SimpleNamespace(status="ok", applied=True)
    monkeypatch.setattr(chain_cog.chain_service, service_fn, AsyncMock(return_value=result))
    modal = modal_cls(MagicMock(), panel)
    if hasattr(modal, "limit_input"):
        modal.limit_input._value = "5"
    return modal


@pytest.mark.asyncio
@pytest.mark.parametrize(("modal_cls", "service_fn", "said"), CHANGES)
async def test_every_chain_change_refreshes_the_manager(monkeypatch, modal_cls, service_fn, said):
    panel = SimpleNamespace(build_embed=AsyncMock(return_value="EMBED"))
    interaction = _interaction()
    await _submit(monkeypatch, modal_cls, service_fn, panel).on_submit(interaction)
    interaction.response.edit_message.assert_awaited_once_with(embed="EMBED", view=panel)
    assert said in interaction.followup.send.await_args.args[0]


@pytest.mark.asyncio
async def test_a_failed_refresh_still_says_the_chain_is_gone(monkeypatch):
    panel = SimpleNamespace(build_embed=AsyncMock(side_effect=OSError("db down")))
    interaction = _interaction()
    modal = _submit(monkeypatch, chain_cog._DeleteChainModal, "delete_chain", panel)
    await modal.on_submit(interaction)
    assert "deleted" in interaction.response.send_message.await_args.args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("button", ["btn_create", "btn_delete", "btn_setlimit", "btn_clearlimit"])
async def test_the_manager_hands_itself_to_every_form(button):
    ctx = SimpleNamespace(author=MagicMock(id=1), guild=SimpleNamespace(id=5))
    view = chain_cog._ChainMenuView(ctx, cog=MagicMock())
    interaction = MagicMock()
    interaction.response.send_modal = AsyncMock()
    await getattr(view, button).callback(interaction)
    assert interaction.response.send_modal.await_args.args[0].panel is view
