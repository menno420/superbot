"""Unit tests for the image-moderation stage orchestration."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import moderation_service

from cogs.image_moderation import listener
from core.runtime.ai.providers.base import ProviderUnavailableError
from services.image_moderation_config import ImageModerationPolicy


@pytest.fixture(autouse=True)
def _no_choices(monkeypatch):
    """No channel has a choice of its own."""
    monkeypatch.setattr(
        "services.command_routing.get_filter_rules", AsyncMock(return_value={})
    )


def _attachment(url="http://cdn/x.png"):
    att = MagicMock()
    att.url = url
    att.content_type = "image/png"
    att.filename = "x.png"
    return att


def _message(*, with_image=True):
    msg = MagicMock()
    msg.id = 555
    msg.guild = MagicMock(id=1)
    msg.channel = MagicMock(id=100, send=AsyncMock())
    msg.author = MagicMock(spec=discord.Member)
    msg.author.id = 200
    msg.author.roles = []
    msg.attachments = [_attachment()] if with_image else []
    return msg


def _enabled_policy(**overrides):
    base = dict(enabled=True, sexual_enabled=True, threshold_percent=80)
    base.update(overrides)
    return ImageModerationPolicy(**base)


@pytest.mark.asyncio
async def test_disabled_policy_is_a_noop(monkeypatch):
    monkeypatch.setattr(
        listener.image_moderation_config,
        "load_policy",
        AsyncMock(return_value=ImageModerationPolicy(enabled=False)),
    )
    classifier = AsyncMock()
    result = await listener.process_message(
        MagicMock(), _message(), classifier=classifier
    )
    assert result.deleted is False and result.short_circuit is False
    classifier.assert_not_awaited()  # never scanned when disabled


@pytest.mark.asyncio
async def test_no_image_attachment_is_a_noop(monkeypatch):
    monkeypatch.setattr(
        listener.image_moderation_config,
        "load_policy",
        AsyncMock(return_value=_enabled_policy()),
    )
    classifier = AsyncMock()
    result = await listener.process_message(
        MagicMock(), _message(with_image=False), classifier=classifier
    )
    assert result.deleted is False
    classifier.assert_not_awaited()  # no image → no external call


@pytest.mark.asyncio
async def test_exempt_channel_skips_before_any_api_call(monkeypatch):
    monkeypatch.setattr(
        listener.image_moderation_config,
        "load_policy",
        AsyncMock(return_value=_enabled_policy(exempt_channel_ids=frozenset({100}))),
    )
    classifier = AsyncMock()
    result = await listener.process_message(
        MagicMock(), _message(), classifier=classifier
    )
    assert result.deleted is False
    classifier.assert_not_awaited()  # exemption short-circuits before scanning


@pytest.mark.asyncio
async def test_provider_unavailable_fails_open(monkeypatch):
    monkeypatch.setattr(
        listener.image_moderation_config,
        "load_policy",
        AsyncMock(return_value=_enabled_policy()),
    )
    classifier = AsyncMock(side_effect=ProviderUnavailableError("no key"))
    result = await listener.process_message(
        MagicMock(), _message(), classifier=classifier
    )
    assert result.deleted is False and result.short_circuit is False


@pytest.mark.asyncio
async def test_classify_error_fails_open(monkeypatch):
    monkeypatch.setattr(
        listener.image_moderation_config,
        "load_policy",
        AsyncMock(return_value=_enabled_policy()),
    )
    classifier = AsyncMock(side_effect=RuntimeError("network"))
    result = await listener.process_message(
        MagicMock(), _message(), classifier=classifier
    )
    assert result.deleted is False


@pytest.mark.asyncio
async def test_clean_image_is_not_acted_on(monkeypatch):
    monkeypatch.setattr(
        listener.image_moderation_config,
        "load_policy",
        AsyncMock(return_value=_enabled_policy()),
    )
    auto_delete = AsyncMock()
    monkeypatch.setattr(moderation_service, "auto_delete", auto_delete)
    classifier = AsyncMock(return_value={"sexual": 0.10})
    result = await listener.process_message(
        MagicMock(), _message(), classifier=classifier
    )
    assert result.deleted is False
    auto_delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_flagged_image_deletes_warns_and_emits(monkeypatch):
    monkeypatch.setattr(
        listener.image_moderation_config,
        "load_policy",
        AsyncMock(return_value=_enabled_policy()),
    )
    auto_delete = AsyncMock()
    warn = AsyncMock()
    monkeypatch.setattr(moderation_service, "auto_delete", auto_delete)
    monkeypatch.setattr(moderation_service, "warn", warn)

    import core.events

    emit = AsyncMock()
    monkeypatch.setattr(core.events.bus, "emit", emit)

    classifier = AsyncMock(return_value={"sexual": 0.97})
    result = await listener.process_message(
        MagicMock(), _message(), classifier=classifier
    )

    assert result.deleted is True and result.short_circuit is True
    auto_delete.assert_awaited_once()
    assert auto_delete.await_args.kwargs["rule"] == "image_moderation.sexual"
    warn.assert_awaited_once()
    assert warn.await_args.kwargs["actor_id"] is None
    emit.assert_awaited_once()
    assert emit.await_args.args[0] == listener.EVT_IMAGE_MODERATION_FLAGGED
    assert emit.await_args.kwargs["category"] == "sexual"


@pytest.mark.asyncio
async def test_load_policy_fault_fails_open(monkeypatch):
    monkeypatch.setattr(
        listener.image_moderation_config,
        "load_policy",
        AsyncMock(side_effect=RuntimeError("db down")),
    )
    result = await listener.process_message(MagicMock(), _message())
    assert result.deleted is False and result.short_circuit is False


@pytest.mark.asyncio
async def test_dm_message_is_a_noop():
    msg = MagicMock()
    msg.guild = None
    result = await listener.process_message(MagicMock(), msg)
    assert result.deleted is False


# ── pictures in a forward ───────────────────────────────────


def _forward(*names):
    """A forward as discord.py reads it from what Discord sends."""
    files = [
        {
            "id": str(number),
            "filename": name,
            "size": 0,
            "url": f"http://cdn/{name}",
            "proxy_url": f"http://proxy/{name}",
        }
        for number, name in enumerate(names, 1)
    ]
    msg = _message(with_image=False)
    msg.content = ""
    msg.message_snapshots = [
        discord.MessageSnapshot(
            MagicMock(),
            {
                "type": 0, "content": "", "embeds": [], "attachments": files,
                "timestamp": "2026-12-28T12:00:00+00:00", "edited_timestamp": None,
            },
        )
    ]
    return msg


@pytest.fixture
def acted(monkeypatch):
    monkeypatch.setattr(moderation_service, "auto_delete", AsyncMock())
    monkeypatch.setattr(moderation_service, "warn", AsyncMock())
    monkeypatch.setattr(listener, "_emit", AsyncMock())
    return moderation_service.auto_delete


def _use(monkeypatch, policy):
    monkeypatch.setattr(
        listener.image_moderation_config, "load_policy", AsyncMock(return_value=policy)
    )


@pytest.mark.asyncio
async def test_a_flagged_picture_in_a_forward_is_removed(monkeypatch, acted):
    _use(monkeypatch, _enabled_policy())
    seen = []

    async def classify(url):
        seen.append(url)
        return {"sexual": 0.97 if url.endswith("bad.png") else 0.0}

    result = await listener.process_message(
        MagicMock(), _forward("ok.png", "notes.txt", "bad.png"), classifier=classify
    )
    assert result.deleted and result.short_circuit
    assert seen == ["http://cdn/ok.png", "http://cdn/bad.png"]  # never the text file
    assert acted.await_args.kwargs["rule"] == "image_moderation.sexual"


@pytest.mark.asyncio
async def test_a_clean_picture_in_a_forward_stays(monkeypatch, acted):
    _use(monkeypatch, _enabled_policy())
    classifier = AsyncMock(return_value={"sexual": 0.1})
    result = await listener.process_message(MagicMock(), _forward("ok.png"), classifier=classifier)
    assert not result.deleted
    classifier.assert_awaited_once()
    acted.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "why", ["filter off", "channel exempt", "role exempt", "off in this channel", "staff"]
)
async def test_a_forwarded_picture_is_not_sent_out_where_the_filter_is_off(monkeypatch, acted, why):
    policy = _enabled_policy()
    message = _forward("bad.png")
    if why == "filter off":
        policy = _enabled_policy(enabled=False)
    elif why == "channel exempt":
        policy = _enabled_policy(exempt_channel_ids=frozenset({100}))
    elif why == "role exempt":
        policy = _enabled_policy(exempt_role_ids=frozenset({9}))
        message.author.roles = [MagicMock(id=9)]
    elif why == "off in this channel":
        rules = {("channel", 100): {"filter:pictures": False}}
        monkeypatch.setattr(
            "services.command_routing.get_filter_rules", AsyncMock(return_value=rules)
        )
    else:
        monkeypatch.setattr(listener.message_filters, "skips_staff", AsyncMock(return_value=True))
    _use(monkeypatch, policy)
    classifier = AsyncMock(return_value={"sexual": 0.97})
    result = await listener.process_message(MagicMock(), message, classifier=classifier)
    assert not result.deleted
    classifier.assert_not_awaited()


def test_staff_see_which_forwarded_picture_went():
    from services import server_logging

    fields = server_logging.format_message_delete_embed(_forward("bad.png")).fields
    assert "bad.png" in [field.value for field in fields]
