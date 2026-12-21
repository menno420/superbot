"""``#proof`` gets back exactly the permissions it had before a prize session.

ChatGPT's third live test (2026-12-21, P1): after a giveaway winner's timed
access expired, a proof channel that had been synced to its category came back
unsynced, with an extra SuperBot overwrite. Lock and unlock both replaced the
overwrites wholesale and nothing remembered the originals.

These tests run the cog against real ``discord.py`` guild / channel objects and
a stand-in for Discord's HTTP API that stores what it is sent, so "restored"
means the stored overwrites are the same ones as before.
"""

from __future__ import annotations

import asyncio
import copy
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import discord
import pytest
import pytest_asyncio

from cogs.proof_channel_cog import ProofChannelCog
from services import proof_session
from utils.db import proof_channel_locks

# ruff: noqa: S101

GUILD = 9_215_000_000_000_000_042
CATEGORY, PROOF, OTHER = 600, 555, 556
STAFF, BOT, WINNER, SECOND = 70, 80, 5, 6
VIEW = discord.Permissions(view_channel=True).value
SEND = discord.Permissions(send_messages=True).value

ROLE_TYPE, MEMBER_TYPE = 0, 1


def _ow(target_id: int, kind: int, allow: int = 0, deny: int = 0) -> dict:
    return {"id": str(target_id), "type": kind, "allow": str(allow), "deny": str(deny)}


# A staff-only category: @everyone can't see it, the staff role can.
STAFF_ONLY = [
    _ow(GUILD, ROLE_TYPE, deny=VIEW),
    _ow(STAFF, ROLE_TYPE, allow=VIEW | SEND),
]


class _FakeDiscord:
    """Enough of Discord to store permission edits and serve them back."""

    def __init__(self, proof_overwrites: list[dict], *, parent: int | None = CATEGORY) -> None:
        self.channels = {
            CATEGORY: self._channel(CATEGORY, 4, copy.deepcopy(STAFF_ONLY), None),
            PROOF: self._channel(PROOF, 0, copy.deepcopy(proof_overwrites), parent),
            OTHER: self._channel(OTHER, 0, copy.deepcopy(STAFF_ONLY), CATEGORY),
        }
        self.edits: list[int] = []
        self.fail_edit: Exception | None = None
        self.left: set[int] = set()  # members Discord says are not in the server
        state = MagicMock()
        state.http.get_member = self._get_member
        state.http.edit_channel = self._edit
        state.http.get_channel = self._get
        state.member_cache_flags = discord.MemberCacheFlags.all()
        state.self_id = BOT
        state.user = SimpleNamespace(id=BOT)
        self.guild = discord.Guild(
            data={
                "id": str(GUILD),
                "name": "Test",
                "roles": [
                    {"id": str(GUILD), "name": "@everyone", "permissions": str(VIEW | SEND),
                     "position": 0, "colors": {"primary_color": 0}, "color": 0,
                     "hoist": False, "managed": False, "mentionable": False, "flags": 0},
                    {"id": str(STAFF), "name": "Staff", "permissions": "0",
                     "position": 1, "colors": {"primary_color": 0}, "color": 0,
                     "hoist": False, "managed": False, "mentionable": False, "flags": 0},
                ],
            },  # type: ignore[arg-type]
            state=state,
        )
        for uid in (BOT, WINNER, SECOND):
            self._add_member(uid, state)
        for data in self.channels.values():
            self._cache(data, state)
        self._state = state

    @staticmethod
    def _channel(cid: int, kind: int, overwrites: list[dict], parent: int | None) -> dict:
        return {
            "id": str(cid), "type": kind, "name": f"c{cid}", "position": 0, "nsfw": False,
            "guild_id": str(GUILD), "parent_id": str(parent) if parent else None,
            "permission_overwrites": overwrites, "topic": None, "last_message_id": None,
        }

    def _add_member(self, uid: int, state) -> None:
        member = MagicMock(spec=discord.Member)
        member.id = uid
        member.display_name = f"m{uid}"
        member.mention = f"<@{uid}>"
        self.guild._members[uid] = member

    def _cache(self, data: dict, state) -> None:
        cls = discord.CategoryChannel if data["type"] == 4 else discord.TextChannel
        self.guild._channels[int(data["id"])] = cls(
            state=state, guild=self.guild, data=copy.deepcopy(data)
        )

    async def _edit(self, channel_id: int, *, reason=None, **options) -> dict:
        if self.fail_edit is not None:
            raise self.fail_edit
        self.edits.append(channel_id)
        data = self.channels[channel_id]
        if "permission_overwrites" in options:
            data["permission_overwrites"] = [
                {**o, "id": str(o["id"]), "allow": str(o["allow"]), "deny": str(o["deny"])}
                for o in options["permission_overwrites"]
            ]
        return copy.deepcopy(data)

    async def _get(self, channel_id: int) -> dict:
        return copy.deepcopy(self.channels[channel_id])

    async def _get_member(self, guild_id: int, member_id: int) -> dict:
        if member_id in self.left:
            raise _http_error(discord.NotFound, 404)
        return {
            "user": {"id": str(member_id), "username": "m", "discriminator": "0",
                     "avatar": None, "global_name": None},
            "roles": [], "joined_at": None, "deaf": False, "mute": False, "flags": 0,
        }

    def gateway_update(self) -> None:
        """Deliver CHANNEL_UPDATE: the cache catches up with the edits."""
        for data in self.channels.values():
            self._cache(data, self._state)

    def stored(self, channel_id: int = PROOF) -> set[tuple]:
        return {
            (o["id"], int(o["type"]), int(o["allow"]), int(o["deny"]))
            for o in self.channels[channel_id]["permission_overwrites"]
        }

    @property
    def proof(self) -> discord.TextChannel:
        return self.guild.get_channel(PROOF)  # type: ignore[return-value]

    def member(self, uid: int) -> discord.Member:
        return self.guild.get_member(uid)  # type: ignore[return-value]


class _FakeRows:
    """In-memory ``proof_channel_snapshots`` + ``proof_channel_locks``."""

    def __init__(self) -> None:
        self.snapshots: dict[tuple[int, int], dict] = {}
        self.locks: dict[tuple[int, int], dict] = {}

    async def insert_if_absent(self, *, guild_id, channel_id, **row) -> bool:
        if (guild_id, channel_id) in self.snapshots:
            return False
        self.snapshots[(guild_id, channel_id)] = row
        return True

    async def get(self, guild_id, channel_id):
        return self.snapshots.get((guild_id, channel_id))

    async def channel_ids_for_guild(self, guild_id):
        return [cid for gid, cid in self.snapshots if gid == guild_id]

    async def delete(self, guild_id, channel_id):
        self.snapshots.pop((guild_id, channel_id), None)

    async def delete_session(self, guild_id, channel_id):
        self.snapshots.pop((guild_id, channel_id), None)
        self.locks.pop((guild_id, channel_id), None)

    async def upsert_lock(self, *, guild_id, channel_id, winner_id, unlock_at):
        self.locks[(guild_id, channel_id)] = {
            "guild_id": guild_id, "channel_id": channel_id,
            "winner_id": winner_id, "unlock_at": unlock_at,
        }

    async def delete_lock(self, guild_id, channel_id):
        self.locks.pop((guild_id, channel_id), None)

    async def has_lock(self, guild_id, channel_id):
        return (guild_id, channel_id) in self.locks

    async def all_locks(self):
        return list(self.locks.values())


@pytest.fixture
def rows():
    fake = _FakeRows()
    snap = "utils.db.proof_channel_snapshots."
    lock = "utils.db.proof_channel_locks."
    with (
        patch(snap + "insert_if_absent", new=fake.insert_if_absent),
        patch(snap + "get", new=fake.get),
        patch(snap + "channel_ids_for_guild", new=fake.channel_ids_for_guild),
        patch(snap + "delete", new=fake.delete),
        patch(snap + "delete_session", new=fake.delete_session),
        patch(lock + "upsert_lock", new=fake.upsert_lock),
        patch(lock + "delete_lock", new=fake.delete_lock),
        patch(lock + "has_lock", new=fake.has_lock),
        patch(lock + "all_locks", new=fake.all_locks),
        patch("services.audit_events.emit_audit_action", new=AsyncMock()),
    ):
        yield fake


def _cog(world: _FakeDiscord) -> ProofChannelCog:
    cog = ProofChannelCog(MagicMock())
    cog.bot.get_guild = MagicMock(return_value=world.guild)
    cog.get_proof_channel = AsyncMock(  # type: ignore[method-assign]
        side_effect=lambda _guild: world.proof
    )
    return cog


# ---------------------------------------------------------------- the P1


@pytest.mark.asyncio
async def test_a_synced_channel_is_synced_again(rows):
    """The live-test case: synced before, so synced after — no extra overwrite."""
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    before = world.stored()
    assert world.proof.permissions_synced

    await cog._grant(world.proof, [world.member(WINNER)], actor_id=1)
    world.gateway_update()
    assert not world.proof.permissions_synced
    assert (str(WINNER), MEMBER_TYPE, VIEW | SEND, 0) in world.stored()

    assert await cog._unlock(world.proof, actor_id=1)
    world.gateway_update()
    assert world.stored() == before
    assert world.proof.permissions_synced
    assert rows.snapshots == {}


@pytest.mark.asyncio
async def test_staff_role_and_member_overwrites_come_back(rows):
    own = [*STAFF_ONLY, _ow(SECOND, MEMBER_TYPE, allow=VIEW, deny=SEND)]
    world = _FakeDiscord(own)
    cog = _cog(world)
    before = world.stored()
    assert not world.proof.permissions_synced

    await cog._grant(world.proof, [world.member(WINNER)], actor_id=1)
    world.gateway_update()
    await cog._unlock(world.proof, actor_id=1)
    assert world.stored() == before


@pytest.mark.asyncio
async def test_a_channel_with_no_overwrites_goes_back_to_none(rows):
    world = _FakeDiscord([], parent=None)
    cog = _cog(world)
    await cog._grant(world.proof, [world.member(WINNER)], actor_id=1)
    world.gateway_update()
    await cog._unlock(world.proof, actor_id=1)
    assert world.stored() == set()


@pytest.mark.asyncio
async def test_a_second_grant_keeps_the_first_saved_permissions(rows):
    """A reroll or a new +prize mid-session must not save the winner-only set."""
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    before = world.stored()
    await cog._grant(world.proof, [world.member(WINNER)], actor_id=1)
    world.gateway_update()
    await cog._grant(world.proof, [world.member(SECOND)], actor_id=1)
    world.gateway_update()
    assert not any(o[0] == str(WINNER) for o in world.stored())
    await cog._unlock(world.proof, actor_id=1)
    assert world.stored() == before


@pytest.mark.asyncio
async def test_a_grant_right_after_a_session_reads_discord_not_the_cache(rows):
    """No CHANNEL_UPDATE between the end and the next grant: the cache is stale."""
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    before = world.stored()
    await cog._grant(world.proof, [world.member(WINNER)], actor_id=1)
    world.gateway_update()
    await cog._unlock(world.proof, actor_id=1)
    # …cache still shows WINNER's session here.
    await cog._grant(world.proof, [world.member(SECOND)], actor_id=1)
    await cog._unlock(world.proof, actor_id=1)
    assert world.stored() == before


@pytest.mark.asyncio
async def test_concurrent_grants_and_ends_never_lose_the_original(rows):
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    before = world.stored()
    await asyncio.gather(
        cog._grant(world.proof, [world.member(WINNER)], actor_id=1),
        cog._unlock(world.proof, actor_id=1),
        cog._grant(world.proof, [world.member(SECOND)], actor_id=1),
    )
    await cog._unlock(world.proof, actor_id=1)
    assert world.stored() == before
    assert rows.snapshots == {}


# ---------------------------------------------------------------- expiry, restart


@pytest.mark.asyncio
async def test_timed_access_expiring_restores(rows):
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    before = world.stored()
    notify = MagicMock(send=AsyncMock())
    await cog._grant(world.proof, [world.member(WINNER)], actor_id=None, minutes=1, notify=notify)
    cog._timed_tasks[GUILD].cancel()
    world.gateway_update()
    await cog._schedule_unlock(world.proof, GUILD, 0, notify=notify)
    assert world.stored() == before
    assert rows.snapshots == {} and rows.locks == {}
    assert "normal permissions" in notify.send.await_args.args[0]


@pytest.mark.asyncio
async def test_a_failed_expiry_is_tried_again(rows):
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    before = world.stored()
    await cog._grant(world.proof, [world.member(WINNER)], actor_id=None, minutes=1)
    cog._timed_tasks[GUILD].cancel()
    world.gateway_update()
    world.fail_edit = _http_error(discord.DiscordServerError, 503)
    await cog._schedule_unlock(world.proof, GUILD, 0, retries=(0,))
    assert world.stored() != before
    world.fail_edit = None
    await cog._timed_tasks[GUILD]
    assert world.stored() == before
    assert rows.snapshots == {} and GUILD not in cog._timed_tasks


@pytest.mark.asyncio
async def test_expiry_gives_up_after_the_last_retry_and_keeps_the_rows(rows):
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    await cog._grant(world.proof, [world.member(WINNER)], actor_id=None, minutes=1)
    cog._timed_tasks[GUILD].cancel()
    world.gateway_update()
    world.fail_edit = _http_error(discord.Forbidden, 403)
    await cog._schedule_unlock(world.proof, GUILD, 0, retries=())
    assert GUILD not in cog._timed_tasks
    assert (GUILD, PROOF) in rows.snapshots and (GUILD, PROOF) in rows.locks


@pytest.mark.asyncio
async def test_a_session_that_ended_while_the_bot_was_down_restores_at_boot(rows):
    world = _FakeDiscord(STAFF_ONLY)
    before = world.stored()
    first = _cog(world)
    await first._grant(world.proof, [world.member(WINNER)], actor_id=1, minutes=5)
    first._timed_tasks[GUILD].cancel()
    world.gateway_update()
    rows.locks[(GUILD, PROOF)]["unlock_at"] = datetime.now(tz=timezone.utc) - timedelta(minutes=1)

    await _cog(world)._reconcile_locks()  # a new process: only the rows remain
    assert world.stored() == before
    assert rows.snapshots == {} and rows.locks == {}


@pytest.mark.asyncio
async def test_a_discord_outage_at_boot_keeps_the_session(rows):
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    await cog._grant(world.proof, [world.member(WINNER)], actor_id=1, minutes=5)
    cog._timed_tasks[GUILD].cancel()
    outage = SimpleNamespace(unavailable=True, get_channel=lambda _cid: None)
    cog.bot.get_guild = MagicMock(return_value=outage)
    await cog._reconcile_locks()
    assert (GUILD, PROOF) in rows.locks
    assert (GUILD, PROOF) in rows.snapshots


# ---------------------------------------------------------------- failures


@pytest.mark.asyncio
async def test_no_grant_when_the_permissions_cannot_be_saved(rows):
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    before = world.stored()
    with patch(
        "utils.db.proof_channel_snapshots.insert_if_absent",
        new=AsyncMock(side_effect=OSError("db down")),
    ):
        text = await cog._grant_or_explain(world.proof, world.member(WINNER), actor_id=1)
    assert text is not None and "changed nothing" in text
    assert world.stored() == before
    assert world.edits == []


def _http_error(cls, status: int) -> discord.HTTPException:
    return cls(SimpleNamespace(status=status, reason="x"), "nope")


@pytest.mark.asyncio
async def test_a_refused_grant_leaves_no_session_behind(rows):
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    world.fail_edit = _http_error(discord.Forbidden, 403)
    text = await cog._grant_or_explain(world.proof, world.member(WINNER), actor_id=1)
    assert text is not None and "Manage Channels" in text
    assert rows.snapshots == {}


@pytest.mark.asyncio
async def test_a_grant_that_may_have_landed_keeps_the_saved_permissions(rows):
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    world.fail_edit = _http_error(discord.DiscordServerError, 503)
    with pytest.raises(discord.DiscordServerError):
        await cog._grant(world.proof, [world.member(WINNER)], actor_id=1)
    assert (GUILD, PROOF) in rows.snapshots


@pytest.mark.asyncio
async def test_a_refused_restore_can_be_tried_again(rows):
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    before = world.stored()
    await cog._grant(world.proof, [world.member(WINNER)], actor_id=1)
    world.gateway_update()
    world.fail_edit = _http_error(discord.Forbidden, 403)
    assert "Manage Channels" in await cog._end_session(world.proof, actor_id=1)
    assert (GUILD, PROOF) in rows.snapshots
    world.fail_edit = None
    assert "over" in await cog._end_session(world.proof, actor_id=1)
    assert world.stored() == before


@pytest.mark.asyncio
async def test_ending_with_an_unreadable_snapshot_changes_nothing(rows):
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    await cog._grant(world.proof, [world.member(WINNER)], actor_id=1)
    world.gateway_update()
    during = world.stored()
    with patch(
        "utils.db.proof_channel_snapshots.get",
        new=AsyncMock(side_effect=OSError("db down")),
    ):
        text = await cog._end_session(world.proof, actor_id=1)
    assert "changed nothing" in text
    assert world.stored() == during


# ---------------------------------------------------------------- restore details


@pytest.mark.asyncio
async def test_a_role_deleted_during_the_session_is_left_out(rows):
    world = _FakeDiscord([*STAFF_ONLY, _ow(SECOND, MEMBER_TYPE, allow=VIEW)])
    cog = _cog(world)
    await cog._grant(world.proof, [world.member(WINNER)], actor_id=1)
    world.gateway_update()
    del world.guild._roles[STAFF]
    await cog._unlock(world.proof, actor_id=1)
    assert world.stored() == {
        (str(GUILD), ROLE_TYPE, 0, VIEW),
        (str(SECOND), MEMBER_TYPE, VIEW, 0),
    }


@pytest.mark.asyncio
async def test_a_channel_moved_to_another_category_gets_its_own_overwrites(rows):
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    before = world.stored()
    await cog._grant(world.proof, [world.member(WINNER)], actor_id=1)
    world.channels[PROOF]["parent_id"] = None
    world.channels[CATEGORY]["permission_overwrites"] = []  # must not be used
    world.gateway_update()
    await cog._unlock(world.proof, actor_id=1)
    assert world.stored() == before


@pytest.mark.asyncio
async def test_a_member_who_left_does_not_block_the_restore(rows):
    world = _FakeDiscord([*STAFF_ONLY, _ow(SECOND, MEMBER_TYPE, allow=VIEW)])
    cog = _cog(world)
    await cog._grant(world.proof, [world.member(WINNER)], actor_id=1)
    world.gateway_update()
    del world.guild._members[SECOND]
    world.left.add(SECOND)
    real = world._edit

    async def refuse_departed(channel_id, **options):
        if any(int(o["id"]) == SECOND for o in options["permission_overwrites"]):
            raise _http_error(discord.HTTPException, 400)
        return await real(channel_id, **options)

    world.proof._state.http.edit_channel = refuse_departed
    await cog._unlock(world.proof, actor_id=1)
    assert world.stored() == {
        (o["id"], o["type"], int(o["allow"]), int(o["deny"])) for o in STAFF_ONLY
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [400, 503])
async def test_a_failed_restore_never_drops_a_member_who_is_still_here(rows, status):
    """Codex P1: not cached isn't the same as gone — a denial must survive."""
    world = _FakeDiscord([*STAFF_ONLY, _ow(SECOND, MEMBER_TYPE, deny=VIEW)])
    cog = _cog(world)
    before = world.stored()
    await cog._grant(world.proof, [world.member(WINNER)], actor_id=1)
    world.gateway_update()
    del world.guild._members[SECOND]
    world.fail_edit = _http_error(discord.HTTPException, status)
    with pytest.raises(discord.HTTPException):
        await cog._unlock(world.proof, actor_id=1)
    assert (GUILD, PROOF) in rows.snapshots
    world.fail_edit = None
    assert await cog._unlock(world.proof, actor_id=1)
    assert world.stored() == before


# ---------------------------------------------------------------- nothing open


@pytest.mark.asyncio
async def test_ending_twice_before_the_cache_catches_up_restores_once(rows):
    """Codex P1: the cached channel still shows the winner after the first end."""
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    before = world.stored()
    await cog._grant(world.proof, [world.member(WINNER)], actor_id=1)
    world.gateway_update()
    assert await cog._unlock(world.proof, actor_id=1)
    assert not await cog._unlock(world.proof, actor_id=1)
    assert world.stored() == before


@pytest.mark.asyncio
async def test_ending_with_no_session_changes_nothing(rows):
    """``-prize`` used to wipe the channel's overwrites even with no session."""
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    text = await cog._end_session(world.proof, actor_id=1)
    assert "No prize session is open" in text
    assert world.edits == []


@pytest.mark.asyncio
async def test_a_session_on_the_previous_proof_channel_is_ended_too(rows):
    """The proof-channel setting moved mid-session: the old one is restored."""
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    other = world.guild.get_channel(OTHER)
    before = world.stored(OTHER)
    await cog._grant(other, [world.member(WINNER)], actor_id=1)
    world.gateway_update()
    text = await cog._end_session(world.proof, actor_id=1)
    assert f"<#{OTHER}>" in text
    assert world.stored(OTHER) == before
    assert PROOF not in world.edits


# ---------------------------------------------------------------- older sessions


LEGACY = [
    _ow(GUILD, ROLE_TYPE, deny=VIEW),
    _ow(WINNER, MEMBER_TYPE, allow=VIEW | SEND),
    _ow(BOT, MEMBER_TYPE, allow=VIEW),
]
LEGACY_READ_ONLY = {
    (str(GUILD), ROLE_TYPE, VIEW, SEND),
    (str(BOT), MEMBER_TYPE, VIEW, 0),
}


@pytest.mark.asyncio
async def test_an_untimed_session_from_an_older_version_can_still_be_ended(rows):
    world = _FakeDiscord(LEGACY)
    cog = _cog(world)
    assert await cog._unlock(world.proof, actor_id=1)
    assert world.stored() == LEGACY_READ_ONLY


@pytest.mark.asyncio
async def test_ending_an_older_session_says_the_channel_is_open_to_everyone(rows):
    world = _FakeDiscord(LEGACY)
    text = await _cog(world)._end_session(world.proof, actor_id=1)
    assert "read-only for **everyone**" in text
    assert "same permissions" not in text


@pytest.mark.asyncio
async def test_granting_over_an_older_untimed_session_is_refused(rows):
    """Codex P1: its winner's access must not be saved as the channel's own.

    Nor may the bot guess it is safe to open up: a private channel can look
    exactly the same.
    """
    world = _FakeDiscord(LEGACY)
    cog = _cog(world)
    text = await cog._grant_or_explain(world.proof, world.member(SECOND), actor_id=1)
    assert text is not None and "`-prize` first" in text
    assert world.edits == [] and rows.snapshots == {}
    await cog._end_session(world.proof, actor_id=1)
    world.gateway_update()
    assert await cog._grant_or_explain(world.proof, world.member(SECOND), actor_id=1) is None


@pytest.mark.asyncio
async def test_a_refused_grant_keeps_an_older_timed_sessions_deadline(rows):
    world = _FakeDiscord(LEGACY)
    cog = _cog(world)
    await rows.upsert_lock(
        guild_id=GUILD, channel_id=PROOF, winner_id=WINNER,
        unlock_at=datetime.now(tz=timezone.utc) + timedelta(minutes=5),
    )
    world.fail_edit = _http_error(discord.Forbidden, 403)
    await cog._grant_or_explain(world.proof, world.member(SECOND), actor_id=1)
    assert rows.snapshots == {} and (GUILD, PROOF) in rows.locks


@pytest.mark.asyncio
async def test_a_deadline_never_outlives_its_saved_permissions(rows):
    """Codex P1: a leftover deadline made the next session end public."""
    world = _FakeDiscord(STAFF_ONLY)
    cog = _cog(world)
    before = world.stored()
    with patch(
        "utils.db.proof_channel_locks.delete_lock",
        new=AsyncMock(side_effect=OSError("db down")),
    ):
        await cog._grant(world.proof, [world.member(WINNER)], actor_id=1, minutes=5)
        world.gateway_update()
        assert await cog._unlock(world.proof, actor_id=1)
    cog._timed_tasks.pop(GUILD).cancel()
    assert rows.locks == {}
    world.gateway_update()
    await cog._grant(world.proof, [world.member(SECOND)], actor_id=1)
    world.gateway_update()
    await cog._unlock(world.proof, actor_id=1)
    assert world.stored() == before


@pytest.mark.asyncio
async def test_granting_over_an_older_timed_session_does_not_save_its_winner(rows):
    world = _FakeDiscord(LEGACY)
    cog = _cog(world)
    await rows.upsert_lock(
        guild_id=GUILD, channel_id=PROOF, winner_id=WINNER,
        unlock_at=datetime.now(tz=timezone.utc) + timedelta(minutes=5),
    )
    await cog._grant(world.proof, [world.member(SECOND)], actor_id=1)
    world.gateway_update()
    await cog._unlock(world.proof, actor_id=1)
    assert world.stored() == LEGACY_READ_ONLY


# ---------------------------------------------------------------- real Postgres


@pytest_asyncio.fixture
async def pg():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres integration test skipped (CI)")
    from utils.db import pool, proof_channel_snapshots

    try:
        await pool.init()
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"Postgres unreachable ({type(exc).__name__}) — skipped")
    await proof_channel_snapshots.delete_for_guild(GUILD)
    await proof_channel_locks.delete_for_guild(GUILD)
    try:
        with patch("services.audit_events.emit_audit_action", new=AsyncMock()):
            yield proof_channel_snapshots
    finally:
        await proof_channel_snapshots.delete_for_guild(GUILD)
        await proof_channel_locks.delete_for_guild(GUILD)
        await pool.close()


@pytest.mark.asyncio
async def test_grant_restart_and_restore_against_real_postgres(pg):
    high_bit = discord.Permissions(use_external_apps=True).value  # past 32 bits
    own = [*STAFF_ONLY, _ow(SECOND, MEMBER_TYPE, allow=VIEW | high_bit)]
    world = _FakeDiscord(own)
    before = world.stored()
    first = _cog(world)
    await first._grant(world.proof, [world.member(WINNER)], actor_id=1, minutes=5)
    first._timed_tasks[GUILD].cancel()
    world.gateway_update()
    assert await pg.channel_ids_for_guild(GUILD) == [PROOF]

    second = _cog(world)  # a new process
    assert await second._unlock(world.proof, actor_id=None, actor_type="system")
    assert world.stored() == before
    assert await pg.get(GUILD, PROOF) is None
    assert not await proof_channel_locks.has_lock(GUILD, PROOF)


@pytest.mark.asyncio
async def test_ending_a_session_clears_both_rows_in_one_statement(pg):
    await pg.insert_if_absent(
        guild_id=GUILD, channel_id=PROOF, synced=True, category_id=1, overwrites=[]
    )
    await proof_channel_locks.upsert_lock(
        guild_id=GUILD, channel_id=PROOF, winner_id=1,
        unlock_at=datetime.now(tz=timezone.utc),
    )
    await pg.delete_session(GUILD, PROOF)
    assert await pg.get(GUILD, PROOF) is None
    assert not await proof_channel_locks.has_lock(GUILD, PROOF)


@pytest.mark.asyncio
async def test_only_the_first_snapshot_is_kept_under_concurrency(pg):
    async def insert(allow: int) -> bool:
        return await pg.insert_if_absent(
            guild_id=GUILD, channel_id=PROOF, synced=False, category_id=None,
            overwrites=[{"id": 1, "type": "role", "allow": allow, "deny": 0}],
        )

    results = await asyncio.gather(*(insert(n) for n in range(8)))
    assert results.count(True) == 1
    row = await pg.get(GUILD, PROOF)
    assert row["overwrites"][0]["allow"] == results.index(True)


def test_capture_marks_uncached_targets_by_type():
    role = discord.Object(id=1, type=discord.Role)
    gone = discord.Object(id=2, type=discord.User)
    channel = SimpleNamespace(
        overwrites={role: discord.PermissionOverwrite(view_channel=True),
                    gone: discord.PermissionOverwrite(view_channel=False)},
        permissions_synced=False, category_id=None,
    )
    kinds = {o["id"]: o["type"] for o in proof_session.capture(channel).overwrites}
    assert kinds == {1: "role", 2: "member"}
