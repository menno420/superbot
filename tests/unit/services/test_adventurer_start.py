"""The start for new members, on discord.py's own guild, channels and roles.

Only Discord's answers are made up: ``server.raw`` holds the channels as Discord
sends them, and a permission change writes there. So "can this member see it" is
discord.py's answer, not a copy of ours.
"""

from __future__ import annotations

import copy
import random
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from discord.utils import SnowflakeList

from services import adventurer_start as service
from services import adventurer_start_plan as planning
from services import character_service

GUILD, OWNER, BOT = 100, 1, 2
VIEW = discord.Permissions(view_channel=True).value
HISTORY = discord.Permissions(read_message_history=True).value
SEND = discord.Permissions(send_messages=True).value
BASE = VIEW | HISTORY | SEND
BOT_RIGHTS = BASE | discord.Permissions(manage_roles=True, embed_links=True).value
BOT_ROLE, ADVENTURER, MEMBER_ROLE, STAFF = 201, 202, 203, 204
RULES, START, TAVERN, MINE, ARENA, SECRET, GAMES = 301, 302, 303, 304, 305, 306, 390
ANN, BEN, MOD, ROBOT = 11, 12, 13, 14


def _role(rid, name, position, rights=0, **extra):
    return {
        "id": rid, "name": name, "position": position, "permissions": str(rights),
        "color": 0, "colors": {"primary_color": 0, "secondary_color": None, "tertiary_color": None},
        "hoist": False, "managed": False, "mentionable": False, "flags": 0, **extra,
    }  # fmt: skip


def _ow(target, allow=0, deny=0, kind=0):
    return {"id": target, "type": kind, "allow": str(allow), "deny": str(deny)}


class Server:
    """A Discord server whose channels live in ``raw``."""

    def __init__(self):
        self.raw = {}
        for cid, name, parent, overwrites in (
            (GAMES, "Games", None, []),
            (RULES, "rules", None, [_ow(GUILD, 0, SEND)]),
            (START, "start-here", None, []),
            (TAVERN, "tavern", None, []),
            (MINE, "mine", GAMES, []),
            (ARENA, "arena", GAMES, [_ow(GUILD, 0, SEND), _ow(MOD, SEND, 0, 1)]),
            (SECRET, "staff", None, [_ow(GUILD, 0, VIEW), _ow(STAFF, VIEW)]),
        ):
            self.raw[cid] = {
                "id": cid, "name": name, "type": 4 if cid == GAMES else 0,
                "position": cid, "parent_id": parent, "permission_overwrites": overwrites,
                "guild_id": GUILD, "nsfw": False,
            }  # fmt: skip
        self.refuse = set()
        self.writes = []
        http = SimpleNamespace(
            get_all_guild_channels=AsyncMock(
                side_effect=lambda _: copy.deepcopy(list(self.raw.values()))
            ),
            edit_channel_permissions=self._edit,
            delete_channel_permissions=self._delete,
            get_member=self._get_member,
            add_role=self._add_role,
        )
        state = MagicMock(http=http, self_id=BOT, shard_count=None)
        state.user = SimpleNamespace(id=BOT)
        state.member_cache_flags = discord.MemberCacheFlags.all()
        self.state = state
        self.guild = discord.Guild(
            data={
                "id": GUILD, "name": "Test", "owner_id": OWNER, "member_count": 6,
                "roles": [
                    _role(GUILD, "@everyone", 0, BASE),
                    _role(BOT_ROLE, "SuperBot", 9, BOT_RIGHTS, managed=True),
                    _role(ADVENTURER, "Adventurer", 1),
                    _role(MEMBER_ROLE, "Member", 2),
                    _role(STAFF, "Staff", 3),
                ],
                "channels": copy.deepcopy(list(self.raw.values())),
            },
            state=state,
        )  # fmt: skip
        self.join(OWNER)
        self.join(BOT, BOT_ROLE, bot=True)
        self.join(ANN)
        self.join(BEN)
        self.join(MOD, STAFF)
        self.join(ROBOT, bot=True)

    def join(self, uid, *roles, bot=False):
        user = {"id": uid, "username": f"u{uid}", "discriminator": "0", "avatar": None, "bot": bot}
        self.state.store_user = lambda data, **_: discord.User(state=self.state, data=data)
        member = discord.Member(
            data={
                "user": user, "roles": [str(r) for r in roles], "flags": 0,
                "joined_at": "2026-12-01T00:00:00+00:00",
            },
            guild=self.guild,
            state=self.state,
        )  # fmt: skip
        self.guild._add_member(member)
        return member

    def _overwrites(self, channel_id):
        if channel_id in self.refuse:
            response = SimpleNamespace(status=403, reason="Forbidden")
            raise discord.Forbidden(response, "Missing Access")
        return self.raw[channel_id]["permission_overwrites"]

    async def _edit(self, channel_id, target, allow, deny, kind, **_):
        rows = self._overwrites(channel_id)
        rows[:] = [r for r in rows if r["id"] != target] + [
            {"id": target, "type": kind, "allow": allow, "deny": deny}
        ]
        self.writes.append((channel_id, target))

    async def _delete(self, channel_id, target, **_):
        rows = self._overwrites(channel_id)
        rows[:] = [r for r in rows if r["id"] != target]
        self.writes.append((channel_id, target))

    async def _get_member(self, guild_id, user_id):
        """Return a fresh Discord payload. Never hand fetch_member the cache object."""
        assert guild_id == GUILD
        current = self.guild.get_member(user_id)
        if current is None:
            response = SimpleNamespace(status=404, reason="Not Found")
            raise discord.NotFound(response, "Unknown Member")
        return {
            "user": {
                "id": current.id,
                "username": current.name,
                "discriminator": "0",
                "avatar": None,
                "bot": current.bot,
            },
            "roles": [str(rid) for rid in current._roles],
            "flags": 0,
            "joined_at": current.joined_at.isoformat(),
        }

    async def _add_role(self, _guild, user_id, role_id, **_):
        self.guild.get_member(user_id)._roles.add(role_id)

    def rights(self, channel_id):
        """The channel's permissions, in any order."""
        return sorted(
            (int(r["id"]), int(r["allow"]), int(r["deny"]))
            for r in self.raw[channel_id]["permission_overwrites"]
        )

    async def seen_by(self, uid):
        member = self.guild.get_member(uid)
        return {
            c.id
            for c in await self.guild.fetch_channels()
            if c.id != GAMES and c.permissions_for(member).view_channel
        }


class Store:
    """``utils.db.adventurer_start`` in memory."""

    def __init__(self):
        self.row = None
        self.channels = {}
        self.adventurers = set()

    async def get(self, _):
        return dict(self.row) if self.row else None

    async def save_choice(self, guild_id, name, value):
        self.row = self.row or vars(planning.Start(guild_id)).copy()
        self.row[name] = value

    async def set_on(self, _, is_on, message):
        channel, message_id = message or (None, None)
        self.row.update(is_on=is_on, message_channel_id=channel, message_id=message_id)

    async def saved_channels(self, _):
        return copy.deepcopy(list(self.channels.values()))

    async def save_channel(self, _, cid, overwrites, written):
        old = self.channels.get(cid)
        self.channels[cid] = {
            "channel_id": cid,
            "overwrites": old["overwrites"] if old else overwrites,
            "written": {**(old["written"] if old else {}), **written},
            "done": False,
        }

    async def set_done(self, _, cid, done):
        self.channels[cid]["done"] = done

    async def forget_channel(self, _, cid):
        self.channels.pop(cid, None)

    async def add_adventurer(self, _, uid):
        new = uid not in self.adventurers
        self.adventurers.add(uid)
        return new

    async def is_adventurer(self, _, uid):
        return uid in self.adventurers


@pytest.fixture
def server():
    return Server()


@pytest.fixture
def store(monkeypatch):
    made = Store()
    for name in dir(made):
        if not name.startswith("_") and name not in ("row", "channels", "adventurers"):
            monkeypatch.setattr(service.db, name, getattr(made, name))
    return made


@pytest.fixture
def welcome(monkeypatch):
    """The welcome settings of the server; nothing set at first."""
    from services import welcome_config

    policy = {"it": welcome_config.WelcomePolicy()}
    monkeypatch.setattr(
        welcome_config, "load_policy", AsyncMock(side_effect=lambda _: policy["it"])
    )
    return lambda **what: policy.update(it=welcome_config.WelcomePolicy(**what))


@pytest.fixture(autouse=True)
def around(monkeypatch, store, welcome):
    monkeypatch.setattr("utils.db.role_grants.remove", AsyncMock())
    monkeypatch.setattr("utils.db.role_grants.timed_roles", AsyncMock(return_value=frozenset()))
    monkeypatch.setattr(service, "emit_audit_action", AsyncMock())
    monkeypatch.setattr(service.role_automation, "emit_audit_action", AsyncMock())
    monkeypatch.setattr(
        service.role_automation, "stored_threshold", AsyncMock(return_value={})
    )
    monkeypatch.setattr(service, "_old_message", AsyncMock(return_value=None))


@pytest.fixture
def character(monkeypatch):
    has = {"key": "wanderer", "changes": 0}

    async def sheet(*_):
        return SimpleNamespace(character=character_service.CHARACTERS[has["key"]])

    async def choose(_guild, _user, key, *, seen):
        assert seen == has["changes"]
        has.update(key=key, changes=has["changes"] + 1)
        return character_service.Choice(True, "Done.")

    monkeypatch.setattr(service.character_service, "sheet", sheet)
    monkeypatch.setattr(service.character_service, "choose", choose)
    return has


async def _choose(**choices):
    given = {
        "start_channel_id": START, "role_id": ADVENTURER,
        "visible_ids": [RULES, TAVERN], "open_ids": [GAMES], **choices,
    }  # fmt: skip
    for name, value in given.items():
        await service.db.save_choice(GUILD, name, value)


async def _post(channel):
    return SimpleNamespace(channel=channel, id=900, jump_url="link", delete=AsyncMock())


async def _apply(server, *, give_role=True, found=None):
    actor = server.guild.get_member(OWNER)
    found = found or await service.preview(server.guild, actor)
    return await service.apply(
        server.guild, actor, found, give_role=give_role, post=_post
    )


async def _undo(server):
    return await service.undo(
        server.guild,
        server.guild.get_member(OWNER),
        await service.preview_undo(server.guild),
    )


# ---------------------------------------------------------------- the calculation


async def test_who_sees_a_channel_is_what_discord_says(server):
    dice = random.Random(3)
    guild = server.guild
    roles = [r.id for r in guild.roles]
    people = [ANN, MOD, BOT]
    for _ in range(300):
        guild.default_role._permissions = dice.choice([0, VIEW])
        for member in map(guild.get_member, people):
            member._roles = SnowflakeList(
                sorted(r for r in roles[1:] if dice.random() < 0.5)
            )
        server.raw[MINE]["permission_overwrites"] = [
            _ow(t, *dice.choice([(VIEW, 0), (0, VIEW), (0, 0)]), int(t in people))
            for t in roles + people
            if dice.random() < 0.5
        ]
        channel = next(c for c in await guild.fetch_channels() if c.id == MINE)
        for member in map(guild.get_member, people):
            ours = planning.sees(planning.views_of(channel), member.roles, member.id, GUILD)
            assert ours is channel.permissions_for(member).view_channel


async def test_the_preview_names_everything_and_changes_nothing(server):
    await _choose()
    before = copy.deepcopy(server.raw)
    found = await service.preview(server.guild, server.guild.get_member(OWNER))
    assert not found.problems
    assert {c.channel_id for c in found.changes} == {MINE, ARENA}
    # The bot would lock itself out, so it comes first; @everyone is last.
    assert found.changes[0].views == ((BOT, True), (ADVENTURER, True), (GUILD, False))
    assert found.losing == {ANN, BEN, MOD, ROBOT} and found.losing_bots == 1
    assert set(found.newcomer_sees) == {RULES, START, TAVERN}
    assert server.raw == before and not server.writes


# ---------------------------------------------------------------- on and off again


async def test_everybody_keeps_what_they_saw_and_undo_is_exact(server, store):
    await _choose()
    before = {cid: server.rights(cid) for cid in server.raw}
    saw = {uid: await server.seen_by(uid) for uid in (ANN, BEN, MOD, ROBOT, BOT)}

    assert (await _apply(server)).ok
    assert {u: await server.seen_by(u) for u in saw} == saw
    new = server.join(50)
    assert await server.seen_by(50) == {RULES, START, TAVERN}
    new._roles.add(ADVENTURER)
    assert await server.seen_by(50) == {RULES, START, TAVERN, MINE, ARENA}
    assert store.row["is_on"] and store.row["message_id"] == 900

    assert (await _undo(server)).ok
    assert {cid: server.rights(cid) for cid in server.raw} == before
    assert not store.row["is_on"] and not store.channels


async def test_nobody_is_shut_out_in_between(server, monkeypatch):
    """After every single write, members still see all they saw."""
    await _choose()
    saw = {uid: await server.seen_by(uid) for uid in (ANN, MOD, BOT)}
    real_edit, real_delete = server._edit, server._delete

    def checked(real):
        async def write(*args, **kwargs):
            await real(*args, **kwargs)
            for uid, channels in saw.items():
                assert await server.seen_by(uid) >= channels

        return write

    server.state.http.edit_channel_permissions = checked(real_edit)
    server.state.http.delete_channel_permissions = checked(real_delete)
    assert (await _apply(server)).ok
    assert (await _undo(server)).ok


async def test_without_the_role_they_lose_it_and_the_preview_said_so(server):
    await _choose()
    assert (await _apply(server, give_role=False)).ok
    assert await server.seen_by(ANN) == {RULES, START, TAVERN}


async def test_no_channel_changes_when_somebody_can_not_get_the_role(server):
    await _choose()
    response = SimpleNamespace(status=403, reason="Forbidden")
    server.state.http.add_role = AsyncMock(
        side_effect=discord.Forbidden(response, "Missing")
    )
    result = await _apply(server)
    assert not result.ok and "No channel was changed" in result.message
    assert not server.writes


async def test_an_old_preview_does_nothing(server):
    await _choose()
    found = await service.preview(server.guild, server.guild.get_member(OWNER))
    await server._edit(MINE, GUILD, "0", str(VIEW), 0)
    server.writes.clear()
    result = await _apply(server, found=found)
    assert result.again and not server.writes


async def test_confirming_twice_changes_nothing_more(server, store):
    await _choose()
    assert (await _apply(server)).ok
    kept, server.writes = copy.deepcopy(store.channels), []
    assert (await _apply(server)).ok
    assert not server.writes and store.channels == kept


async def test_a_refused_channel_is_named_and_can_be_done_later(server, store):
    await _choose()
    before = server.rights(ARENA)
    server.refuse.add(ARENA)
    result = await _apply(server)
    assert not result.ok and f"<#{ARENA}>" in result.message
    assert not store.channels[ARENA]["done"] and store.channels[MINE]["done"]
    server.refuse.clear()
    assert (await _apply(server)).ok and store.channels[ARENA]["done"]
    assert (await _undo(server)).ok
    assert server.rights(ARENA) == before


async def test_a_refused_undo_keeps_the_copy_and_stays_on(server, store):
    await _choose()
    before = server.rights(ARENA)
    await _apply(server)
    server.refuse.add(ARENA)
    assert not (await _undo(server)).ok
    assert store.row["is_on"] and set(store.channels) == {ARENA}
    server.refuse.clear()
    assert (await _undo(server)).ok and server.rights(ARENA) == before


async def test_undo_leaves_what_staff_changed_since(server):
    await _choose()
    await _apply(server)
    # Another permission on @everyone: kept. Seeing taken from adventurers: hands off.
    await server._edit(MINE, GUILD, "0", str(VIEW | SEND), 0)
    await server._delete(ARENA, ADVENTURER)
    found = await service.preview_undo(server.guild)
    assert found.by_hand == (ARENA,)
    assert (await _undo(server)).ok
    assert server.rights(MINE) == [(GUILD, 0, SEND)]
    assert (GUILD, 0, SEND | VIEW) in server.rights(ARENA), "still closed"


async def test_a_channel_off_the_list_goes_back(server, store):
    await _choose()
    before = server.rights(MINE)
    await _apply(server)
    await _choose(open_ids=[ARENA])
    found = await service.preview(server.guild, server.guild.get_member(OWNER))
    assert [(c.channel_id, c.restores) for c in found.changes] == [(MINE, True)]
    assert (await _apply(server)).ok
    assert server.rights(MINE) == before and set(store.channels) == {ARENA}


async def test_undo_after_the_role_and_a_channel_are_gone(server, store):
    await _choose()
    before = server.rights(ARENA)
    await _apply(server)
    del server.guild._roles[ADVENTURER]
    await server._delete(ARENA, ADVENTURER)
    del server.raw[MINE]
    assert (await _undo(server)).ok
    assert server.rights(ARENA) == before and not store.channels


async def test_the_role_can_not_change_while_it_is_used(server):
    await _choose()
    await _apply(server)
    assert "Undo it first" in await service.choose_role(GUILD, STAFF)
    await _undo(server)
    assert await service.choose_role(GUILD, STAFF) is None


async def test_everything_else_leaves_private_channels_private(server, store):
    await _choose(open_ids=[])
    assert await service.choose_everything_else(server.guild) == 2
    assert set(store.row["open_ids"]) == {MINE, ARENA}
    await _apply(server)  # closed now, and still on the list the next time
    await service.choose_everything_else(server.guild)
    assert set(store.row["open_ids"]) == {MINE, ARENA}


# ---------------------------------------------------------------- what is wrong


async def _problems(server, **choices):
    await _choose(**choices)
    found = await service.preview(server.guild, server.guild.get_member(OWNER))
    return " ".join(found.problems)


async def test_what_is_wrong_is_said_beforehand(server, welcome, monkeypatch):
    guild = server.guild
    assert "Choose the role" in await _problems(server, role_id=None)
    assert "no longer exists" in await _problems(server, role_id=999)
    assert "Choose the channel" in await _problems(server, start_channel_id=None)
    assert "no longer exists" in await _problems(server, start_channel_id=999)
    assert "can't see" in await _problems(server, start_channel_id=SECRET)
    assert "managed" in await _problems(server, role_id=BOT_ROLE)
    guild.get_role(ADVENTURER).position = 20
    assert "above it" in await _problems(server)
    guild.get_role(ADVENTURER).position = 1
    guild.get_role(ADVENTURER)._permissions = discord.Permissions(ban_members=True).value
    assert "staff rights (ban members)" in await _problems(server)
    guild.get_role(ADVENTURER)._permissions = 0
    welcome(entry_role_id=ADVENTURER)
    assert "Use two roles" in await _problems(server)
    welcome()
    service.role_automation.stored_threshold.return_value = {"days_required": 7}
    assert "time or level" in await _problems(server)
    service.role_automation.stored_threshold.return_value = {}
    guild.get_role(BOT_ROLE)._permissions = BASE
    said = await _problems(server)
    assert "Manage Roles" in said and f"<#{MINE}>" in said and "Embed Links" in said
    assert not (await _apply(server)).ok and not server.writes


async def test_what_is_probably_not_meant_is_a_note(server, welcome):
    welcome(entry_role_id=MEMBER_ROLE, channel_id=ARENA)
    await server._edit(MINE, MEMBER_ROLE, str(VIEW), "0", 0)
    await _choose(visible_ids=[SECRET], open_ids=[MINE, ARENA])
    found = await service.preview(server.guild)
    notes = " ".join(found.notes)
    assert "entry role" in notes and "welcome messages are posted" in notes
    assert f"Newcomers can't see <#{SECRET}>" in notes
    await _choose(visible_ids=[], open_ids=[SECRET])
    assert "is private now" in " ".join((await service.preview(server.guild)).notes)


# ---------------------------------------------------------------- the newcomer


async def test_choosing_opens_the_server_once_and_again(server, store, character):
    new = server.join(50)
    assert not (await service.begin(new, "mage", seen=0)).ok, "off by default"
    await _choose()
    await _apply(server)
    assert await service.welcome_back(new) is None

    chosen = await service.begin(new, "mage", seen=0)
    assert chosen.ok and f"<#{MINE}>" in chosen.message
    assert await server.seen_by(50) == {RULES, START, TAVERN, MINE, ARENA}
    assert "already" in await service.welcome_back(new)
    assert character["changes"] == 1 and store.adventurers == {50}


async def test_staying_who_you_are_counts_and_is_free(server, store, character):
    await _choose()
    await _apply(server)
    new = server.join(50)
    assert (await service.begin(new, "wanderer", seen=0)).ok
    assert character["changes"] == 0 and store.adventurers == {50}
    assert new.get_role(ADVENTURER)


async def test_who_comes_back_gets_the_role_and_a_new_one_does_not(
    server, store, character
):
    await _choose()
    await _apply(server)
    await service.begin(server.join(50), "mage", seen=0)
    again = server.join(50)  # left and came back: a member without roles
    assert not again.get_role(ADVENTURER)
    await service.handle_member_join(again)
    assert again.get_role(ADVENTURER)
    other = server.join(51)
    await service.handle_member_join(other)
    assert not other.get_role(ADVENTURER)

    await _undo(server)
    late = server.join(50)
    await service.handle_member_join(late)
    assert not late.get_role(ADVENTURER), "the start is off"


async def test_a_role_that_can_not_be_given_keeps_the_choice(server, store, character):
    await _choose()
    await _apply(server)
    new = server.join(50)
    server.guild.get_role(ADVENTURER).position = 20
    chosen = await service.begin(new, "mage", seen=0)
    assert chosen.ok and "Tell the staff" in chosen.message
    server.guild.get_role(ADVENTURER).position = 1
    assert "Open to you now" in await service.welcome_back(new)
    assert character["changes"] == 1


async def test_a_fault_on_joining_stays_inside(server, monkeypatch):
    monkeypatch.setattr(service.db, "get", AsyncMock(side_effect=RuntimeError))
    await service.handle_member_join(server.join(50))
