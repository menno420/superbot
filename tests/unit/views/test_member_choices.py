"""A member's own choices: only theirs, only here, and really used by the view."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs import help_cog
from cogs.help.schemas import HELP_LOOK
from cogs.xp.schemas import XP_PARTICIPATION_SCHEMA, XP_PREFERENCE_SPECS
from core.runtime import participation_schema, user_config
from governance.models import GovernanceContext
from services import participation_mutation, xp_helpers
from services.help_projection import HelpProjection
from utils.db import user_participation as up_db
from views.profile.preference_scope import MyPreference
from views.scope_panel import open_scope


@pytest.fixture
def saved(monkeypatch):
    """The preference table; the pipeline, cache and accessors are the real ones."""
    rows: dict = {}

    async def _list(user_id, guild_id):
        return {
            "participation": [],
            "subscriptions": [],
            "visibility_overrides": [],
            "preferences": [
                {"key": k, "value": v}
                for (u, g, k), v in rows.items()
                if (u, g) == (user_id, guild_id)
            ],
        }

    async def _one(user_id, guild_id, key):
        value = rows.get((user_id, guild_id, key))
        return None if value is None else {"value": value}

    async def _put(*, user_id, guild_id, key, value, **_audit):
        rows[(user_id, guild_id, key)] = value

    async def _drop(*, user_id, guild_id, key, **_audit):
        rows.pop((user_id, guild_id, key), None)

    monkeypatch.setattr(up_db, "list_for_user", _list)
    monkeypatch.setattr(up_db, "get_preference", _one)
    monkeypatch.setattr(up_db, "upsert_preference_with_audit", _put)
    monkeypatch.setattr(up_db, "delete_preference_with_audit", _drop)
    monkeypatch.setattr(participation_mutation, "emit_audit_action", AsyncMock())
    monkeypatch.setattr(participation_mutation, "_emit", AsyncMock(return_value=True))
    user_config._CACHE.clear()
    yield rows
    user_config._CACHE.clear()


def _press(user_id: int, guild_id: int = 1) -> MagicMock:
    i = MagicMock(spec=discord.Interaction)
    i.user, i.guild_id = SimpleNamespace(id=user_id), guild_id
    i.response = MagicMock()
    i.response.is_done = MagicMock(return_value=False)
    i.response.defer = AsyncMock(
        side_effect=lambda **_k: setattr(i.response.is_done, "return_value", True)
    )
    i.followup = MagicMock(send=AsyncMock(), edit_message=AsyncMock())
    i.message = MagicMock()
    return i


async def _pick(user_id: int, setting: MyPreference, value: str, guild_id: int = 1):
    i = _press(user_id, guild_id)
    _, panel = await open_scope(i, setting)
    select = next(c for c in panel.children if isinstance(c, discord.ui.Select))
    select._values = [value]
    await select.callback(i)
    return panel


async def _help(user_id: int, guild_id: int = 1) -> discord.Embed:
    gctx = GovernanceContext(guild_id=guild_id, member=SimpleNamespace(id=user_id))
    embed, _ = await help_cog.build_help_home(
        gctx, HelpProjection.registry_defaults("user")
    )
    return embed


@pytest.mark.asyncio
async def test_short_help_is_only_for_who_chose_it_and_only_there(saved):
    await _pick(7, MyPreference("help", HELP_LOOK), "compact")
    mine, theirs, elsewhere = await _help(7), await _help(8), await _help(7, 2)
    assert not mine.fields and "`!games`" in mine.description
    assert theirs.fields and elsewhere.fields
    # The same parts, only shorter.
    assert all(f.name.split(" ", 1)[1] in mine.description for f in theirs.fields)


@pytest.mark.asyncio
async def test_back_to_the_standard_removes_the_choice(saved):
    panel = await _pick(7, MyPreference("help", HELP_LOOK), "compact")
    button = next(
        c for c in panel.children if getattr(c, "label", "") == "Use the standard"
    )
    await button.callback(_press(7))
    assert saved == {}
    assert (await _help(7)).fields


@pytest.mark.asyncio
async def test_a_value_no_longer_offered_counts_as_not_chosen(saved):
    saved[(7, 1, "xp.rank_embed_style")] = "rich"
    _, panel = await open_scope(_press(7), MyPreference("xp", XP_PREFERENCE_SPECS[0]))
    assert panel.state.own is None and panel.state.value == "Picture card"


@pytest.mark.asyncio
async def test_the_rank_choice_uses_the_same_panel_and_is_really_used(saved):
    """It was declared and shown for months, but nothing read it."""
    before = participation_schema.all_schemas()
    participation_schema.register(XP_PARTICIPATION_SCHEMA)
    try:
        await _pick(7, MyPreference("xp", XP_PREFERENCE_SPECS[0]), "compact")
        guild = SimpleNamespace(id=1)
        with (
            patch.object(xp_helpers, "build_rank_card_data", AsyncMock()),
            patch.object(
                xp_helpers,
                "_rank_embed_from_data",
                side_effect=lambda *_a: discord.Embed(title="Rank"),
            ),
            patch.object(xp_helpers, "fetch_avatar_png", AsyncMock()),
            patch.object(xp_helpers, "_render_rank_image", return_value=b"png"),
        ):

            async def card_for(user_id):
                _, card = await xp_helpers.build_rank_response(
                    MagicMock(), guild, "both", viewer=SimpleNamespace(id=user_id)
                )
                return card

            assert await card_for(7) is None
            assert await card_for(8) is not None
    finally:
        participation_schema._reset_for_tests()
        for schema in before.values():
            participation_schema.register(schema)
