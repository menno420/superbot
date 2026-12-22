"""The "My Stats" pages, the private key form, and the typed command."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

from cogs.btd6 import _unified
from services import btd6_profile_service as profiles
from utils.btd6 import player_stats
from views.btd6 import profile_view

KEY = "oak_0123456789abcdefTEST"


def _done(black=True):
    return {"completed": True, "completedWithoutLoadingSave": black}


SAVE = {
    "rank": 157,
    "veteranRank": 19,
    "monkeyMoney": 61690,
    "towerXP": {"DartMonkey": 16430225},
    "acquiredUpgrades": {"Sharp Shots": True, "Dart Paragon": True, "Off": False, "Sentry Paragon": True},
    "unlockedHeroes": {"Quincy": True, "Sheriff": True},
    "instaTowers": {"DartMonkey": {"100": 2, "025": 1, "300": 0}},
    "powers": {"CashDrop": {"quantity": 94}, "Odd": None},
    "mapProgress": {
        "InTheLoop": {"difficulty": {"Hard": {"single": {"Clicks": _done(), "Standard": _done()}}}},
        "XFactor": {"difficulty": {"Hard": {"single": {"Clicks": _done(False)}}}},
        "DarkCastle": {"difficulty": {"Easy": {"single": {"Standard": _done()}}}},
    },
}
PUBLIC = {
    "displayName": "*Test* Player",
    "rank": 157,
    "avatarURL": "https://static-api.nkstatic.com/a.png",
    "gameplay": {"gameCount": 6212, "damageDoneToBosses": -5},
    "bloonsPopped": {"bloonsPopped": 3587670130},
    "towersPlaced": {"MonkeyBuccaneer": 36409, "DartMonkey": 54439, "IceMonkey": 0},
    "bossBadgesNormal": {"Lych": 9},
    "bossBadgesElite": {"Vortex": 1},
    "_medalsSinglePlayer": {"Clicks": 84, "CHIMPS-BLACK": 80},
    "_medalsRace": {"GoldSilver": 3},
}


def _text(save, public, page):
    embed = profile_view.build_profile_embed(profiles.PlayerProfile(save, public), page)
    assert len(embed) <= 6000
    assert len(embed.fields) <= 25
    return "\n".join([embed.title, embed.description or "", *(f"{f.name}\n{f.value}" for f in embed.fields), embed.footer.text])


@pytest.mark.parametrize(
    "page,expected",
    [
        ("overview", ["\\*Test\\* Player", "Level 157 · Veteran level 19", "Played: **6,212**", "Monkey Money: **61,690**", "Bloons: **3.59 billion**"]),
        ("monkeys", ["1. Dart Monkey: **54,439**\n2. Monkey Buccaneer: **36,409**", "Dart Monkey: **16.43 million**"]),
        ("maps", ["CHIMPS: **84** (black: **80**)", "Dark Castle"]),
        ("events", ["Lych: **9** normal, **0** elite", "Vortex: **0** normal, **1** elite", "Gold Silver: **3**"]),
        ("collection", ["Heroes: **1**", "Upgrades: **2**", "Paragons: **1**", "Owned: **3** (2 different)", "Tier 5: **1**", "In stock: **94**"]),
    ],
)
def test_pages(page, expected):
    text = _text(SAVE, PUBLIC, page)
    for part in expected:
        assert part in text
    assert "sent only part" not in text


def test_medals_are_counted_from_the_save_without_a_public_profile():
    text = _text(SAVE, {}, "maps")
    assert "CHIMPS: **2** (black: **1**)" in text
    assert "sent only part" in text


@pytest.mark.parametrize("page", list(profile_view.PAGES))
@pytest.mark.parametrize("junk", [{}, None, [], "x", -1, {"a": None, "b": [1], "c": "x"}])
def test_odd_or_missing_sections_never_break_a_page(page, junk):
    keys = [*SAVE, *PUBLIC, "stats", "quests", "achievementsClaimed", "unlockedTowers"]
    doc = dict.fromkeys(keys, junk)
    _text(doc, doc, page)
    _text({}, {}, page)


def test_numbers():
    assert player_stats.number(-1) is None
    assert player_stats.number(True) is None
    assert player_stats.number(float("inf")) is None
    assert player_stats.short(9_999_999) == "9,999,999"
    assert player_stats.pretty("DanDMonke") == "Dan D Monke"


def test_foreign_picture_addresses_are_ignored():
    public = {**PUBLIC, "avatarURL": "https://evil.example/static-api.nkstatic.com"}
    embed = profile_view.build_profile_embed(profiles.PlayerProfile(SAVE, public))
    assert embed.thumbnail.url is None


def _interaction():
    return SimpleNamespace(
        user=SimpleNamespace(id=7),
        response=SimpleNamespace(
            is_done=lambda: True,
            edit_message=AsyncMock(),
        ),
        followup=SimpleNamespace(send=AsyncMock()),
    )


async def _submit(monkeypatch, outcome):
    monkeypatch.setattr(profiles, "load_profile", AsyncMock(side_effect=[outcome]))
    modal = profile_view.PlayerKeyModal()
    modal.key._value = KEY
    interaction = _interaction()
    await modal.on_submit(interaction)
    sent = interaction.followup.send.await_args.kwargs
    assert sent["ephemeral"] is True
    assert KEY not in repr(sent)
    return sent


async def test_the_form_answers_privately(monkeypatch):
    sent = await _submit(monkeypatch, profiles.PlayerProfile(SAVE, PUBLIC))
    assert "Test" in sent["embed"].title
    assert [b.label for b in sent["view"].children] == ["Overview", "Monkeys", "Maps", "Events", "Collection"]


@pytest.mark.parametrize(
    "error,says",
    [
        (profiles.InvalidKeyError(), "doesn't work"),
        (profiles.ProfileUnavailableError(), "isn't answering"),
        (profiles.LookupCooldownError(9), "9 seconds"),
    ],
)
async def test_the_form_explains_a_failure(monkeypatch, error, says):
    assert says in (await _submit(monkeypatch, error))["content"]


async def test_a_page_button_switches_the_page():
    view = profile_view.PlayerStatsView(SimpleNamespace(id=7), profiles.PlayerProfile(SAVE, PUBLIC))
    interaction = _interaction()
    await view._buttons["maps"].callback(interaction)
    assert "Maps" in interaction.response.edit_message.await_args.kwargs["embed"].title
    assert [p for p, b in view._buttons.items() if b.disabled] == ["maps"]


@pytest.mark.parametrize("can_delete", [True, False])
async def test_a_key_typed_in_the_channel_is_removed(can_delete):
    forbidden = discord.Forbidden(SimpleNamespace(status=403, reason=""), "no")
    ctx = SimpleNamespace(
        author=SimpleNamespace(id=7),
        send=AsyncMock(),
        message=SimpleNamespace(delete=AsyncMock(side_effect=None if can_delete else forbidden)),
    )
    await _unified.profile_prefix.callback(ctx, pasted=KEY)
    ctx.message.delete.assert_awaited_once()
    first = ctx.send.await_args_list[0].args[0]
    assert ("I removed" in first) is can_delete
    assert KEY not in first
    assert ctx.send.await_args.kwargs["view"].children[0].label == "Enter my key"


def test_the_slash_command_has_no_key_option():
    assert _unified.profile_slash.parameters == []
