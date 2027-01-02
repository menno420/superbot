"""Use real channel memory. Only the Discord fetch and central reader are fakes."""

import asyncio
import time
from contextlib import ExitStack, nullcontext
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.runtime.ai.contracts import AIImage
from services import ai_conversation_service as memory
from services import ai_pictures, ai_reply_context, ai_visual_context

# ruff: noqa: S101

_CONSENT = "Allow <@1> to send my avatar to AI once"
_FOLLOW = "What colour is the hoop?"
_SEEN = ai_pictures.Pictures(images=(AIImage(b"pixels", "Picture 1"),))


def _asset(name):
    return SimpleNamespace(
        with_size=lambda size: SimpleNamespace(
            url=f"https://cdn.discordapp.com/{name}/{size}"
        )
    )


def _message(mid=11, *, actor=1, guild=2, channel=3, upload=False, reply=None):
    server = SimpleNamespace(id=guild)
    members = {
        i: SimpleNamespace(
            id=i,
            guild=server,
            bot=i == 9,
            display_avatar=_asset(f"server-{i}"),
            avatar=_asset(f"global-{i}"),
            default_avatar=_asset("default"),
            allowed=True,
        )
        for i in (1, 4, 5, 9)
    }
    server.me = members[9]
    server.get_member = members.get
    return SimpleNamespace(
        id=mid,
        author=members[actor],
        guild=server,
        channel=SimpleNamespace(
            id=channel,
            fetch_message=AsyncMock(side_effect=LookupError),
            permissions_for=lambda m: SimpleNamespace(
                view_channel=True, read_message_history=m.allowed
            ),
        ),
        edited_at=None,
        mentions=[],
        attachments=[SimpleNamespace(content_type="image/png", size=5)]
        if upload
        else [],
        reference=SimpleNamespace(message_id=reply.id, resolved=reply)
        if reply
        else None,
    )


@pytest.fixture(autouse=True)
def reader(monkeypatch):
    def read(source, *, allowed, include_reply, avatar_urls, **_):
        assert not include_reply
        if allowed and (avatar_urls or ai_pictures.direct_in(source)):
            return _SEEN
        return ai_pictures.NOTHING

    memory._reset_for_tests()
    look = AsyncMock(side_effect=read)
    monkeypatch.setattr(ai_pictures, "look", look)
    yield look
    memory._reset_for_tests()


async def _ask(msg, text, *, allowed=True, addressed=True, watches=None):
    msg.content = f"<@9> {text}" if addressed else text
    with (nullcontext(watches) if watches else ExitStack()) as stack:
        return await ai_visual_context.prepare(
            msg, text, allowed=allowed, addressed=addressed, bot_id=9, correlation_id="abc",
            watches=stack,
            bot=SimpleNamespace(get_guild=lambda _: msg.guild, get_channel=lambda _: msg.channel),
        )


def _remember(source=10, answer=20, *, user=1, lifetime=300):
    ref = memory.VisualReference(source, answer, time.time() + lifetime)
    memory.append(
        2, 3, user_id=user, role="assistant", text="I see a hoop.", visual=ref
    )
    return ref


async def test_reply_to_bot_restores_original_and_preserves_expiry(reader):
    original = _message(10, upload=True)
    result = await _ask(original, "What is this?")
    assert result.reference.source_id == 10
    ref = replace(result.reference, answer_id=20)
    memory.append(2, 3, user_id=1, role="assistant", text="A hoop.", visual=ref)
    _remember(12, 22)  # a newer subject cannot take over an explicit reply
    msg = _message(reply=_message(20, actor=9))
    fresh = _message(10, upload=True)
    msg.channel.fetch_message = AsyncMock(return_value=fresh)
    follow = await _ask(msg, _FOLLOW)
    msg.channel.fetch_message.assert_awaited_once_with(10)
    assert reader.await_args.args[0] is fresh
    assert reader.await_args.kwargs["user_id"] == 1
    assert follow.reference.expires == ref.expires
    assert follow.pictures.images == _SEEN.images


async def test_new_upload_wins_and_implicit_follow_up_uses_latest_subject(reader):
    _remember()
    msg = _message(12, upload=True, reply=_message(10, upload=True))
    result = await _ask(msg, "Draw this")
    msg.channel.fetch_message.assert_not_awaited()
    assert reader.await_args.args[0] is msg
    assert result.reference.source_id == 12
    _remember(12, 22)
    follow = _message()
    follow.channel.fetch_message = AsyncMock(return_value=msg)
    assert (await _ask(follow, "Make it realistic.")).pictures.images
    follow.channel.fetch_message.assert_awaited_once_with(12)


@pytest.mark.parametrize("scope", [{"actor": 4}, {"channel": 8}, {"guild": 8}])
async def test_no_cross_actor_channel_or_guild_even_with_target_id(scope):
    _remember()
    msg = _message(reply=_message(20, actor=9), **scope)
    assert not (await _ask(msg, _FOLLOW)).pictures.images
    msg.channel.fetch_message.assert_not_awaited()


@pytest.mark.parametrize(
    "reason", ["expired", "forget", "blocked", "bot", "user", "other"]
)
async def test_reference_cannot_outlive_access_or_subject(reason):
    _remember(lifetime=-1 if reason == "expired" else 300)
    msg = _message()
    if reason == "forget":
        memory.forget_channel(2, 3)
    if reason == "other":
        _remember(13, 23, user=4)
    msg.author.allowed = reason != "user"
    msg.guild.me.allowed = reason != "bot"
    result = await _ask(
        msg, "Describe the previous picture", allowed=reason != "blocked"
    )
    assert not result.pictures.images
    assert result.answer
    msg.channel.fetch_message.assert_not_awaited()


@pytest.mark.parametrize(
    "issue", ["deleted", "edited", "replaced", "empty", "forgotten"]
)
async def test_follow_up_must_refetch_a_matching_unedited_upload(issue, reader):
    _remember()
    msg = _message(reply=_message(20, actor=9))
    fresh = _message(10, actor=4 if issue == "replaced" else 1, upload=issue != "empty")

    async def fetch(_):
        if issue == "deleted":
            raise LookupError
        if issue == "forgotten":
            memory.forget_channel(2, 3)
        if issue == "edited":
            fresh.edited_at = object()
        return fresh

    msg.channel.fetch_message = AsyncMock(side_effect=fetch)
    result = await _ask(msg, _FOLLOW)
    assert result.answer
    assert not result.pictures.images
    reader.assert_not_awaited()


async def test_direct_reply_does_not_trust_stale_discord_cache(reader):
    msg = _message(reply=_message(10, upload=True))
    assert (await _ask(msg, "Describe this")).answer
    msg.channel.fetch_message.assert_awaited_once_with(10)
    reader.assert_not_awaited()


@pytest.mark.parametrize("scope", [{"channel": 8}, {"guild": 8}])
async def test_cross_post_cannot_supply_a_direct_reply(scope, reader):
    msg = _message(reply=_message(10, upload=True, **scope))
    assert not (await _ask(msg, "Describe this")).pictures.images
    msg.channel.fetch_message.assert_not_awaited()
    reader.assert_not_awaited()


@pytest.mark.parametrize(
    ("text", "reason", "expected"),
    [
        ("What is this?", "too_large", "8 MiB"),
        ("What is this?", "timeout", "timed out"),
        ("Wat is dit?", "member_limit", "daglimiet"),
        ("Draw this", "invalid", "PNG"),
    ],
)
async def test_failure_is_specific_and_not_remembered_as_seen(
    text, reason, expected, reader
):
    reader.side_effect = None
    reader.return_value = ai_pictures.Pictures(
        outcomes=(ai_pictures.PictureOutcome(1, "attachment", reason, "read"),)
    )
    result = await _ask(_message(upload=True), text)
    assert expected in result.answer
    assert result.reference is None
    assert not result.pictures.images


async def test_capability_is_not_permission_to_read_the_avatar(reader):
    msg = _message()
    assert (await _ask(msg, "Can you see my profile picture?")).answer
    assert "GIF" in (await _ask(msg, "Can you see attachments?")).answer
    assert "uit" in (await _ask(msg, "Kun je afbeeldingen zien?", allowed=False)).answer
    reader.assert_not_awaited()


@pytest.mark.parametrize(
    "ask",
    [
        "What time is it?",
        "Draw a cat",
        "Thanks!",
        "What colour is grass?",
        "What command can I use to change my avatar?",
    ],
)
async def test_unrelated_turn_does_not_attach_an_older_picture(ask):
    _remember()
    msg = _message()
    assert not (await _ask(msg, ask)).pictures.images
    msg.channel.fetch_message.assert_not_awaited()


@pytest.mark.parametrize(
    ("text", "asset"),
    [
        ("Describe my avatar", "server-1"),
        ("Beschrijf mijn profielfoto", "server-1"),
        ("Describe my global avatar", "global-1"),
        ("Draw my avatar", "server-1"),
    ],
)
async def test_own_avatar_is_explicit_and_never_resurfaces(text, asset, reader):
    msg = _message()
    result = await _ask(msg, text)
    assert result.pictures.images
    assert result.reference is None
    assert reader.await_args.kwargs["avatar_urls"] == (
        f"https://cdn.discordapp.com/{asset}/512",
    )


async def test_no_global_avatar_uses_discord_default(reader):
    msg = _message()
    msg.author.avatar = None
    await _ask(msg, "Describe my global avatar")
    assert reader.await_args.kwargs["avatar_urls"] == (
        "https://cdn.discordapp.com/default/512",
    )


@pytest.mark.parametrize(
    "text",
    [
        "Can you see my profile picture?",
        "Describe <@4>'s avatar",
        "Describe Sam's avatar",
        "Don't describe my avatar",
        "How do I change my avatar?",
        "What command can I use to change my avatar?",
    ],
)
async def test_capability_questions_and_unapproved_avatars_never_send_pixels(text):
    msg = _message()
    msg.mentions = [msg.guild.get_member(4)]
    assert not (await _ask(msg, text)).pictures.images
    msg.channel.fetch_message.assert_not_awaited()


async def _grant(*, age=0):
    consent = _message(19, actor=4)
    consent.mentions = [consent.guild.get_member(1)]
    result = await _ask(consent, _CONSENT)
    assert result.grant
    if age:
        memory.append(
            2,
            3,
            user_id=4,
            role="assistant",
            text=result.answer,
            avatar_grant=result.grant,
            ts=time.time() - age,
        )
    else:
        ai_reply_context.remember_own_reply(
            2, 3, 4, result.answer, avatar_grant=result.grant
        )
    return consent, result.grant


async def test_history_or_quoted_consent_text_cannot_issue_permission(reader):
    memory.append(2, 3, user_id=4, role="user", text=_CONSENT)
    msg = _message()
    msg.mentions = [msg.guild.get_member(4)]
    assert not (await _ask(msg, "Describe <@4>'s avatar")).pictures.images
    reader.assert_not_awaited()
    msg.channel.fetch_message.assert_not_awaited()


async def test_one_consent_allows_only_one_simultaneous_request(reader):
    consent, grant = await _grant()
    msg = _message()
    msg.mentions = [msg.guild.get_member(4)]
    msg.channel.fetch_message = AsyncMock(return_value=consent)
    text = "Compare my avatar and <@4>'s avatar"
    results = await asyncio.gather(_ask(msg, text), _ask(msg, text))
    assert sum(bool(r.pictures.images) for r in results) == 1
    assert grant.used
    assert reader.await_count == 1
    assert reader.await_args.kwargs["avatar_urls"] == (
        "https://cdn.discordapp.com/server-1/512",
        "https://cdn.discordapp.com/server-4/512",
    )


@pytest.mark.parametrize("issue", ["edited", "not_addressed", "disabled", "unresolved"])
async def test_permission_requires_direct_unedited_opt_in(issue):
    msg = _message(19, actor=4)
    if issue != "unresolved":
        msg.mentions = [msg.guild.get_member(1)]
    if issue == "edited":
        msg.edited_at = object()
    result = await _ask(
        msg, _CONSENT, allowed=issue != "disabled", addressed=issue != "not_addressed"
    )
    assert result.grant is None
    assert not result.pictures.images


@pytest.mark.parametrize(
    "issue",
    [
        "deleted",
        "edited",
        "expired",
        "access",
        "requester",
        "channel",
        "guild",
        "forgotten",
        "disabled",
    ],
)
async def test_grant_scope_and_revocation_checked_before_using_avatar(issue, reader):
    consent, grant = await _grant(age=301 if issue == "expired" else 0)
    msg = _message(
        actor=5 if issue == "requester" else 1,
        channel=7 if issue == "channel" else 3,
        guild=8 if issue == "guild" else 2,
    )
    owner = msg.guild.get_member(4)
    msg.mentions = [owner]
    owner.allowed = issue != "access"
    if issue == "edited":
        consent.edited_at = object()
    if issue == "forgotten":
        memory.forget_channel(2, 3)
    if issue != "deleted":
        msg.channel.fetch_message = AsyncMock(return_value=consent)
    result = await _ask(msg, "Describe <@4>'s avatar", allowed=issue != "disabled")
    assert not result.pictures.images
    assert not grant.used
    reader.assert_not_awaited()


@pytest.mark.parametrize("removed", [True, False])
async def test_avatar_owner_loses_access_during_consent_fetch(reader, removed):
    consent, grant = await _grant()
    msg = _message()
    owner = msg.guild.get_member(4)
    msg.mentions = [owner]

    async def revoke(_):
        if removed:
            lookup = msg.guild.get_member
            msg.guild.get_member = lambda uid: None if uid == 4 else lookup(uid)
        else:
            owner.allowed = False
        return consent

    msg.channel.fetch_message = revoke
    result = await _ask(msg, "Describe <@4>'s avatar")
    assert not result.pictures.images
    assert not grant.used
    reader.assert_not_awaited()


@pytest.mark.parametrize("change", ["delete", "forget", "revoke", "unrelated"])
async def test_visual_source_changes_while_loading(reader, change):
    _remember()
    msg = _message(reply=_message(20, actor=9))
    msg.channel.fetch_message = AsyncMock(return_value=_message(10, upload=True))

    async def delayed(*args, **kwargs):
        if change == "forget":
            memory.forget_channel(2, 3)
        elif change == "revoke":
            msg.author.allowed = False
        else:
            memory.invalidate(2, 3, {10 if change == "delete" else 99})
        return _SEEN

    reader.side_effect = delayed
    result = await _ask(msg, _FOLLOW)
    reader.assert_awaited_once()
    assert bool(result.pictures.images) == (change == "unrelated")
    assert bool(result.reference) == (change == "unrelated")


async def test_avatar_pixels_discarded_when_owner_loses_access_during_download(reader):
    consent, grant = await _grant()
    msg = _message()
    owner = msg.guild.get_member(4)
    msg.mentions = [owner]
    msg.channel.fetch_message = AsyncMock(return_value=consent)

    async def delayed(*args, **kwargs):
        owner.allowed = False
        return _SEEN

    reader.side_effect = delayed
    result = await _ask(msg, "Describe <@4>'s avatar")
    assert grant.used  # The one-use permission cannot be replayed after download.
    assert not result.pictures.images


@pytest.mark.parametrize("reason", ["source", "asker", "request", "bot"])
async def test_reply_invalidated_between_preparation_and_dispatch(reason):
    source = _message(10, actor=4, upload=True)
    msg = _message(reply=source)
    msg.channel.fetch_message = AsyncMock(return_value=source)
    with ExitStack() as watches:
        result = await _ask(msg, "Describe this", watches=watches)
        check = result.pictures.source_current
        assert check()
        memory.invalidate(2, 3, {88})
        assert check()
        if reason in ("source", "request"):
            memory.invalidate(2, 3, {source.id if reason == "source" else msg.id})
        else:
            (msg.author if reason == "asker" else msg.guild.me).allowed = False
        assert not check()
    assert not memory._SCANS


@pytest.mark.parametrize("reason", ["withdraw", "access", "leave"])
async def test_avatar_permission_rechecked_after_preparation(reason):
    consent, _ = await _grant()
    msg = _message()
    msg.mentions = [msg.guild.get_member(4)]
    msg.channel.fetch_message = AsyncMock(return_value=consent)
    with ExitStack() as watches:
        result = await _ask(msg, "Compare my avatar and <@4>'s avatar", watches=watches)
        check = result.pictures.source_current
        assert check()
        if reason == "withdraw":
            memory.invalidate(2, 3, {consent.id})
        elif reason == "leave":
            get = msg.guild.get_member
            msg.guild.get_member = lambda uid: None if uid == 4 else get(uid)
        else:
            msg.guild.get_member(4).allowed = False
        assert not check()
    assert not memory._SCANS


async def test_direct_upload_without_history_still_requires_view_channel():
    msg = _message(upload=True)
    visible = True
    msg.channel.permissions_for = lambda _: SimpleNamespace(
        view_channel=visible, read_message_history=False
    )
    with ExitStack() as watches:
        result = await _ask(msg, "Describe this", watches=watches)
        check = result.pictures.source_current
        assert check()
        visible = False
        assert not check()


async def test_cancelled_turn_releases_watchers():
    ready = asyncio.Event()

    async def pending():
        with ExitStack() as watches:
            result = await _ask(_message(upload=True), "Describe this", watches=watches)
            ready.set()
            assert result.pictures.source_current()
            await asyncio.Event().wait()

    task = asyncio.create_task(pending())
    await asyncio.wait_for(ready.wait(), 2)
    assert memory._SCANS
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not memory._SCANS


@pytest.mark.parametrize("removed", [1, 4, 9])
async def test_private_thread_removal_after_preparation_blocks_dispatch(removed):
    from unittest.mock import MagicMock

    import discord

    consent, _ = await _grant()
    msg = _message()
    msg.mentions = [msg.guild.get_member(4)]
    thread = MagicMock(spec=discord.Thread, id=msg.channel.id)
    thread.is_private.return_value = True
    thread.me = SimpleNamespace(id=9)
    thread.members = [SimpleNamespace(id=1), SimpleNamespace(id=4)]
    # Parent permissions stay unchanged when a member is removed from a thread.
    thread.permissions_for.return_value = discord.Permissions(
        view_channel=True, read_message_history=True
    )
    thread.fetch_message = AsyncMock(return_value=consent)
    msg.channel = thread
    with ExitStack() as watches:
        result = await _ask(msg, "Compare my avatar and <@4>'s avatar", watches=watches)
        check = result.pictures.source_current
        assert check()
        if removed == 9:
            thread.me = None
        else:
            thread.members = [item for item in thread.members if item.id != removed]
        assert not check()


async def test_private_thread_upload_requires_membership_or_manage_threads():
    from unittest.mock import MagicMock

    import discord

    msg = _message(upload=True)
    thread = MagicMock(spec=discord.Thread, id=msg.channel.id)
    thread.is_private.return_value = True
    thread.me = SimpleNamespace(id=9)
    thread.members = []
    permissions = discord.Permissions(view_channel=True, manage_threads=True)
    thread.permissions_for.return_value = permissions
    msg.channel = thread
    with ExitStack() as watches:
        result = await _ask(msg, "Describe this", watches=watches)
        check = result.pictures.source_current
        assert check()
        permissions.manage_threads = False
        assert not check()


@pytest.mark.parametrize("avatar", [False, True])
async def test_request_withdrawn_during_source_fetch_stops_before_reading_pixels(reader, avatar):
    source, grant = await _grant() if avatar else (_message(10, actor=4, upload=True), None)
    msg = _message(reply=None if avatar else source)
    msg.mentions = [msg.guild.get_member(4)] if avatar else []

    async def fetch(mid):
        assert mid == source.id
        memory.invalidate(2, 3, {msg.id})
        return source

    msg.channel.fetch_message = AsyncMock(side_effect=fetch)
    result = await _ask(msg, "Describe <@4>'s avatar" if avatar else "Describe this")
    msg.channel.fetch_message.assert_awaited_once_with(source.id)
    reader.assert_not_awaited()
    assert not result.pictures.images
    assert grant is None or not grant.used
    assert not memory._SCANS


@pytest.mark.parametrize("text", ["Recreate what u see", "Recreate the image"])
async def test_recreation_requires_current_reference(text, reader):
    missing = await _ask(_message(), text)
    assert missing.answer and not missing.pictures.images
    reader.assert_not_awaited()
    _remember()
    msg = _message()
    msg.channel.fetch_message = AsyncMock(return_value=_message(10, upload=True))
    assert (await _ask(msg, text)).pictures.images
    msg.channel.fetch_message.assert_awaited_once_with(10)
