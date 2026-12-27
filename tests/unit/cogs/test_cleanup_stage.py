"""Tests for the CleanupStage migration (§3.2).

Covers the stage wrapper contract:
  - delete returns short-circuit + deleted flags
  - no-delete returns empty result
  - underlying remove_unwanted_message routes through moderation_service.auto_delete
    for the three rule paths (command policy, whitelist fallback, prohibited words)
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cogs.cleanup_cog import (
    CLEANUP_STAGE_NAME,
    CLEANUP_STAGE_ORDER,
    Cleanup,
    CleanupStage,
)
from core.runtime import message_pipeline
from core.runtime.message_pipeline import MessagePipelineContext
from utils.text_obfuscation import compile_word_pattern


def _make_cog():
    """Construct a Cleanup cog with isolated caches and a stub command pattern."""
    cog = Cleanup(bot=MagicMock(get_prefix=AsyncMock(return_value="!")))
    # Fresh per-test caches — avoid cross-test bleed. No banned words.
    cog._word_cache = {99: []}
    cog._pattern_cache = {99: []}
    cog._strict_cache = {99: False}
    return cog


def _make_message(
    *, content: str, guild_id: int = 99, channel_id: int = 1, author_id: int = 42
):
    msg = MagicMock()
    msg.content = content
    msg.id = 555
    msg.guild = MagicMock()
    msg.guild.id = guild_id
    msg.guild.name = "test-guild"
    msg.channel = MagicMock()
    msg.channel.id = channel_id
    msg.channel.send = AsyncMock()
    msg.author = MagicMock()
    msg.author.id = author_id
    msg.author.bot = False
    msg.author.mention = f"<@{author_id}>"
    return msg


class TestStageContract:
    def test_metadata(self):
        cog = _make_cog()
        stage = CleanupStage(cog)
        assert stage.name == CLEANUP_STAGE_NAME == "cleanup"
        assert stage.order == CLEANUP_STAGE_ORDER == 10

    @pytest.mark.asyncio
    async def test_delete_short_circuits(self):
        cog = _make_cog()
        cog.remove_unwanted_message = AsyncMock(return_value=True)
        stage = CleanupStage(cog)
        ctx = MessagePipelineContext(bot=MagicMock(), message=MagicMock())
        result = await stage.process(ctx)
        assert result.deleted is True
        assert result.short_circuit is True
        assert result.moderation_action is None

    @pytest.mark.asyncio
    async def test_no_delete_passes_through(self):
        cog = _make_cog()
        cog.remove_unwanted_message = AsyncMock(return_value=False)
        stage = CleanupStage(cog)
        ctx = MessagePipelineContext(bot=MagicMock(), message=MagicMock())
        result = await stage.process(ctx)
        assert result.deleted is False
        assert result.short_circuit is False


class TestRemoveUnwantedMessageRoutesToModerationService:
    @pytest.mark.asyncio
    async def test_prohibited_word_routes_through_auto_delete(self):
        cog = _make_cog()
        import re

        cog._pattern_cache[99] = [re.compile(r"\bbadword\b", re.IGNORECASE)]
        msg = _make_message(content="this has a badword in it")

        with patch(
            "cogs.cleanup_cog.moderation_service.auto_delete",
            new_callable=AsyncMock,
        ) as auto_delete:
            handled = await cog.remove_unwanted_message(msg)

        assert handled is True
        auto_delete.assert_awaited_once()
        assert auto_delete.call_args.args == (msg,)
        assert auto_delete.call_args.kwargs["rule"] == "cleanup.prohibited_words"

    @pytest.mark.asyncio
    async def test_blocked_command_routes_through_auto_delete(self):
        cog = _make_cog()
        msg = _make_message(content="!banned_cmd")

        # Stub governance to disallow the command and request a delete.
        fake_policy = SimpleNamespace(
            allowed=False,
            feedback="",
            cleanup=SimpleNamespace(
                delete_message=True,
                delete_after_seconds=5,
            ),
        )

        with (
            patch(
                "cogs.cleanup_cog.governance_service.resolve_command_policy",
                new_callable=AsyncMock,
                return_value=fake_policy,
            ),
            patch(
                "cogs.cleanup_cog.moderation_service.auto_delete",
                new_callable=AsyncMock,
            ) as auto_delete,
        ):
            handled = await cog.remove_unwanted_message(msg)

        assert handled is True
        auto_delete.assert_awaited_once()
        assert auto_delete.call_args.kwargs["rule"] == "cleanup.command_policy"
        assert "banned_cmd" in auto_delete.call_args.kwargs["reason"]

    @pytest.mark.asyncio
    async def test_a_blocked_command_is_left_to_the_command_gates(self):
        """Live 2026-12-22 and 2026-12-23: this step answered as well, and told a
        member that staff commands "are disabled in this channel".
        """
        cog = _make_cog()
        msg = _make_message(content="!blackjack")
        policy = SimpleNamespace(
            allowed=False,
            feedback="**Blackjack** commands are disabled in this channel.",
            cleanup=SimpleNamespace(delete_message=True, delete_after_seconds=5),
        )
        with (
            patch(
                "cogs.cleanup_cog.governance_service.resolve_command_policy",
                AsyncMock(return_value=policy),
            ),
            patch(
                "cogs.cleanup_cog.moderation_service.auto_delete",
                AsyncMock(),
            ) as auto_delete,
        ):
            assert await cog.remove_unwanted_message(msg) is True

        auto_delete.assert_awaited_once()
        msg.channel.send.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_command_access_blocked_deletes_with_notice(self):
        """Toggle ON + Command Access denies (channel not allowed) → delete
        on sight, without consulting the governance path."""
        from core.runtime.command_access import DecisionReason

        cog = _make_cog()
        msg = _make_message(content="!blackjack")
        snapshot = SimpleNamespace(delete_blocked_commands=True)
        decision = SimpleNamespace(
            allowed=False,
            reason=DecisionReason.CHANNEL_NOT_ALLOWED,
            feedback="Commands aren't enabled in this channel.",
        )

        with (
            patch(
                "utils.guild_config_accessors.get_command_access_policy",
                new_callable=AsyncMock,
                return_value=snapshot,
            ),
            patch(
                "core.runtime.command_access.resolve_command_access",
                new_callable=AsyncMock,
                return_value=decision,
            ),
            patch(
                "cogs.cleanup_cog.governance_service.resolve_command_policy",
                new_callable=AsyncMock,
            ) as governance,
            patch(
                "cogs.cleanup_cog.moderation_service.auto_delete",
                new_callable=AsyncMock,
            ) as auto_delete,
        ):
            handled = await cog.remove_unwanted_message(msg)

        assert handled is True
        auto_delete.assert_awaited_once()
        assert auto_delete.call_args.kwargs["rule"] == "cleanup.command_access"
        # The command gate tells the member why; this step stays quiet.
        msg.channel.send.assert_not_awaited()
        governance.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_command_access_toggle_off_falls_through(self):
        """Toggle OFF → the delete-blocked check is skipped entirely and the
        normal governance path runs (here it allows, so nothing is deleted)."""
        cog = _make_cog()
        msg = _make_message(content="!blackjack")
        snapshot = SimpleNamespace(delete_blocked_commands=False)
        allowed_policy = SimpleNamespace(
            allowed=True,
            feedback="",
            cleanup=SimpleNamespace(delete_message=False, delete_after_seconds=0),
        )

        with (
            patch(
                "utils.guild_config_accessors.get_command_access_policy",
                new_callable=AsyncMock,
                return_value=snapshot,
            ),
            patch(
                "core.runtime.command_access.resolve_command_access",
                new_callable=AsyncMock,
            ) as resolve_access,
            patch(
                "cogs.cleanup_cog.governance_service.resolve_command_policy",
                new_callable=AsyncMock,
                return_value=allowed_policy,
            ),
            patch(
                "cogs.cleanup_cog.moderation_service.auto_delete",
                new_callable=AsyncMock,
            ) as auto_delete,
        ):
            handled = await cog.remove_unwanted_message(msg)

        assert handled is False
        auto_delete.assert_not_awaited()
        resolve_access.assert_not_awaited()  # short-circuited before resolving

    @pytest.mark.asyncio
    async def test_command_access_allowed_does_not_delete(self):
        """Toggle ON but Command Access ALLOWS the command → no delete-on-sight;
        falls through to the governance path."""
        cog = _make_cog()
        msg = _make_message(content="!blackjack")
        snapshot = SimpleNamespace(delete_blocked_commands=True)
        decision = SimpleNamespace(allowed=True, reason=None, feedback=None)
        allowed_policy = SimpleNamespace(
            allowed=True,
            feedback="",
            cleanup=SimpleNamespace(delete_message=False, delete_after_seconds=0),
        )

        with (
            patch(
                "utils.guild_config_accessors.get_command_access_policy",
                new_callable=AsyncMock,
                return_value=snapshot,
            ),
            patch(
                "core.runtime.command_access.resolve_command_access",
                new_callable=AsyncMock,
                return_value=decision,
            ),
            patch(
                "cogs.cleanup_cog.governance_service.resolve_command_policy",
                new_callable=AsyncMock,
                return_value=allowed_policy,
            ),
            patch(
                "cogs.cleanup_cog.moderation_service.auto_delete",
                new_callable=AsyncMock,
            ) as auto_delete,
        ):
            handled = await cog.remove_unwanted_message(msg)

        assert handled is False
        auto_delete.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_command_access_other_denial_reason_does_not_delete(self):
        """A non-channel denial (e.g. lifecycle/DM) must NOT trigger
        delete-on-sight even with the toggle on."""
        from core.runtime.command_access import DecisionReason

        cog = _make_cog()
        msg = _make_message(content="!blackjack")
        snapshot = SimpleNamespace(delete_blocked_commands=True)
        decision = SimpleNamespace(
            allowed=False,
            reason=DecisionReason.LIFECYCLE_DRAINING,
            feedback=None,
        )
        allowed_policy = SimpleNamespace(
            allowed=True,
            feedback="",
            cleanup=SimpleNamespace(delete_message=False, delete_after_seconds=0),
        )

        with (
            patch(
                "utils.guild_config_accessors.get_command_access_policy",
                new_callable=AsyncMock,
                return_value=snapshot,
            ),
            patch(
                "core.runtime.command_access.resolve_command_access",
                new_callable=AsyncMock,
                return_value=decision,
            ),
            patch(
                "cogs.cleanup_cog.governance_service.resolve_command_policy",
                new_callable=AsyncMock,
                return_value=allowed_policy,
            ),
            patch(
                "cogs.cleanup_cog.moderation_service.auto_delete",
                new_callable=AsyncMock,
            ) as auto_delete,
        ):
            handled = await cog.remove_unwanted_message(msg)

        assert handled is False
        auto_delete.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_unresolvable_command_message_is_not_deleted(self):
        """When command_pattern matches but the governance path is skipped
        (guild None or command_name None) we can't make a policy decision, so
        nothing is auto-deleted.  The old hardcoded channel-whitelist branch
        that used to delete here was removed — exemption is now an explicit
        ``Off`` cleanup policy.
        """
        cog = _make_cog()
        msg = _make_message(content="!hello")
        msg.guild = None  # forces the if-guild-and-command-name fallthrough

        with patch(
            "cogs.cleanup_cog.moderation_service.auto_delete",
            new_callable=AsyncMock,
        ) as auto_delete:
            handled = await cog.remove_unwanted_message(msg)

        assert handled is False
        auto_delete.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_clean_message_returns_false_no_delete(self):
        cog = _make_cog()
        cog._pattern_cache[99] = []  # no prohibited words
        msg = _make_message(content="just chatting")

        with patch(
            "cogs.cleanup_cog.moderation_service.auto_delete",
            new_callable=AsyncMock,
        ) as auto_delete:
            handled = await cog.remove_unwanted_message(msg)

        assert handled is False
        auto_delete.assert_not_awaited()


class TestAntiEvasionStrictMode:
    """Opt-in obfuscation-resistant matching (migration 097)."""

    @staticmethod
    def _armed_cog(strict: bool):
        import re

        cog = _make_cog()
        cog._pattern_cache[99] = [re.compile(r"\bbadword\b", re.IGNORECASE)]
        cog._word_cache[99] = ["badword"]
        cog._strict_cache[99] = strict
        return cog

    @pytest.mark.asyncio
    async def test_strict_off_ignores_obfuscated_word(self):
        """Default OFF → an obfuscated banned word is NOT caught (byte-identical
        to the old behaviour: the exact pass alone runs)."""
        cog = self._armed_cog(strict=False)
        msg = _make_message(content="b a d w o r d")  # spaced evasion

        with patch(
            "cogs.cleanup_cog.moderation_service.auto_delete",
            new_callable=AsyncMock,
        ) as auto_delete:
            handled = await cog.remove_unwanted_message(msg)

        assert handled is False
        auto_delete.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_strict_on_catches_invisible_insertion(self):
        """ON → a word broken up by zero-width characters is deleted, routed
        through the same audited prohibited-words seam."""
        cog = self._armed_cog(strict=True)
        msg = _make_message(content="​".join("badword"))  # b<zwsp>a<zwsp>d…

        with patch(
            "cogs.cleanup_cog.moderation_service.auto_delete",
            new_callable=AsyncMock,
        ) as auto_delete:
            handled = await cog.remove_unwanted_message(msg)

        assert handled is True
        auto_delete.assert_awaited_once()
        assert auto_delete.call_args.kwargs["rule"] == "cleanup.prohibited_words"

    @pytest.mark.asyncio
    async def test_strict_on_still_ignores_clean_message(self):
        """ON must not turn into a false-positive machine on ordinary text."""
        cog = self._armed_cog(strict=True)
        msg = _make_message(content="just chatting nicely")

        with patch(
            "cogs.cleanup_cog.moderation_service.auto_delete",
            new_callable=AsyncMock,
        ) as auto_delete:
            handled = await cog.remove_unwanted_message(msg)

        assert handled is False
        auto_delete.assert_not_awaited()


async def _edit(cog, payload) -> None:
    """An edit as the bot gets it: through the message pipeline."""
    before = message_pipeline.stages_snapshot()
    message_pipeline.clear()
    try:
        message_pipeline.register(CleanupStage(cog))
        await message_pipeline.dispatch_edit(MagicMock(), payload)
    finally:
        message_pipeline.clear()
        for stage in before:
            message_pipeline.register(stage)


class TestEditedMessagesAreRechecked:
    """A banned word edited into an existing message must be removed too."""

    def _payload(self, *, before: str | None, after: str, bot: bool = False):
        after_msg = _make_message(content=after)
        after_msg.author.bot = bot
        cached = _make_message(content=before) if before is not None else None
        return SimpleNamespace(guild_id=99, message=after_msg, cached_message=cached)

    @pytest.mark.asyncio
    async def test_edit_into_banned_word_is_deleted(self):
        cog = _make_cog()
        cog._check_prohibited = AsyncMock(return_value=True)
        payload = self._payload(before="Tiktik", after="Tiktok")
        await _edit(cog, payload)
        cog._check_prohibited.assert_awaited_once_with(payload.message)

    @pytest.mark.asyncio
    async def test_uncached_edit_is_still_checked(self):
        cog = _make_cog()
        cog._check_prohibited = AsyncMock(return_value=False)
        payload = self._payload(before=None, after="Tiktok")
        await _edit(cog, payload)
        cog._check_prohibited.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_unchanged_content_and_bots_are_skipped(self):
        cog = _make_cog()
        cog._check_prohibited = AsyncMock()
        await _edit(cog, self._payload(before="same", after="same"))
        await _edit(cog, self._payload(before="a", after="b", bot=True))
        cog._check_prohibited.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_edit_flow_deletes_plural_end_to_end(self):
        cog = _make_cog()
        cog._word_cache[99] = ["tiktok"]
        cog._pattern_cache[99] = [compile_word_pattern("tiktok")]
        cog._strict_cache[99] = False
        payload = self._payload(before="clean", after="Tiktoks")
        with patch(
            "cogs.cleanup_cog.moderation_service.auto_delete",
            new_callable=AsyncMock,
        ) as auto_delete:
            await _edit(cog, payload)
        auto_delete.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_edited_command_keeps_create_path_exemption(self):
        """An administrator's ``!word add``, and nobody else's."""
        for admin in (True, False):
            cog = _make_cog()
            cog.bot.get_command.return_value.name = "word"
            cog._pattern_cache[99] = [compile_word_pattern("tiktok")]
            payload = self._payload(before="!word add tiktok", after="!word add tiktok ")
            payload.message.author.guild_permissions.administrator = admin
            with patch(
                "cogs.cleanup_cog.moderation_service.auto_delete", AsyncMock()
            ) as auto_delete:
                await _edit(cog, payload)
            assert auto_delete.await_count == int(not admin)
