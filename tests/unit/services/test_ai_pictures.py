"""What the chat AI gets to see, and what it never opens."""

from __future__ import annotations

import asyncio
import io
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, call

import pytest
from PIL import Image

from services import ai_permission_service as limits
from services import ai_pictures

# ruff: noqa: S101

PROXY = "https://images-ext-1.discordapp.net/external/abc/https/media.tenor.com/x.png"


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    limits._reset_for_tests()
    monkeypatch.setattr(ai_pictures, "_EMBED_WAIT_SECONDS", 0)
    yield
    limits._reset_for_tests()


def _file(kind="PNG", size=(1600, 800), frames=1, mode="RGB"):
    colours = ["red", "lime", "blue", "white", "black", "yellow", "cyan", "gray"]
    pictures = [Image.new(mode, size, colours[n % 8]) for n in range(frames)]
    out = io.BytesIO()
    more = {"save_all": True, "append_images": pictures[1:]} if frames > 1 else {}
    pictures[0].save(out, kind, **more)
    return out.getvalue()


def _attachment(data=None, kind="image/png", size=None):
    data = _file() if data is None else data
    return SimpleNamespace(
        content_type=kind,
        filename="a.png",
        size=len(data) if size is None else size,
        read=AsyncMock(return_value=data),
    )


def _message(*attachments, embeds=(), content="", reply=None):
    return SimpleNamespace(
        id=1,
        author=object(),
        attachments=list(attachments),
        embeds=list(embeds),
        content=content,
        reference=SimpleNamespace(resolved=reply) if reply else None,
        channel=SimpleNamespace(fetch_message=AsyncMock()),
    )


def _embed(kind="gifv", proxy=PROXY):
    return SimpleNamespace(
        type=kind, thumbnail=SimpleNamespace(proxy_url=proxy, url=proxy)
    )


async def _look(message, *, allowed=True, user=2):
    return await ai_pictures.look(message, allowed=allowed, guild_id=1, user_id=user)


def _opened(image):
    return Image.open(io.BytesIO(image.data))


async def test_a_message_without_a_picture_changes_nothing():
    assert await _look(_message(content="hello")) == ai_pictures.Pictures()


async def test_switched_off_opens_nothing_and_says_so():
    attachment = _attachment()
    seen = await _look(_message(attachment), allowed=False)
    assert not seen.images
    assert "switched off" in seen.note
    attachment.read.assert_not_awaited()
    assert limits.take_pictures(1, 2, 99) == limits.PICTURES_PER_MEMBER


@pytest.mark.parametrize(
    ("kind", "mime"),
    [("PNG", "image/png"), ("JPEG", "image/jpeg"), ("WEBP", "image/webp")],
)
async def test_a_picture_is_made_small(kind, mime):
    (image,) = (await _look(_message(_attachment(_file(kind), mime)))).images
    assert _opened(image).size == (1024, 512)
    assert _opened(image).format == "JPEG"
    assert image.detailed
    assert "bytes" not in repr(image)
    assert str(image.data)[:20] not in repr(image)


async def test_a_see_through_picture_is_not_black():
    out = io.BytesIO()
    Image.new("RGBA", (64, 64), (0, 0, 0, 0)).save(out, "PNG")
    (image,) = (await _look(_message(_attachment(out.getvalue())))).images
    assert _opened(image).getpixel((5, 5)) == (255, 255, 255)


@pytest.mark.parametrize("kind", ["GIF", "WEBP"])
async def test_a_moving_picture_becomes_its_first_last_and_middle_moments(kind):
    data = _file(kind, (900, 900), frames=8)
    images = (await _look(_message(_attachment(data, f"image/{kind.lower()}")))).images
    assert len(images) == ai_pictures.MAX_FRAMES
    assert all(max(_opened(i).size) == ai_pictures.FRAME_SIDE for i in images)
    assert not any(i.detailed for i in images)
    first, last = (_opened(i).getpixel((9, 9)) for i in (images[0], images[-1]))
    assert first[0] > 200 > 60 > first[2]  # red
    assert max(last) - min(last) < 20  # gray
    assert "moment 1 of 4" in images[0].label


async def test_the_message_it_replies_to_counts_too():
    asked = _message(content="what is this?", reply=_message(_attachment()))
    assert ai_pictures.any_in(asked)
    assert len((await _look(asked)).images) == 1


async def test_a_deleted_message_is_no_picture():
    asked = _message(content="what is this?")
    asked.reference = SimpleNamespace(resolved=SimpleNamespace(id=4))
    assert not ai_pictures.any_in(asked)


async def test_a_gif_from_the_picker(monkeypatch):
    download = AsyncMock(return_value=_file())
    monkeypatch.setattr(ai_pictures, "_download", download)
    (image,) = (await _look(_message(embeds=[_embed()]))).images
    download.assert_awaited_once_with(PROXY)
    assert "from a moving picture" in image.label


async def test_a_gif_whose_preview_comes_a_moment_later(monkeypatch):
    monkeypatch.setattr(ai_pictures, "_download", AsyncMock(return_value=_file()))
    message = _message(content="https://tenor.com/view/cat-gif-1")
    message.channel.fetch_message.return_value = _message(
        embeds=[_embed()], content=message.content
    )
    assert len((await _look(message)).images) == 1


@pytest.mark.parametrize(
    "url",
    [
        "http://cdn.discordapp.com/a.png",
        "https://evil.example/a.png",
        "https://discordapp.net.evil.example/a.png",
        "https://evildiscordapp.net/a.png",
        "https://cdn.discordapp.com@evil.example/a.png",
        "https://cdn.discordapp.com:8443/a.png",
        "https://127.0.0.1/a.png",
        "https://[broken/a.png",
        "file:///etc/passwd",
        None,
    ],
)
async def test_only_discords_own_servers_are_opened(monkeypatch, url):
    download = AsyncMock()
    monkeypatch.setattr(ai_pictures, "_download", download)
    assert not (await _look(_message(embeds=[_embed("image", url)]))).images
    download.assert_not_awaited()


async def test_the_small_picture_beside_a_website_link_is_not_looked_at():
    assert not ai_pictures.any_in(_message(embeds=[_embed("article")]))


@pytest.mark.parametrize(
    "attachment",
    [
        _attachment(b"not a picture"),
        _attachment(size=ai_pictures.MAX_BYTES + 1),
        _attachment(b"x" * (ai_pictures.MAX_BYTES + 1), size=5),
        _attachment(_file("BMP")),
    ],
)
async def test_what_can_not_be_opened_is_admitted(attachment):
    seen = await _look(_message(attachment))
    assert not seen.images
    assert "can not see" in seen.note


async def test_a_picture_that_unpacks_huge_is_refused(monkeypatch):
    monkeypatch.setattr(ai_pictures, "MAX_PIXELS", 1000)
    assert not (await _look(_message(_attachment()))).images


async def test_a_long_heavy_animation_is_read_only_at_its_start(monkeypatch):
    monkeypatch.setattr(ai_pictures, "MAX_ANIMATION_PIXELS", 100 * 100 * 2)
    data = _file("GIF", (100, 100), frames=8)
    images = (await _look(_message(_attachment(data, "image/gif")))).images
    assert len(images) == 2


async def test_a_video_or_text_file_is_no_picture():
    assert not ai_pictures.any_in(_message(_attachment(kind="video/mp4")))
    assert not ai_pictures.any_in(_message(_attachment(kind="image/svg+xml")))


async def test_too_many_pictures_and_one_broken_one():
    pictures = [_attachment(b"broken"), *(_attachment() for _ in range(4))]
    seen = await _look(_message(*pictures))
    assert len(seen.images) == ai_pictures.MAX_PICTURES - 1
    assert "2 of the 5" in seen.note


async def test_the_limit_for_one_member_and_for_the_server(monkeypatch):
    assert limits.take_pictures(1, 2, 99) == limits.PICTURES_PER_MEMBER
    attachment = _attachment()
    seen = await _look(_message(attachment))
    assert "limit" in seen.note
    attachment.read.assert_not_awaited()
    assert (await _look(_message(_attachment()), user=3)).images  # someone else
    taken = sum(limits.take_pictures(1, user, 10) for user in range(4, 20))
    assert taken == limits.PICTURES_PER_SERVER - limits.PICTURES_PER_MEMBER - 1
    assert limits.take_pictures(7, 2, 1) == 1  # another server
    monkeypatch.setattr(limits.time, "strftime", lambda *_: "tomorrow")
    assert limits.take_pictures(1, 2, 1) == 1


async def test_a_fault_never_costs_the_answer(monkeypatch):
    monkeypatch.setattr(ai_pictures, "_look", AsyncMock(side_effect=RuntimeError))
    assert "can not see" in (await _look(_message(_attachment()))).note


@pytest.mark.parametrize(("status", "size"), [(404, 1), (302, 1), (200, 9_000_000)])
async def test_a_download_stops_at_the_limit(monkeypatch, status, size):
    async def chunks(_n):
        for _ in range(0, size, 65536):
            yield b"x" * 65536

    class Reply:
        content = SimpleNamespace(iter_chunked=chunks)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

    Reply.status = status

    class Session(Reply):
        def get(self, _url, *, allow_redirects):
            assert allow_redirects is False
            return Reply()

    monkeypatch.setattr(ai_pictures.aiohttp, "ClientSession", lambda **_: Session())
    with pytest.raises(ValueError, match="picture"):
        await ai_pictures._download(PROXY)


def test_remembered_words_say_a_picture_came_with_them():
    marked = ai_pictures.words_with_mark(_message(_attachment()), "what is this?")
    assert marked.startswith("what is this? [a picture came")
    assert ai_pictures.words_with_mark(_message(), "hello") == "hello"


@pytest.mark.parametrize("mime", [None, "application/octet-stream", "image/jpeg"])
async def test_real_format_wins_over_mobile_upload_hints(mime):
    attachment = _attachment(_file("WEBP", (40, 20)), kind=mime)
    attachment.filename = "IMG_1.PNG"
    pictures = await _look(_message(attachment))
    assert _opened(pictures.images[0]).size == (40, 20)
    assert pictures.seen == 1
    assert not pictures.failures


@pytest.mark.parametrize(
    ("data", "mime", "reason"),
    [
        (b"no image", "image/jpeg", "invalid"),
        (_file("BMP", (12, 12)), "image/png", "unsupported"),
        (b"<svg/>", "image/svg+xml", "unsupported"),
        (_file("PNG", (90, 90))[:60], "image/png", "decode"),
    ],
)
async def test_bad_image_reason_and_member_refund(data, mime, reason):
    pictures = await _look(_message(_attachment(data, mime)))
    assert pictures.failures[0].reason == reason
    assert limits.take_pictures(1, 2, 99) == limits.PICTURES_PER_MEMBER


async def test_disabled_does_not_refresh_preview_or_read_avatar(monkeypatch):
    download = AsyncMock()
    monkeypatch.setattr(ai_pictures, "_download", download)
    msg = _message(content="https://tenor.com/view/cat-gif-1")
    pictures = await ai_pictures.look(
        msg, allowed=False, guild_id=1, user_id=2, avatar_urls=(PROXY,)
    )
    assert [o.reason for o in pictures.failures] == ["disabled", "disabled"]
    msg.channel.fetch_message.assert_not_awaited()
    download.assert_not_awaited()


async def test_missing_preview_and_edit_do_not_import_another_image(monkeypatch):
    download = AsyncMock()
    monkeypatch.setattr(ai_pictures, "_download", download)
    msg = _message(content="https://tenor.com/view/cat-gif-1")
    msg.channel.fetch_message.return_value = _message(
        _attachment(), embeds=[_embed()], content="different"
    )
    assert (await _look(msg)).failures[0].reason == "preview_missing"
    msg.channel.fetch_message.assert_awaited_once()
    download.assert_not_awaited()


async def test_unsupported_mobile_raster_is_recognized_without_opening_it():
    upload = _attachment(b"secret", kind="image/heic")
    upload.filename = "IMG_2.heic"
    msg = _message(upload)
    assert ai_pictures.direct_in(msg)
    assert ai_pictures.any_in(msg)
    assert (await _look(msg)).failures[0].reason == "unsupported"
    upload.read.assert_not_awaited()


async def test_delayed_discord_image_waits_for_metadata_not_the_text_link(monkeypatch):
    download = AsyncMock(return_value=_file(size=(10, 10)))
    monkeypatch.setattr(ai_pictures, "_download", download)
    msg = _message(content="https://cdn.discordapp.com/attachments/1/2/photo.jpg?abc")
    msg.channel.fetch_message.return_value = _message(
        embeds=[_embed("image")], content=msg.content
    )
    result = await _look(msg)
    assert result.images[0].label == "Picture 1"
    download.assert_awaited_once_with(PROXY)


async def test_image_embed_uses_discord_image_field_without_thumbnail(monkeypatch):
    download = AsyncMock(return_value=_file(size=(10, 10)))
    monkeypatch.setattr(ai_pictures, "_download", download)
    embed = SimpleNamespace(type="image", image=SimpleNamespace(proxy_url=PROXY))
    assert (await _look(_message(embeds=[embed]))).seen == 1
    download.assert_awaited_once_with(PROXY)


async def test_original_failure_uses_cache_once_and_bills_one_source(
    monkeypatch, caplog
):
    attachment = _attachment(b"")
    attachment.size = None
    attachment.url = "https://cdn.discordapp.com/attachments/1/2/example.gif"
    attachment.proxy_url = PROXY
    download = AsyncMock(
        side_effect=[
            ai_pictures._PictureError("unavailable", status=404),
            _file("GIF", (32, 32), 5),
        ]
    )
    monkeypatch.setattr(ai_pictures, "_download", download)
    with caplog.at_level(logging.INFO, logger=ai_pictures.logger.name):
        pictures = await _look(_message(attachment))
    assert pictures.outcomes[0].retried
    assert "retry_reason=unavailable last_http_error=404" in caplog.text
    assert "format=GIF" in caplog.text
    assert "example.gif" not in caplog.text
    assert pictures.seen == 1
    assert len(pictures.images) == 4
    assert download.await_args_list == [call(attachment.url), call(PROXY)]
    assert limits.take_pictures(1, 2, 99) == limits.PICTURES_PER_MEMBER - 1


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (TimeoutError("secret"), "timeout"),
        (ai_pictures._PictureError("cdn_rejected"), "cdn_rejected"),
        (OSError("secret"), "unavailable"),
        (RuntimeError("secret"), "internal"),
    ],
)
async def test_no_external_fallback_and_no_private_details_in_logs(
    monkeypatch, caplog, error, reason
):
    attachment = _attachment(b"")
    attachment.url = "https://cdn.discordapp.com/attachments/1/2/name.png?secret"
    attachment.proxy_url = "https://evil.example/secret"
    download = AsyncMock(side_effect=error)
    monkeypatch.setattr(ai_pictures, "_download", download)
    with caplog.at_level(logging.INFO, logger=ai_pictures.logger.name):
        pictures = await ai_pictures.look(
            _message(attachment, content="secret"),
            allowed=True,
            guild_id=1,
            user_id=2,
            correlation_id="bad\nsecret",
        )
    download.assert_awaited_once_with(attachment.url)
    assert pictures.failures[0].reason == reason
    assert f"reason={reason}" in caplog.text
    assert "secret" not in caplog.text
    assert "discordapp" not in caplog.text


async def test_file_too_large_does_not_use_proxy_or_spend_quota(monkeypatch):
    attachment = _attachment(b"", size=ai_pictures.MAX_BYTES + 1)
    attachment.proxy_url = PROXY
    download = AsyncMock()
    monkeypatch.setattr(ai_pictures, "_download", download)
    pictures = await _look(_message(attachment))
    assert pictures.failures[0].reason == "too_large"
    download.assert_not_awaited()
    assert limits.take_pictures(1, 2, 99) == limits.PICTURES_PER_MEMBER


async def test_mixed_results_count_only_opened_sources_in_original_order(monkeypatch):
    monkeypatch.setattr(ai_pictures, "MAX_PIXELS", 500)
    pictures = await _look(
        _message(
            _attachment(_file(size=(30, 30))),
            _attachment(_file(size=(12, 12))),
            _attachment(b"broken"),
            _attachment(_file(size=(12, 12))),
        )
    )
    assert [o.reason for o in pictures.outcomes] == [
        "dimensions",
        "ok",
        "invalid",
        "request_limit",
    ]
    assert pictures.images[0].label == "Picture 2"
    assert "1 of the 4" in pictures.note
    assert "40 million pixels" in pictures.note
    assert limits.take_pictures(1, 2, 99) == limits.PICTURES_PER_MEMBER - 1


async def test_only_requested_avatars_not_the_picture_in_a_reply(monkeypatch):
    first = "https://cdn.discordapp.com/guilds/1/users/2/avatars/abc.png"
    second = "https://cdn.discordapp.com/embed/avatars/0.png"
    download = AsyncMock(return_value=_file(size=(10, 10)))
    monkeypatch.setattr(ai_pictures, "_download", download)
    earlier = _attachment()
    msg = _message(reply=_message(earlier))
    assert not ai_pictures.direct_in(msg)
    pictures = await ai_pictures.look(
        msg,
        allowed=True,
        guild_id=1,
        user_id=2,
        avatar_urls=(first, second, "https://example.org/a.png"),
        include_reply=False,
    )
    assert download.await_args_list == [call(first), call(second)]
    assert [i.label for i in pictures.images] == ["Avatar 1", "Avatar 2"]
    assert pictures.failures[0].reason == "unavailable"
    earlier.read.assert_not_awaited()


async def test_quota_results_identify_which_limit_stopped_download(monkeypatch):
    monkeypatch.setattr(limits, "PICTURES_PER_SERVER", 1)
    monkeypatch.setattr(limits, "PICTURES_PER_MEMBER", 1)
    attachment = _attachment(_file(size=(16, 16)))
    disabled = await _look(_message(attachment), allowed=False)
    assert disabled.failures[0].reason == "disabled"
    first = await _look(_message(attachment, attachment))
    assert first.failures[0].reason == "member_limit"
    second = await _look(_message(attachment), user=3)
    assert second.failures[0].reason == "server_limit"
    attachment.read.assert_awaited_once()


async def test_inflight_reservation_blocks_competitors_and_cancellation_refunds(
    monkeypatch,
):
    monkeypatch.setattr(limits, "PICTURES_PER_MEMBER", 1)
    started = asyncio.Event()

    async def stalled():
        started.set()
        await asyncio.Event().wait()

    attachment = _attachment(b"")
    attachment.read = stalled
    task = asyncio.create_task(_look(_message(attachment)))
    await asyncio.wait_for(started.wait(), 2)
    assert (await _look(_message(attachment))).failures[0].reason == "member_limit"
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert limits.take_pictures(1, 2, 1) == 1
