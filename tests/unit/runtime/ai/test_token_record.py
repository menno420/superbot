"""What each provider call used is logged per price kind."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest

from tests.unit.runtime.ai.test_picture_answers import _anthropic, _openai, _request

# ruff: noqa: S101

ANTHROPIC_USAGE = SimpleNamespace(
    input_tokens=100,
    cache_read_input_tokens=2000,
    cache_creation_input_tokens=300,
    output_tokens=40,
)
OPENAI_USAGE = SimpleNamespace(
    prompt_tokens=2100,
    prompt_tokens_details=SimpleNamespace(cached_tokens=2000),
    completion_tokens=40,
)


@pytest.mark.parametrize(
    ("make", "usage", "cache_write"),
    [(_anthropic, ANTHROPIC_USAGE, 300), (_openai, OPENAI_USAGE, 0)],
)
async def test_a_call_is_logged_once_per_price_kind(make, usage, cache_write, caplog):
    provider, create = make()
    create.return_value.usage = usage
    with caplog.at_level(logging.INFO, logger="bot.runtime.ai.usage"):
        await provider.execute(_request(), model="m")

    [record] = caplog.records
    assert (
        f"input=100 cache_read=2000 cache_write={cache_write} output=40"
        in record.getMessage()
    )
    assert "what is this" not in record.getMessage()
