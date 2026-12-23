"""What the model is told between tool calls."""

from __future__ import annotations

from core.runtime.ai.contracts import AIToolBudget
from core.runtime.ai.providers.base import ToolLoopState

# ruff: noqa: S101


def test_nothing_is_added_while_calls_remain_and_nothing_was_written() -> None:
    state = ToolLoopState(AIToolBudget(max_hops=3))
    assert state.note_for_next_hop(0, wrote_text=False) == ""


def test_lost_text_and_the_last_call_are_both_mentioned() -> None:
    state = ToolLoopState(AIToolBudget(max_hops=3))
    assert "complete answer" in state.note_for_next_hop(0, wrote_text=True)
    assert "No more tool calls" in state.note_for_next_hop(2, wrote_text=False)
