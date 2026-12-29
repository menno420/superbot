"""AI replies per place: the panel says what the live resolver really decides.

The policy rows live in memory here, but the resolver, the save path and the
panel are the real ones, so "what it says" and "what the bot does" are compared.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import ai_natural_language_policy as nlp
from services import ai_policy_mutation
from utils.db import ai as ai_db
from views.ai.policy.where import AIReplies, LimitsModal, PlaceSelectView
from views.scope_panel import ScopeError, open_scope

CATEGORY, CHANNEL, OTHER = 50, 10, 11


class _Rows:
    """The policy tables, per server."""

    def __init__(self) -> None:
        self.channel: dict = {}
        self.category: dict = {}
        self.policy = {
            "enabled": True,
            "natural_language_enabled": True,
            "minimum_level_default": 2,
            "cooldown_seconds": 30,
        }

    async def bundle(self, guild_id):
        def of(rows):
            return {k[1]: v for k, v in rows.items() if k[0] == guild_id}

        return {
            "policy": self.policy,
            "category": of(self.category),
            "channel": of(self.channel),
            "role": {},
        }


@pytest.fixture
def rows(monkeypatch):
    store = _Rows()

    def upsert(table, key):
        async def _write(guild_id, place_id, *, updated_by, unchanged_fields, **row):
            assert unchanged_fields == {"instruction_profile_id"}
            row.pop("instruction_profile_id")
            table[(guild_id, place_id)] = {key: place_id, **row}

        return _write

    def one(table):
        return AsyncMock(side_effect=lambda g, p: table.get((g, p)))

    monkeypatch.setattr(nlp, "_load_bundle", store.bundle)
    monkeypatch.setattr(
        ai_db, "upsert_channel_policy", upsert(store.channel, "channel_id")
    )
    monkeypatch.setattr(
        ai_db, "upsert_category_policy", upsert(store.category, "category_id")
    )
    monkeypatch.setattr(ai_db, "get_channel_policy", one(store.channel))
    monkeypatch.setattr(ai_db, "get_category_policy", one(store.category))
    monkeypatch.setattr(
        ai_db,
        "list_channel_policies",
        AsyncMock(
            side_effect=lambda g: [v for k, v in store.channel.items() if k[0] == g]
        ),
    )
    monkeypatch.setattr(ai_db, "bump_generation", AsyncMock(return_value=1))
    monkeypatch.setattr(ai_policy_mutation, "_emit", AsyncMock(return_value=True))
    return store


def _guild(guild_id: int = 1, *, category_id: int | None = CATEGORY):
    channel = SimpleNamespace(
        id=CHANNEL,
        name="general",
        type=discord.ChannelType.text,
        category_id=category_id,
    )
    other = SimpleNamespace(
        id=OTHER, name="art", type=discord.ChannelType.text, category_id=category_id
    )
    category = SimpleNamespace(
        id=CATEGORY,
        name="Chat",
        type=discord.ChannelType.category,
        channels=[channel, other],
    )
    places = {CHANNEL: channel, OTHER: other, CATEGORY: category}
    return SimpleNamespace(id=guild_id, get_channel=places.get, places=places)


def _press(guild, *, admin: bool = True) -> MagicMock:
    i = MagicMock(spec=discord.Interaction)
    i.guild, i.guild_id = guild, guild.id
    i.user = SimpleNamespace(
        id=5, guild_permissions=discord.Permissions(administrator=admin)
    )
    state = {"done": False}
    i.response = MagicMock()
    i.response.is_done = MagicMock(side_effect=lambda: state["done"])
    for name in ("defer", "send_message", "send_modal", "edit_message"):
        setattr(
            i.response,
            name,
            AsyncMock(side_effect=lambda *_a, **_k: state.update(done=True)),
        )
    i.followup = MagicMock(send=AsyncMock(), edit_message=AsyncMock())
    i.message = MagicMock()
    return i


async def _live(guild, channel_id=CHANNEL, *, mention: bool):
    """What a message in that channel gets, as the bot asks it."""
    return await nlp.resolve(
        nlp.MessageContext(
            guild_id=guild.id,
            channel_id=channel_id,
            category_id=guild.places[channel_id].category_id,
            user_id=9,
            user_level=50,
            user_role_ids=(),
            is_mention=mention,
            is_fresh_user=False,
        )
    )


async def _open(guild, place=CHANNEL):
    return await open_scope(_press(guild), AIReplies(guild.places[place]))


async def _pick(panel, guild, value, **who):
    i = _press(guild, **who)
    select = next(c for c in panel.children if isinstance(c, discord.ui.Select))
    select._values = [value]
    await select.callback(i)
    return i


def _click(panel, label):
    return next(c for c in panel.children if getattr(c, "label", "") == label)


@pytest.mark.asyncio
async def test_a_channel_follows_until_it_has_its_own_choice(rows):
    guild = _guild()
    embed, panel = await _open(guild)
    assert "Answers without being mentioned" in embed.description
    assert "Decided by the server" in embed.description
    assert _click(panel, "Follow replies and limits above").disabled

    await _pick(panel, guild, "disabled")
    assert panel.state.value == "Stays quiet"
    assert panel.state.decided_by == "this channel"
    assert panel.state.without == "Answers without being mentioned"
    assert not (await _live(guild, mention=True)).allowed
    assert (await _live(guild, OTHER, mention=True)).allowed  # only here


@pytest.mark.asyncio
async def test_removing_the_exception_does_what_the_preview_said(rows):
    guild = _guild()
    rows.category[(1, CATEGORY)] = {"mode": "mention_only"}
    _, panel = await _open(guild)
    await _pick(panel, guild, "always_reply")
    promised = panel.state.without
    await _click(panel, "Follow replies and limits above").callback(_press(guild))
    assert panel.state.value == promised == "Answers only when mentioned"
    assert panel.state.decided_by == "its category"
    assert not (await _live(guild, mention=False)).allowed
    assert (await _live(guild, mention=True)).allowed


@pytest.mark.asyncio
async def test_a_category_reaches_its_channels_except_those_with_a_choice(rows):
    guild = _guild()
    rows.channel[(1, OTHER)] = {"channel_id": OTHER, "mode": "always_reply"}
    embed, panel = await _open(guild, CATEGORY)
    assert "1 of its 2 channels" in embed.description
    await _pick(panel, guild, "disabled")
    assert not (await _live(guild, mention=True)).allowed
    assert (await _live(guild, OTHER, mention=False)).allowed


@pytest.mark.asyncio
async def test_a_channel_moved_out_of_the_category_is_read_where_it_is_now(rows):
    rows.category[(1, CATEGORY)] = {"mode": "disabled"}
    guild = _guild()
    _, panel = await _open(guild)
    assert panel.state.value == "Stays quiet"
    guild.places[CHANNEL].category_id = None
    embed, _ = await _open(guild)
    assert "Answers without being mentioned" in embed.description


@pytest.mark.asyncio
async def test_two_servers_do_not_touch_each_other(rows):
    here, there = _guild(1), _guild(2)
    _, panel = await _open(here)
    await _pick(panel, here, "disabled")
    assert (await _live(there, mention=True)).allowed


@pytest.mark.asyncio
async def test_undo_restores_the_whole_exception(rows):
    guild = _guild()
    before = {"mode": "mention_only", "min_level": 7, "cooldown_seconds": 90}
    rows.channel[(1, CHANNEL)] = {"channel_id": CHANNEL, **before}
    _, panel = await _open(guild)
    await _click(panel, "Follow replies and limits above").callback(_press(guild))
    assert panel.state.own is None
    await _click(panel, "Undo").callback(_press(guild))
    assert panel.state.own == before


@pytest.mark.asyncio
async def test_someone_elses_change_is_not_overwritten(rows):
    guild = _guild()
    _, mine = await _open(guild)
    _, theirs = await _open(guild)
    await _pick(theirs, guild, "mention_only")
    i = await _pick(mine, guild, "disabled")
    assert rows.channel[(1, CHANNEL)]["mode"] == "mention_only"
    shown = i.followup.edit_message.await_args.kwargs["embed"].description
    assert "nothing was saved" in shown
    assert "Answers only when mentioned" in shown


@pytest.mark.asyncio
async def test_an_open_panel_stops_working_when_admin_is_taken_away(rows):
    guild = _guild()
    _, panel = await _open(guild)
    i = await _pick(panel, guild, "disabled", admin=False)
    assert rows.channel == {}
    assert "admins" in i.followup.send.await_args.kwargs["content"]


@pytest.mark.asyncio
async def test_a_deleted_channel_is_said_not_saved(rows):
    guild = _guild()
    _, panel = await _open(guild)
    guild.places.pop(CHANNEL)
    guild.get_channel = guild.places.get
    i = await _pick(panel, guild, "disabled")
    assert rows.channel == {}
    assert "can't find" in i.followup.send.await_args.kwargs["content"]


@pytest.mark.asyncio
async def test_why_lists_every_level(rows):
    guild = _guild()
    rows.category[(1, CATEGORY)] = {"mode": "disabled"}
    _, panel = await _open(guild)
    i = _press(guild)
    await _click(panel, "Why?").callback(i)
    text = i.followup.send.await_args.kwargs["embed"].description
    assert "The server: **Answers without being mentioned**" in text
    assert "Its category: **Stays quiet**" in text
    assert "This channel: nothing set" in text


@pytest.mark.asyncio
async def test_ai_off_for_the_server_is_said_plainly(rows):
    rows.policy["enabled"] = False
    embed, _ = await _open(_guild())
    assert "AI is off for the whole server" in embed.description


@pytest.mark.asyncio
async def test_level_and_waiting_time(rows):
    guild = _guild()
    _, panel = await _open(guild)
    modal = LimitsModal(panel)
    modal.min_level._value, modal.cooldown._value = "5", ""
    await modal.on_submit(_press(guild))
    assert (await _live(guild, mention=True)).effective_min_level == 5
    assert panel.state.value == "Answers without being mentioned"  # still follows

    assert LimitsModal(panel).min_level.default == "5"
    bad = LimitsModal(panel)
    bad.min_level._value, bad.cooldown._value = "-1", ""
    i = _press(guild)
    await bad.on_submit(i)
    i.response.send_message.assert_awaited_once()
    assert rows.channel[(1, CHANNEL)]["min_level"] == 5

    empty = LimitsModal(panel)
    empty.min_level._value = empty.cooldown._value = ""
    await empty.on_submit(_press(guild))
    assert panel.state.own is None


@pytest.mark.asyncio
async def test_no_raw_setting_words_reach_the_screen(rows):
    guild = _guild()
    rows.category[(1, CATEGORY)] = {"mode": "mention_only"}
    for place in (CHANNEL, CATEGORY):
        embed, panel = await _open(guild, place)
        shown = f"{embed.title} {embed.description} {embed.footer.text}" + " ".join(
            getattr(c, "label", "") or "" for c in panel.children
        )
        for raw in ("always_reply", "mention_only", "inherit", "min_level", "`"):
            assert raw not in shown


@pytest.mark.asyncio
async def test_the_picker_offers_one_kind_and_only_to_admins():
    for kind in (discord.ChannelType.text, discord.ChannelType.category):
        view = PlaceSelectView(kind)
        assert view.children[0].channel_types == [kind]
        i = _press(_guild(), admin=False)
        assert await view.interaction_check(i) is False
        i.response.send_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_opening_needs_admin(rows):
    guild = _guild()
    with pytest.raises(ScopeError):
        await open_scope(_press(guild, admin=False), AIReplies(guild.places[CHANNEL]))


async def test_wait_source_independent_of_reply_mode(rows):
    guild = _guild()
    rows.category[(1, CATEGORY)] = {"mode":"inherit","cooldown_seconds":0}
    rows.channel[(1, CHANNEL)] = {"mode":"mention_only"}
    embed, panel = await _open(guild)
    assert "Wait set by its category" in embed.description
    assert "0 seconds" in embed.description
    assert panel.state.decided_by == "this channel"
