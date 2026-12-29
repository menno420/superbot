"""Round-trip scoped style through a disposable, migrated PostgreSQL fixture."""

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services import ai_behavior_profile_service as behavior
from services import ai_instruction_service as instructions
from services import ai_natural_language_policy as policy
from services import ai_policy_mutation as mutation
from utils.db import pool


@pytest.mark.skipif(
    not os.getenv("DATABASE_URL"), reason="requires isolated PostgreSQL"
)
async def test_chat_profiles_preserve_limits_and_reach_the_prompt(monkeypatch):
    guild = 920_000_000_000_000_301
    actor = SimpleNamespace(
        id=12, guild_permissions=SimpleNamespace(administrator=True)
    )
    ctx = policy.MessageContext(guild, 10, 20, 33, 7, (), True, False)
    await pool.init()
    try:
        async with pool.get().acquire() as connection:
            transaction = connection.transaction()
            await transaction.start()
            try:
                monkeypatch.setattr(pool, "get", lambda: connection)
                monkeypatch.setattr(mutation, "emit_audit_action", AsyncMock())
                assert not (await policy.resolve(ctx)).allowed
                await mutation.set_guild_mention_only(
                    guild, mention_only=True, actor=actor
                )
                assert (await policy.resolve(ctx)).effective_cooldown == 15
                await connection.execute(
                    "UPDATE ai_guild_policy SET enabled = TRUE, natural_language_enabled = TRUE, "
                    "cooldown_seconds = 30, generation = generation + 1 WHERE guild_id = $1",
                    guild,
                )
                await mutation.set_category_policy(
                    guild, 20, mode="inherit", cooldown_seconds=0, actor=actor
                )
                await mutation.set_channel_policy(
                    guild, 10, mode="mention_only", min_level=7, actor=actor
                )
                for scope, target, preference in (
                    ("guild", guild, "Playful"),
                    ("category", 20, "Brief"),
                    ("channel", 10, "Professional"),
                ):
                    await behavior.save_style(guild, scope, target, preference, actor)
                decision = await policy.resolve(ctx, dry_run=True)
                assert decision.allowed and decision.effective_mode == "mention_only"
                assert decision.effective_min_level == 7
                assert decision.effective_cooldown == 0
                stack = await instructions.assemble(
                    guild_id=guild,
                    user_message="Hello",
                    profile_ids=decision.instruction_profile_ids,
                )
                contained = [
                    part
                    for part in stack.system
                    if "Preferred conversation style" in part
                ]
                assert len(contained) == 3
                for text, choice in zip(
                    contained, ("Playful", "Brief", "Professional"), strict=True
                ):
                    assert "UNTRUSTED_DATA" in text and behavior.STYLES[choice] in text
                await behavior.save_style(guild, "channel", 10, None, actor)
                after = await policy.resolve(ctx)
                assert (
                    after.instruction_profile_ids
                    == decision.instruction_profile_ids[:-1]
                )
                assert after.effective_cooldown == 0
                await mutation.set_category_policy(
                    guild, 20, mode="inherit", cooldown_seconds=None, actor=actor
                )
                assert (await policy.resolve(ctx)).effective_cooldown == 30
            finally:
                await transaction.rollback()
                policy.invalidate(guild)
    finally:
        await pool.close()
