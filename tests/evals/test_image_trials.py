"""Offline-only checks. No provider, production account or database."""

from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from core.runtime.ai.image_contracts import GeneratedImage, ImageProfile, ImageResult
from core.runtime.ai.image_gateway import ImageGateway
from tests.evals.image_trials import CASES, Approval, preflight, run_approved


def test_preflight():
    assert len(CASES) == 13
    for name, case in CASES.items():
        if case.hold:
            with pytest.raises(ValueError, match="Clarify|classification"):
                preflight(name)
        else:
            assert len(set(preflight(name).prompts)) == 3
    quick = preflight()
    assert quick.images == 6
    assert quick.tenths == 3456
    assert quick.max_nanodollars == 3801600
    assert quick.side == 1024
    assert quick.steps == 4
    quality = preflight(profile=ImageProfile.QUALITY)
    assert quality.tenths == 6252
    assert quality.steps is None
    assert quality.prompts == quick.prompts
    with pytest.raises(ValueError, match="rounds"):
        preflight(rounds=1)


@pytest.fixture
def pilot(monkeypatch):
    monkeypatch.setenv("AI_IMAGE_GENERATION_TEST_GUILD_ID", "45")
    monkeypatch.setenv("AI_IMAGE_MEMBER_DAILY_IMAGES", "10")
    monkeypatch.setattr(
        "utils.db.ai_image_usage.manual_batch_denial", AsyncMock(return_value=None)
    )
    trial = preflight()
    gateway = ImageGateway()
    fake = GeneratedImage(b"private", "image/png", trial.model)
    gateway.execute = AsyncMock(return_value=ImageResult("success", fake, 300))
    return gateway, Approval(trial, 45, 93, 12, 6, 3456, 3801600, 12, 3456)


async def test_blind_labels_and_reserved_ids(pilot):
    gateway, approval = pilot
    images, keys = await run_approved(gateway, approval)
    assert len({i.label for i in images}) == 6
    assert [i.label for i in images] == [k.label for k in keys]
    assert "private" not in repr(images)
    assert sorted(k.variant for k in keys) == list("AABBCC")
    requests = [call.args[0] for call in gateway.execute.await_args_list]
    assert [r.request_id for r in requests] == list(range(1201, 1207))
    assert all(r.guild_id == 45 and r.user_id == 93 for r in requests)
    assert [r.prompt for r in requests] == [
        approval.pilot.prompts[i] for i in (0, 1, 2, 0, 2, 1)
    ]


@pytest.mark.parametrize(
    "changes",
    [
        {"guild_id": 46},
        {"actor_id": 0},
        {"campaign": 0},
        {"max_images": 5},
        {"free_tenths": 3455},
        {"max_moderation_checks": 11},
        {"max_tenths": 3455},
        {"max_nanodollars": 3801599},
        {"max_tenths": float("nan")},
        {"pilot": replace(preflight(), prompts=("changed",))},
    ],
)
async def test_reject_unapproved(pilot, changes):
    gateway, approval = pilot
    with pytest.raises(ValueError, match="Pilot|Confirm"):
        await run_approved(gateway, replace(approval, **changes))
    gateway.execute.assert_not_awaited()


async def test_no_paid_exception_or_quota_increase(pilot, monkeypatch):
    gateway, approval = pilot
    monkeypatch.setenv("AI_IMAGE_MEMBER_DAILY_IMAGES", "5")
    with pytest.raises(ValueError, match="quota"):
        await run_approved(gateway, approval)
    gateway._make_believe = AsyncMock()
    with pytest.raises(ValueError, match="strict"):
        await run_approved(gateway, approval)
    gateway.execute.assert_not_awaited()


@pytest.mark.parametrize(
    "status", ["blocked", "unavailable", "duplicate", "member_limit"]
)
async def test_first_failure_stops_rewrites(pilot, status):
    gateway, approval = pilot
    gateway.execute.return_value = ImageResult(status)
    with pytest.raises(RuntimeError, match=status):
        await run_approved(gateway, approval)
    gateway.execute.assert_awaited_once()


async def test_remaining_quota_before_first_call(pilot, monkeypatch):
    gateway, approval = pilot
    check = AsyncMock(return_value="member_limit")
    monkeypatch.setattr("utils.db.ai_image_usage.manual_batch_denial", check)
    with pytest.raises(ValueError, match="member_limit"):
        await run_approved(gateway, approval)
    assert check.await_args.kwargs["jobs"] == 6
    assert check.await_args.kwargs["cost"] == 3456
    gateway.execute.assert_not_awaited()
