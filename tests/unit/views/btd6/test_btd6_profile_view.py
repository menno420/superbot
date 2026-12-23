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


def _interaction(done=True):
    return SimpleNamespace(
        user=SimpleNamespace(id=7),
        response=SimpleNamespace(
            is_done=lambda: done,
            defer=AsyncMock(),
            edit_message=AsyncMock(),
            send_modal=AsyncMock(),
            send_message=AsyncMock(),
        ),
        followup=SimpleNamespace(send=AsyncMock()),
        original_response=AsyncMock(),
        edit_original_response=AsyncMock(),
    )


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    """The database table, as a dict."""
    rows: dict[int, str] = {}

    async def upsert(user_id, key):
        rows[user_id] = key

    async def get(user_id):
        return rows.get(user_id)

    async def delete(user_id):
        rows.pop(user_id, None)

    for name, fake in (("upsert_key", upsert), ("get_key", get), ("delete_key", delete)):
        monkeypatch.setattr(profiles.btd6_player_keys, name, fake)
    return rows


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
    assert [b.label for b in sent["view"].children] == ["Overview", "Monkeys", "Maps", "Events", "Collection", "Remember my key"]
    assert "not saved" in sent["embed"].footer.text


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
    view = profile_view.PlayerStatsView(SimpleNamespace(id=7), profiles.PlayerProfile(SAVE, PUBLIC), KEY)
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
    assert ctx.send.await_args.kwargs["view"].children[0].label == "Show my stats"


def test_the_slash_command_has_no_key_option():
    assert _unified.profile_slash.parameters == []


# --- remember and forget ------------------------------------------------------


async def test_looking_alone_saves_nothing(monkeypatch, keys):
    await _submit(monkeypatch, profiles.PlayerProfile(SAVE, PUBLIC))
    assert keys == {}


async def test_remember_then_forget(keys):
    view = profile_view.PlayerStatsView(
        SimpleNamespace(id=7), profiles.PlayerProfile(SAVE, PUBLIC), KEY
    )
    interaction = _interaction()
    await view._key_button.callback(interaction)
    assert keys == {7: KEY}
    assert view._key_button.label == "Forget my key"
    assert "is saved" in view.embed().footer.text
    assert interaction.followup.send.await_args.kwargs["ephemeral"] is True

    await view._key_button.callback(interaction)
    assert keys == {}
    assert view._key is None
    assert view._key_button not in view.children
    assert "not saved" in view.embed().footer.text
    assert KEY not in repr(interaction.followup.send.await_args_list)


@pytest.mark.parametrize("remembered", [True, False])
async def test_a_failed_change_is_said_and_keeps_the_button(monkeypatch, remembered):
    async def broken(*_args):
        raise RuntimeError("down")

    for name in ("upsert_key", "delete_key"):
        monkeypatch.setattr(profiles.btd6_player_keys, name, broken)
    view = profile_view.PlayerStatsView(
        SimpleNamespace(id=7),
        profiles.PlayerProfile(SAVE, PUBLIC),
        KEY,
        remembered=remembered,
    )
    interaction = _interaction()
    await view._key_button.callback(interaction)
    assert "couldn't" in interaction.followup.send.await_args.kwargs["content"]
    assert view._remembered is remembered
    interaction.edit_original_response.assert_not_awaited()


async def test_a_remembered_key_skips_the_form(monkeypatch, keys):
    keys[7] = KEY
    load = AsyncMock(return_value=profiles.PlayerProfile(SAVE, PUBLIC))
    monkeypatch.setattr(profiles, "load_profile", load)
    interaction = _interaction()
    await profile_view.open_profile(interaction)
    interaction.response.send_modal.assert_not_awaited()
    load.assert_awaited_once_with(7, KEY)
    sent = interaction.followup.send.await_args.kwargs
    assert sent["ephemeral"] is True
    assert sent["view"]._key_button.label == "Forget my key"


async def test_without_a_remembered_key_the_form_opens():
    interaction = _interaction(done=False)
    await profile_view.open_profile(interaction)
    assert isinstance(
        interaction.response.send_modal.await_args.args[0], profile_view.PlayerKeyModal
    )
    assert await profile_view.show_remembered_stats(interaction) is False


async def test_the_form_opens_when_the_database_is_down(monkeypatch):
    async def broken(*_args):
        raise RuntimeError("down")

    monkeypatch.setattr(profiles.btd6_player_keys, "get_key", broken)
    interaction = _interaction(done=False)
    await profile_view.open_profile(interaction)
    interaction.response.send_modal.assert_awaited_once()


async def test_a_remembered_key_that_stopped_working_can_be_replaced_or_forgotten(
    monkeypatch, keys
):
    keys[7] = KEY
    monkeypatch.setattr(
        profiles, "load_profile", AsyncMock(side_effect=profiles.InvalidKeyError())
    )
    interaction = _interaction()
    assert await profile_view.show_remembered_stats(interaction) is True
    sent = interaction.followup.send.await_args.kwargs
    assert "no longer works" in sent["content"]
    assert keys == {7: KEY}  # never deleted without the member's click
    enter, forget = sent["view"].children
    assert (enter.label, forget.label) == ("Enter another key", "Forget my key")
    await forget.callback(interaction)
    assert keys == {}


async def test_the_view_drops_the_key_when_it_times_out():
    view = profile_view.PlayerStatsView(
        SimpleNamespace(id=7), profiles.PlayerProfile(SAVE, PUBLIC), KEY
    )
    await view.on_timeout()
    assert view._key is None


async def test_panel_button_and_slash_command_go_straight_to_the_stats(monkeypatch, keys):
    from views.btd6.hub_panels import open_category

    keys[7] = KEY
    monkeypatch.setattr(
        profiles,
        "load_profile",
        AsyncMock(return_value=profiles.PlayerProfile(SAVE, PUBLIC)),
    )
    for opener in (
        lambda i: open_category(i, "profile"),
        _unified.profile_slash.callback,
    ):
        interaction = _interaction()
        await opener(interaction)
        interaction.followup.send.assert_awaited_once()
        assert "Overview" in interaction.followup.send.await_args.kwargs["embed"].title
