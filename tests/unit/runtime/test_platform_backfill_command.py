"""Tests for ``!platform backfill`` — the legacy-pointer → binding migration command.

Wires the already-built, tested ``services.binding_backfill`` (dry_run /
apply_backfill) to an admin-gated command so the migration can be completed in
production (P0-3 convergence plan §8). These tests cover the dry-run default, the
explicit ``apply`` path (including the advisory-lock-held case), and the two
embed builders.
"""

from __future__ import annotations

import dataclasses
import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cogs.diagnostic._platform_embeds import (
    build_backfill_apply_embed,
    build_backfill_dryrun_embed,
)
from services import binding_backfill
from services.binding_backfill import (
    ApplyResult,
    CandidateResult,
    DryRunSummary,
    WriteResult,
)
from tests.support.private_reports import opened_report

_NOW = datetime.datetime(2026, 6, 14, tzinfo=datetime.timezone.utc)


def _make_ctx() -> MagicMock:
    ctx = MagicMock()
    ctx.send = AsyncMock()
    ctx.guild = MagicMock()
    ctx.author.id = 4242
    return ctx


def _make_cog():
    from cogs.diagnostic_cog import DiagnosticCog

    return DiagnosticCog(bot=MagicMock())


def _candidate(classification: str) -> CandidateResult:
    return CandidateResult(
        legacy_key="xp_announce_channel",
        subsystem="xp",
        binding_name="announce_channel",
        kind="channel",
        legacy_target_id=111,
        legacy_raw="111",
        binding_target_id=None,
        binding_status=None,
        classification=classification,
        reason="legacy present, no binding",
    )


def _dryrun(*, writable: int = 1) -> DryRunSummary:
    return DryRunSummary(
        guild_id=1,
        started_at=_NOW,
        completed_at=_NOW,
        summary_version=1,
        candidates=(_candidate("candidate_valid"),) if writable else (),
        counts={"candidate_valid": writable} if writable else {"both_absent": 1},
    )


def _apply(*, failed: bool = False) -> ApplyResult:
    writes = (
        WriteResult(
            legacy_key="xp_announce_channel",
            subsystem="xp",
            binding_name="announce_channel",
            target_id=111,
            write_status="failed" if failed else "written",
            classification="candidate_valid",
            mutation_id="" if failed else "mut-1",
            error="boom" if failed else None,
        ),
    )
    return ApplyResult(
        guild_id=1,
        started_at=_NOW,
        completed_at=_NOW,
        actor_id=4242,
        summary_version=1,
        pre_counts={"candidate_valid": 1},
        post_counts={"match": 1},
        writes=writes,
        write_status_counts={"failed": 1} if failed else {"written": 1},
        error="boom" if failed else None,
    )


# --- command: dry-run default ----------------------------------------------


@pytest.mark.usefixtures("hidden_menus")
@pytest.mark.asyncio
async def test_backfill_default_is_dry_run():
    cog, ctx = _make_cog(), _make_ctx()
    with (
        patch.object(
            binding_backfill,
            "dry_run",
            AsyncMock(return_value=_dryrun()),
        ) as dr,
        patch.object(binding_backfill, "apply_backfill", AsyncMock()) as ap,
    ):
        await cog.platform_backfill.callback(cog, ctx, "")
    dr.assert_awaited_once()
    ap.assert_not_awaited()  # default must never mutate
    embed = await opened_report(ctx)
    assert "dry run" in (embed.title or "").lower()


# --- command: apply --------------------------------------------------------


@pytest.mark.usefixtures("hidden_menus")
@pytest.mark.asyncio
async def test_backfill_apply_writes_with_actor_id():
    cog, ctx = _make_cog(), _make_ctx()
    with patch.object(
        binding_backfill,
        "apply_backfill",
        AsyncMock(return_value=_apply()),
    ) as ap:
        await cog.platform_backfill.callback(cog, ctx, "apply")
    ap.assert_awaited_once()
    assert ap.call_args.kwargs["actor_id"] == 4242
    embed = await opened_report(ctx)
    assert "applied" in (embed.title or "").lower()


@pytest.mark.asyncio
async def test_backfill_apply_reports_lock_held():
    cog, ctx = _make_cog(), _make_ctx()
    with patch.object(
        binding_backfill,
        "apply_backfill",
        AsyncMock(side_effect=binding_backfill.BackfillLockHeldError("held")),
    ):
        await cog.platform_backfill.callback(cog, ctx, "apply")
    sent = ctx.send.call_args.args[0] if ctx.send.call_args.args else ""
    assert "already running" in sent.lower()


# --- command: all servers --------------------------------------------------


def _all_ctx() -> MagicMock:
    ctx = _make_ctx()
    ctx.author.send = AsyncMock()
    ctx.bot.guilds = [MagicMock(id=n, unavailable=n == 3) for n in (1, 2, 3)]
    for guild, name in zip(ctx.bot.guilds, ("Alpha", "Beta", "Gamma"), strict=True):
        guild.name = name
    return ctx


@pytest.mark.asyncio
async def test_all_servers_is_owner_only():
    cog, ctx = _make_cog(), _all_ctx()
    with (
        patch("config.is_platform_owner", return_value=False),
        patch.object(binding_backfill, "dry_run", AsyncMock()) as dr,
        patch.object(binding_backfill, "apply_backfill", AsyncMock()) as ap,
    ):
        await cog.platform_backfill.callback(cog, ctx, "apply", "all")
    dr.assert_not_awaited()
    ap.assert_not_awaited()
    ctx.author.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_all_servers_preview_changes_nothing_and_names_servers_only_in_dm():
    cog, ctx = _make_cog(), _all_ctx()
    # Beta fails; the others are still reported.
    with (
        patch("config.is_platform_owner", return_value=True),
        patch.object(
            binding_backfill,
            "dry_run",
            AsyncMock(side_effect=[_dryrun(), RuntimeError("db")]),
        ),
        patch.object(binding_backfill, "apply_backfill", AsyncMock()) as ap,
    ):
        await cog.platform_backfill.callback(cog, ctx, "all")
    ap.assert_not_awaited()
    dm = ctx.author.send.await_args.args[0]
    assert "**Alpha** · `xp.announce_channel`: ready to move" in dm
    assert "**Beta**: failed" in dm
    assert "**Gamma**: not reachable" in dm
    assert "Alpha" not in ctx.send.await_args.args[0]


@pytest.mark.asyncio
async def test_all_servers_apply_writes_only_where_needed():
    cog, ctx = _make_cog(), _all_ctx()
    with (
        patch("config.is_platform_owner", return_value=True),
        patch.object(
            binding_backfill,
            "dry_run",
            AsyncMock(side_effect=[_dryrun(), _dryrun(writable=0)]),
        ),
        patch.object(
            binding_backfill,
            "apply_backfill",
            AsyncMock(return_value=_apply()),
        ) as ap,
    ):
        await cog.platform_backfill.callback(cog, ctx, "apply", "all")
    ap.assert_awaited_once_with(ctx.bot.guilds[0], actor_id=4242)
    assert "**1** setting(s) moved" in ctx.author.send.await_args.args[0]
    assert "setting(s) moved" not in ctx.send.await_args.args[0]
    assert "announce_channel`: moved" in ctx.author.send.await_args.args[0]


@pytest.mark.asyncio
async def test_all_servers_apply_says_why_a_move_failed():
    cog, ctx = _make_cog(), _all_ctx()
    ctx.bot.guilds = ctx.bot.guilds[:1]
    crashed = dataclasses.replace(
        _apply(failed=True),
        writes=(),
        error="SomeError: refused",
    )
    with (
        patch("config.is_platform_owner", return_value=True),
        patch.object(binding_backfill, "dry_run", AsyncMock(return_value=_dryrun())),
        patch.object(
            binding_backfill,
            "apply_backfill",
            AsyncMock(return_value=crashed),
        ),
    ):
        await cog.platform_backfill.callback(cog, ctx, "apply", "all")
    assert "not moved (SomeError: refused)" in ctx.author.send.await_args.args[0]


# --- embed builders --------------------------------------------------------


def test_dryrun_embed_flags_writable_candidates():
    embed = build_backfill_dryrun_embed(_dryrun(writable=2))
    assert "2" in (embed.description or "")
    assert "apply" in (embed.footer.text or "").lower()


def test_dryrun_embed_nothing_to_do():
    embed = build_backfill_dryrun_embed(_dryrun(writable=0))
    assert "nothing to migrate" in (embed.description or "").lower()


def test_apply_embed_success_vs_failure():
    ok = build_backfill_apply_embed(_apply(failed=False))
    assert "applied" in (ok.title or "").lower()
    bad = build_backfill_apply_embed(_apply(failed=True))
    assert "failed" in (bad.title or "").lower()
    # the per-write error is surfaced
    assert any("boom" in (f.value or "") for f in bad.fields)
