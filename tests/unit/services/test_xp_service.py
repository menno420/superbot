"""Tests for services.xp_service (S4)."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from core.events_catalogue import KNOWN_EVENTS
from services import xp_service
from services.xp_service import EVT_LEVEL_UP, EVT_XP_AWARDED, EVT_XP_RESET

pytestmark = pytest.mark.usefixtures("scorebook", "xp_transaction")


def test_events_are_catalogued():
    assert EVT_XP_AWARDED in KNOWN_EVENTS
    assert EVT_LEVEL_UP in KNOWN_EVENTS
    assert EVT_XP_RESET in KNOWN_EVENTS


@pytest.mark.asyncio
async def test_award_emits_xp_awarded_without_level_up():
    with (
        patch(
            "services.xp_service.db.add_xp",
            new_callable=AsyncMock,
            return_value=(150, 2, False),  # no level change
        ),
        patch(
            "services.xp_service.bus.emit",
            new_callable=AsyncMock,
        ) as emit,
    ):
        result = await xp_service.award(
            guild_id=1,
            user_id=2,
            amount=15,
            source="message",
        )
        assert result.new_xp == 150
        assert result.new_level == 2
        assert result.leveled_up is False
        # Exactly one emit — xp.awarded; no xp.level_up.
        assert emit.await_count == 1
        emit.assert_awaited_with(
            EVT_XP_AWARDED,
            guild_id=1,
            user_id=2,
            delta=15,
            new_xp=150,
            new_level=2,
            source="message",
        )


@pytest.mark.asyncio
async def test_award_emits_level_up_on_boundary():
    with (
        patch(
            "services.xp_service.db.add_xp",
            new_callable=AsyncMock,
            return_value=(200, 3, True),
        ),
        patch(
            "services.xp_service.bus.emit",
            new_callable=AsyncMock,
        ) as emit,
    ):
        result = await xp_service.award(
            guild_id=1,
            user_id=2,
            amount=50,
            source="work:carpenter",
        )
        assert result.leveled_up is True
        # Both events fire, in order (xp.awarded then xp.level_up).
        assert emit.await_count == 2
        assert emit.await_args_list[0].args[0] == EVT_XP_AWARDED
        assert emit.await_args_list[1].args[0] == EVT_LEVEL_UP
        # level_up payload carries the new level + source attribution
        level_up_call = emit.await_args_list[1]
        assert level_up_call.kwargs["new_level"] == 3
        assert level_up_call.kwargs["source"] == "work:carpenter"


@pytest.mark.asyncio
async def test_non_positive_amount_rejected():
    with pytest.raises(ValueError, match="positive"):
        await xp_service.award(guild_id=1, user_id=2, amount=0, source="x")
    with pytest.raises(ValueError, match="positive"):
        await xp_service.award(guild_id=1, user_id=2, amount=-5, source="x")


@pytest.mark.asyncio
async def test_reset_clears_xp_and_emits_event(xp_transaction):
    with (
        patch(
            "services.xp_service.db.clear_xp",
            new_callable=AsyncMock,
        ) as clear_xp,
        patch(
            "services.xp_service.bus.emit",
            new_callable=AsyncMock,
        ) as emit,
        patch(
            "services.xp_service.emit_audit_action",
            new_callable=AsyncMock,
        ),
    ):
        await xp_service.reset(
            guild_id=42,
            user_id=7,
            source="admin:resetxp",
            actor_id=99,
        )

    clear_xp.assert_awaited_once_with(7, 42, conn=xp_transaction)
    emit.assert_awaited_once_with(
        EVT_XP_RESET,
        guild_id=42,
        user_id=7,
        actor_id=99,
        source="admin:resetxp",
    )


@pytest.mark.asyncio
async def test_reset_actor_defaults_to_none():
    """actor_id is optional — non-admin reset paths shouldn't need to lie."""
    with (
        patch("services.xp_service.db.clear_xp", new_callable=AsyncMock),
        patch("services.xp_service.bus.emit", new_callable=AsyncMock) as emit,
        patch("services.xp_service.emit_audit_action", new_callable=AsyncMock),
    ):
        await xp_service.reset(guild_id=1, user_id=2, source="system:purge")

    assert emit.await_args.kwargs["actor_id"] is None


@pytest.mark.asyncio
async def test_reset_emits_audit_action_for_server_logging():
    """An XP wipe must reach the shared ``audit.action_recorded`` stream
    (audit P1-1) so server logging is no longer blind to it.
    """
    with (
        patch("services.xp_service.db.clear_xp", new_callable=AsyncMock),
        patch("services.xp_service.bus.emit", new_callable=AsyncMock),
        patch(
            "services.xp_service.emit_audit_action",
            new_callable=AsyncMock,
        ) as audit,
    ):
        await xp_service.reset(
            guild_id=42,
            user_id=7,
            source="admin:resetxp",
            actor_id=99,
            actor_type="admin",
        )

    audit.assert_awaited_once()
    kwargs = audit.await_args.kwargs
    assert kwargs["subsystem"] == "xp"
    assert kwargs["mutation_type"] == "reset_xp"
    assert kwargs["target"] == "member:7"
    assert kwargs["scope"] == "guild"
    assert kwargs["guild_id"] == 42
    assert kwargs["actor_id"] == 99
    assert kwargs["actor_type"] == "admin"
    assert kwargs["new_value"] is None


@pytest.mark.asyncio
async def test_failed_message_tally_never_announces_a_level(xp_transaction):
    with (
        patch(
            "services.xp_service.db.add_xp", AsyncMock(return_value=(100, 1, True))
        ) as grant,
        patch(
            "utils.db.scores.add", AsyncMock(side_effect=[None, ConnectionError()])
        ) as tally,
        patch("services.xp_service.bus.emit", AsyncMock()) as emit,
    ):
        with pytest.raises(ConnectionError):
            await xp_service.award(1, 2, 1, source="chat", now=10)

    grant.assert_awaited_once_with(
        2, 1, 1, 10, conn=xp_transaction, count_message=True, update_cooldown=True
    )
    assert [call.args[2] for call in tally.await_args_list] == ["xp", "messages"]
    assert all(call.kwargs["conn"] is xp_transaction for call in tally.await_args_list)
    emit.assert_not_awaited()


@pytest.mark.asyncio
async def test_chat_scores_stay_together_over_utc_midnight():
    from datetime import date

    sunday = date(2026, 12, 27)
    with (
        patch("services.xp_service.db.add_xp", AsyncMock(return_value=(1, 0, False))),
        patch("services.score_service.score_day", side_effect=[sunday, date(2026, 12, 28)]),
        patch("utils.db.scores.add", AsyncMock()) as tally,
        patch("services.xp_service.bus.emit", AsyncMock()),
    ):
        await xp_service.award(1, 2, 1, source="chat")
    assert [call.args[5] for call in tally.await_args_list] == [sunday, sunday]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("source", "counts", "touches_clock"),
    [
        ("chat", True, True),
        ("command", False, True),
        ("work:janitor", False, False),
        ("admin:givexp", False, False),
        ("other", False, False),
    ],
)
async def test_award_separates_chat_accounting_from_level_progress(
    xp_transaction, source, counts, touches_clock
):
    with (
        patch("services.xp_service.db.add_xp", AsyncMock(return_value=(9, 0, False))) as add,
        patch("services.xp_service.bus.emit", AsyncMock()),
    ):
        result = await xp_service.award(1, 2, 9, source=source, now=77)
    assert result.new_xp == 9
    add.assert_awaited_once_with(
        2, 1, 9, 77, conn=xp_transaction,
        count_message=counts, update_cooldown=touches_clock,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [(99, 100, 0), (254, 255, 1), (255, 256, 2), (100, 1000, 1)],
)
async def test_award_uses_locked_increment_for_earned_boundary(before, after, expected):
    # The 255→256 case repairs a low stored level without crossing a new tier.
    level = xp_service.db.level_progress(after)[0]
    with (
        patch("services.xp_service.db.add_xp", AsyncMock(return_value=(after, level, True))),
        patch("services.xp_service.db.get_xp", AsyncMock()) as reread,
        patch("services.xp_service.bus.emit", AsyncMock()),
    ):
        result = await xp_service.award(1, 2, after - before, source="work:janitor")
    assert result.previous_level == expected
    assert (result.previous_level < result.new_level) is (before != 255)
    reread.assert_not_awaited()


@pytest.mark.asyncio
async def test_repairing_old_level_does_not_signal_new_earning():
    with (
        patch("services.xp_service.db.add_xp", AsyncMock(return_value=(256, 2, True))),
        patch("services.xp_service.bus.emit", AsyncMock()) as emit,
    ):
        result = await xp_service.award(1, 2, 1, source="chat")
    assert result.previous_level == result.new_level == 2
    assert not result.leveled_up and not result.coordinated
    assert [call.args[0] for call in emit.await_args_list] == [EVT_XP_AWARDED]


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["chat", "command", "work:janitor", "work", "other", "admin:typo"])
async def test_paused_guild_requires_original_event_before_increment(monkeypatch, source):
    from services import role_cutover

    monkeypatch.setattr(role_cutover, "_ROUTES", {1: None})
    with patch("services.xp_service.db.add_xp", AsyncMock()) as add:
        with pytest.raises(ValueError):
            await xp_service.award(1, 2, 1, source=source)
    add.assert_not_awaited()
