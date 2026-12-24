"""Unit tests for :mod:`services.rank_providers` (PR G).

Pins:

* Provider registry exposes the canonical categories.
* Historical aliases (``!minelb``, ``!dm_lb``, ``!rpslb``,
  ``!countlb``, ``lb``, ``rankings``, etc.) resolve to the same
  providers they previously mapped to in
  ``cogs.leaderboard_cog.ALIASES_MAP``.
* Each provider's ``top`` returns ranked :class:`RankEntry` rows
  with provider-specific formatting baked into ``label``.
* Each provider's ``member_rank`` returns ``(rank, value)`` for an
  on-board user and ``(None, None)`` for an off-board user.
* The shared embed renderer in ``leaderboard_cog`` uses providers'
  ``empty_hint`` when ``top`` returns no rows.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs.leaderboard_cog import _build_provider_embed
from services.rank_providers import (
    ALIASES,
    RankEntry,
    get_provider,
    provider_names,
)

pytestmark = pytest.mark.usefixtures("scorebook")


def _guild() -> MagicMock:
    guild = MagicMock(spec=discord.Guild)
    guild.id = 42
    return guild


# ---------------------------------------------------------------------------
# Registry shape
# ---------------------------------------------------------------------------


def test_registry_exposes_canonical_categories():
    assert set(provider_names()) == {
        "xp",
        "messages",
        "coins",
        "jobs",
        "quiz",
        "runs",
        "duelruns",
        "battles",
        "mining",
        "creatures",
        "fishing",
        "farm",
        "gamexp",
        "crafting",
        "deathmatch",
        "rps",
        "counting",
        "karma",
    }


def test_get_provider_returns_none_for_unknown_name():
    assert get_provider("not_a_category") is None
    assert get_provider("") is None


def test_get_provider_resolves_canonical_names():
    for name in ("xp", "coins", "mining", "deathmatch", "rps", "counting"):
        provider = get_provider(name)
        assert provider is not None
        assert provider.name == name


def test_historical_aliases_match_pre_pr_g_map():
    """The alias map mirrors the historical
    ``cogs.leaderboard_cog.ALIASES_MAP`` so existing operator
    shortcuts keep resolving to the same provider.
    """
    expected = {
        "minelb": "mining",
        "miningleaderboard": "mining",
        "dm_leaderboard": "deathmatch",
        "dm_lb": "deathmatch",
        "board": "deathmatch",
        "rpslb": "rps",
        "countlb": "counting",
        "counting_leaderboard": "counting",
        "lb": "xp",
        "rankings": "xp",
    }
    for alias, canonical in expected.items():
        assert ALIASES.get(alias) == canonical
        assert (get_provider(alias) or MagicMock()).name == canonical


def test_each_provider_declares_a_registered_card_theme():
    """Every provider's leaderboard-card skin must be a real engine theme so
    the boards render in a known palette (not silently fall back)."""
    from utils.card_render import THEMES

    for name in provider_names():
        provider = get_provider(name)
        assert provider is not None
        assert provider.card_theme in THEMES, f"{name}: {provider.card_theme!r}"


def test_card_themes_are_differentiated_across_categories():
    """The whole point of the slice: boards are not all one skin."""
    themes = {get_provider(n).card_theme for n in provider_names()}  # type: ignore[union-attr]
    assert len(themes) >= 3


def test_each_provider_has_select_metadata():
    """Select options in the leaderboard view come from providers —
    every provider must declare label/emoji/title so the registry
    can drive the dropdown without per-cog overrides.
    """
    for name in provider_names():
        provider = get_provider(name)
        assert provider is not None
        assert provider.display_title
        assert provider.select_label
        assert provider.empty_hint


# ---------------------------------------------------------------------------
# XP provider
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_xp_top_returns_rank_entries():
    provider = get_provider("xp")
    rows = [
        {"user_id": 1, "xp": 250, "level": 5},
        {"user_id": 2, "xp": 100, "level": 2},
    ]
    with patch(
        "services.rank_providers.db.fetchall",
        new_callable=AsyncMock,
        return_value=rows,
    ), patch(
        "services.rank_providers.resources.member_display",
        side_effect=lambda g, uid: f"User{uid}",
    ):
        entries = await provider.top(_guild())
    assert len(entries) == 2
    assert isinstance(entries[0], RankEntry)
    assert "User1" in entries[0].label
    assert "Level 5" in entries[0].label
    assert "250 XP" in entries[0].label


@pytest.mark.asyncio
async def test_top_entries_carry_structured_projection_for_the_image_card():
    """Every category populates ``name``/``score``/``value_text`` so the
    leaderboard image card can draw bars without re-parsing ``label``.

    Each provider is exercised through its own ``top`` so the projection is
    pinned end-to-end (not just on the dataclass default).
    """
    cases = [
        ("xp", "db.fetchall", [{"user_id": 1, "xp": 250, "level": 5}], 250.0),
        ("coins", "score_service.ranking", [(1, 99)], 99.0),
        (
            "deathmatch",
            "db.get_deathmatch_leaderboard",
            [{"user_id": 1, "wins": 7, "losses": 2}],
            7.0,
        ),
        (
            "karma",
            "db.top_karma",
            [{"user_id": 1, "karma_points": 12}],
            12.0,
        ),
    ]
    for cat, target, rows, expected_score in cases:
        provider = get_provider(cat)
        assert provider is not None
        with patch(
            f"services.rank_providers.{target}",
            new_callable=AsyncMock,
            return_value=rows,
        ), patch(
            "services.rank_providers.resources.member_display",
            side_effect=lambda g, uid: f"User{uid}",
        ):
            entries = await provider.top(_guild())
        top = entries[0]
        assert top.name, cat
        assert "*" not in (top.name or ""), f"{cat}: name must be markdown-free"
        assert top.score == expected_score, cat
        assert top.value_text, cat


@pytest.mark.asyncio
async def test_xp_member_rank_finds_user_on_board():
    provider = get_provider("xp")
    rows = [
        {"user_id": 7, "xp": 500, "level": 10},
        {"user_id": 42, "xp": 250, "level": 5},
        {"user_id": 99, "xp": 100, "level": 2},
    ]
    with patch(
        "services.rank_providers.db.fetchall",
        new_callable=AsyncMock,
        return_value=rows,
    ):
        rank_pos, value = await provider.member_rank(_guild(), 42)
    assert rank_pos == 2
    assert value == "Level 5 (250 XP)"


@pytest.mark.asyncio
async def test_xp_member_rank_returns_none_when_off_board():
    provider = get_provider("xp")
    with patch(
        "services.rank_providers.db.fetchall",
        new_callable=AsyncMock,
        return_value=[{"user_id": 7, "xp": 500, "level": 10}],
    ):
        rank_pos, value = await provider.member_rank(_guild(), 999)
    assert rank_pos is None
    assert value is None


# ---------------------------------------------------------------------------
# Coins / Mining / Deathmatch / RPS / Counting providers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_coin_board_ranks_what_was_earned_not_the_balance(scorebook):
    provider = get_provider("coins")
    scorebook.rows = [(1, 9999)]
    with patch(
        "services.rank_providers.db.fetchall",
        side_effect=AssertionError("the balance is not read"),
    ), patch(
        "services.rank_providers.resources.member_display",
        return_value="Alice",
    ):
        entries = await provider.top(_guild())
    assert "Alice" in entries[0].label
    assert "9,999 🪙 earned" in entries[0].label


@pytest.mark.asyncio
async def test_mining_top_caps_at_ten_entries(scorebook):
    provider = get_provider("mining")
    scorebook.rows = [(uid, uid * 10) for uid in range(1, 20)]
    with patch(
        "services.rank_providers.resources.member_display",
        side_effect=lambda g, uid: f"U{uid}",
    ):
        entries = await provider.top(_guild())
    assert len(entries) == 10


@pytest.mark.asyncio
async def test_creatures_top_renders_caught_and_species():
    provider = get_provider("creatures")
    # top_collectors → [(user_id, total_caught, unique_species)]
    rows = [(1, 12, 8), (42, 5, 4)]
    with patch(
        "services.rank_providers.db.top_collectors",
        new_callable=AsyncMock,
        return_value=rows,
    ), patch(
        "services.rank_providers.creature_names",
        return_value=["a", "b"],
    ), patch(
        "services.rank_providers.resources.member_display",
        side_effect=lambda g, uid: f"U{uid}",
    ):
        entries = await provider.top(_guild())
    assert len(entries) == 2
    assert isinstance(entries[0], RankEntry)
    assert "U1" in entries[0].label
    assert "12 caught" in entries[0].label
    assert "8 species" in entries[0].label


@pytest.mark.asyncio
async def test_creatures_top_caps_at_ten():
    provider = get_provider("creatures")
    rows = [(uid, uid * 2, uid) for uid in range(1, 20)]
    with patch(
        "services.rank_providers.db.top_collectors",
        new_callable=AsyncMock,
        return_value=rows,
    ), patch(
        "services.rank_providers.creature_names",
        return_value=["a"],
    ), patch(
        "services.rank_providers.resources.member_display",
        side_effect=lambda g, uid: f"U{uid}",
    ):
        entries = await provider.top(_guild())
    assert len(entries) == 10


@pytest.mark.asyncio
async def test_creatures_member_rank_on_and_off_board():
    provider = get_provider("creatures")
    rows = [(1, 12, 8), (42, 5, 4)]
    with patch(
        "services.rank_providers.db.top_collectors",
        new_callable=AsyncMock,
        return_value=rows,
    ), patch(
        "services.rank_providers.creature_names",
        return_value=["a"],
    ):
        rank_pos, value = await provider.member_rank(_guild(), 42)
        assert rank_pos == 2
        assert value == "5 caught (4 species)"

        missing_pos, missing_value = await provider.member_rank(_guild(), 999)
        assert missing_pos is None and missing_value is None


@pytest.mark.asyncio
async def test_creatures_alias_resolves():
    assert (get_provider("creaturelb") or MagicMock()).name == "creatures"
    assert (get_provider("creature") or MagicMock()).name == "creatures"


# ---------------------------------------------------------------------------
# Fishing provider (mirrors creatures — top_fishers → caught/species)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fishing_top_renders_caught_and_species():
    provider = get_provider("fishing")
    # top_fishers → [(user_id, total_caught, unique_species)]
    rows = [(1, 30, 9), (42, 7, 4)]
    with patch(
        "services.rank_providers.db.top_fishers",
        new_callable=AsyncMock,
        return_value=rows,
    ), patch(
        "services.rank_providers.fish_names",
        return_value=["a", "b"],
    ), patch(
        "services.rank_providers.resources.member_display",
        side_effect=lambda g, uid: f"U{uid}",
    ):
        entries = await provider.top(_guild())
    assert len(entries) == 2
    assert isinstance(entries[0], RankEntry)
    assert "U1" in entries[0].label
    assert "30 caught" in entries[0].label
    assert "9 species" in entries[0].label
    # structured projection drives the image card.
    assert entries[0].name == "U1"
    assert entries[0].score == 30.0
    assert entries[0].value_text == "30 caught"


@pytest.mark.asyncio
async def test_fishing_top_caps_at_ten():
    provider = get_provider("fishing")
    rows = [(uid, uid * 2, uid) for uid in range(1, 20)]
    with patch(
        "services.rank_providers.db.top_fishers",
        new_callable=AsyncMock,
        return_value=rows,
    ), patch(
        "services.rank_providers.fish_names",
        return_value=["a"],
    ), patch(
        "services.rank_providers.resources.member_display",
        side_effect=lambda g, uid: f"U{uid}",
    ):
        entries = await provider.top(_guild())
    assert len(entries) == 10


@pytest.mark.asyncio
async def test_fishing_member_rank_on_and_off_board():
    provider = get_provider("fishing")
    rows = [(1, 30, 9), (42, 7, 4)]
    with patch(
        "services.rank_providers.db.top_fishers",
        new_callable=AsyncMock,
        return_value=rows,
    ), patch(
        "services.rank_providers.fish_names",
        return_value=["a"],
    ):
        rank_pos, value = await provider.member_rank(_guild(), 42)
        assert rank_pos == 2
        assert value == "7 caught (4 species)"

        missing_pos, missing_value = await provider.member_rank(_guild(), 999)
        assert missing_pos is None and missing_value is None


@pytest.mark.asyncio
async def test_fishing_member_rank_reads_deep_list():
    """member_rank must query a deep list (limit=500), not the top-10 default,
    so a player ranked past 10th still resolves a rank."""
    provider = get_provider("fishing")
    mock_top = AsyncMock(return_value=[])
    with patch("services.rank_providers.db.top_fishers", mock_top), patch(
        "services.rank_providers.fish_names",
        return_value=["a"],
    ):
        await provider.member_rank(_guild(), 7)
    assert mock_top.await_args.kwargs.get("limit") == 500


@pytest.mark.asyncio
async def test_fishing_aliases_resolve():
    for alias in ("fishlb", "fishingleaderboard", "anglerlb"):
        assert (get_provider(alias) or MagicMock()).name == "fishing"


# ---------------------------------------------------------------------------
# Farm provider (top_farmers → chickens/coop_level, ranked by flock size)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_farm_top_renders_flock_and_coop():
    provider = get_provider("farm")
    # top_farmers → [(user_id, chickens, coop_level)]
    rows = [(1, 12, 3), (42, 1, 0)]
    with patch(
        "services.rank_providers.db.top_farmers",
        new_callable=AsyncMock,
        return_value=rows,
    ), patch(
        "services.rank_providers.resources.member_display",
        side_effect=lambda g, uid: f"U{uid}",
    ):
        entries = await provider.top(_guild())
    assert len(entries) == 2
    assert isinstance(entries[0], RankEntry)
    assert "U1" in entries[0].label
    assert "12 hens" in entries[0].label
    assert "coop Lv 3" in entries[0].label
    # singular "hen" for a one-hen starter flock.
    assert "1 hen (coop Lv 0)" in entries[1].label
    # structured projection drives the image card (score = flock size).
    assert entries[0].name == "U1"
    assert entries[0].score == 12.0
    assert entries[0].value_text == "12 🐔"


@pytest.mark.asyncio
async def test_farm_top_caps_at_ten():
    provider = get_provider("farm")
    rows = [(uid, uid * 2, uid) for uid in range(1, 20)]
    with patch(
        "services.rank_providers.db.top_farmers",
        new_callable=AsyncMock,
        return_value=rows,
    ), patch(
        "services.rank_providers.resources.member_display",
        side_effect=lambda g, uid: f"U{uid}",
    ):
        entries = await provider.top(_guild())
    assert len(entries) == 10


@pytest.mark.asyncio
async def test_farm_member_rank_on_and_off_board():
    provider = get_provider("farm")
    rows = [(1, 12, 3), (42, 7, 1)]
    with patch(
        "services.rank_providers.db.top_farmers",
        new_callable=AsyncMock,
        return_value=rows,
    ):
        rank_pos, value = await provider.member_rank(_guild(), 42)
        assert rank_pos == 2
        assert value == "7 hens (coop Lv 1)"

        missing_pos, missing_value = await provider.member_rank(_guild(), 999)
        assert missing_pos is None and missing_value is None


@pytest.mark.asyncio
async def test_farm_member_rank_reads_deep_list():
    """member_rank must query a deep list (limit=500), not the top-10 default,
    so a player ranked past 10th still resolves a rank."""
    provider = get_provider("farm")
    mock_top = AsyncMock(return_value=[])
    with patch("services.rank_providers.db.top_farmers", mock_top):
        await provider.member_rank(_guild(), 7)
    assert mock_top.await_args.kwargs.get("limit") == 500


@pytest.mark.asyncio
async def test_farm_aliases_resolve():
    for alias in ("farmlb", "farming", "chickenlb"):
        assert (get_provider(alias) or MagicMock()).name == "farm"


@pytest.mark.asyncio
async def test_deathmatch_member_rank_finds_w_l_record():
    provider = get_provider("deathmatch")
    rows = [
        {"user_id": 1, "wins": 5, "losses": 1},
        {"user_id": 42, "wins": 3, "losses": 2},
    ]
    with patch(
        "services.rank_providers.db.get_deathmatch_leaderboard",
        new_callable=AsyncMock,
        return_value=rows,
    ):
        rank_pos, value = await provider.member_rank(_guild(), 42)
    assert rank_pos == 2
    assert value == "3W / 2L"


@pytest.mark.asyncio
async def test_deathmatch_top_forwards_guild_id():
    """Regression (audit P0-2): the deathmatch board must query the
    caller's guild, not the global ``guild_id=0`` pool.
    """
    provider = get_provider("deathmatch")
    mock_lb = AsyncMock(return_value=[])
    with patch("services.rank_providers.db.get_deathmatch_leaderboard", mock_lb):
        await provider.top(_guild())
    mock_lb.assert_awaited_once()
    assert mock_lb.await_args.args == (42,)


@pytest.mark.asyncio
async def test_deathmatch_member_rank_forwards_guild_id():
    """Regression (audit P0-2): member_rank must also scope by guild."""
    provider = get_provider("deathmatch")
    mock_lb = AsyncMock(return_value=[])
    with patch("services.rank_providers.db.get_deathmatch_leaderboard", mock_lb):
        await provider.member_rank(_guild(), 7)
    mock_lb.assert_awaited_once()
    assert mock_lb.await_args.args == (42,)


@pytest.mark.asyncio
async def test_rps_top_shows_the_current_name():
    provider = get_provider("rps")
    rows = [{"user_id": 5, "name": "Bob", "wins": 4, "losses": 1, "ties": 2}]
    with patch(
        "services.rank_providers.db.rps_get_leaderboard",
        new_callable=AsyncMock,
        return_value=rows,
    ), patch(
        "services.rank_providers.resources.member_display",
        return_value="Bobby",
    ):
        entries = await provider.top(_guild())
    # "Bob" is what they were called at their first game.
    assert "Bobby" in entries[0].label
    assert "4W / 1L / 2T" in entries[0].label


@pytest.mark.asyncio
async def test_counting_aggregates_across_channels():
    provider = get_provider("counting")
    state = {
        "channels": {
            "100": {"leaderboard": {"1": 50, "2": 20}},
            "200": {"leaderboard": {"1": 10, "3": 15}},
        },
    }
    with patch(
        "services.rank_providers.db.get_counting_state",
        new_callable=AsyncMock,
        return_value=state,
    ), patch(
        "services.rank_providers.resources.member_display",
        side_effect=lambda g, uid: f"U{uid}",
    ):
        entries = await provider.top(_guild())
        rank_pos, value = await provider.member_rank(_guild(), 1)
    # User 1 has 50 + 10 = 60 counts across two channels.
    assert "U1" in entries[0].label
    assert "60" in entries[0].label
    assert rank_pos == 1
    assert value == "60 counts"


# ---------------------------------------------------------------------------
# Shared embed renderer in leaderboard_cog uses provider empty_hint
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_build_provider_embed_surfaces_empty_hint():
    provider = get_provider("mining")
    embed = await _build_provider_embed(provider, _guild())
    assert provider.empty_hint in (embed.description or "")


@pytest.mark.asyncio
async def test_build_provider_embed_applies_medal_prefixes():
    """First three entries get medal glyphs; the rest get ``#N`` prefixes."""
    provider = get_provider("xp")
    rows = [
        {"user_id": i, "xp": 1000 - i, "level": 10 - i}
        for i in range(1, 6)
    ]
    with patch(
        "services.rank_providers.db.fetchall",
        new_callable=AsyncMock,
        return_value=rows,
    ), patch(
        "services.rank_providers.resources.member_display",
        side_effect=lambda g, uid: f"U{uid}",
    ):
        embed = await _build_provider_embed(provider, _guild())
    description = embed.description or ""
    assert "🥇" in description
    assert "🥈" in description
    assert "🥉" in description
    assert "#4" in description
    assert "#5" in description
