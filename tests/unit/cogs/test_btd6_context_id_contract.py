"""Every BTD6 view-model has a ``context_id`` of one fixed form.

It stays inside the bot: until 2026-12-25 it stood under every Bloons menu
("ctx=btd6_hub:main"), where it told members nothing.
"""

from __future__ import annotations

import re
from unittest.mock import AsyncMock

import pytest

from services.btd6_view_model_service import make_context_handle

CONTEXT_ID_RE = re.compile(r"^btd6_[a-z_]+:[A-Za-z0-9_-]+$")


# ---------------------------------------------------------------------------
# VM builders — context_id matches regex
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_hub_view_model_context_id(monkeypatch) -> None:
    from services import btd6_knowledge_service
    from services.btd6_view_model_service import build_hub_view_model
    from utils.db import btd6_sources as btd6_db

    monkeypatch.setattr(
        btd6_db,
        "latest_fact_per_entity_kind",
        AsyncMock(return_value={}),
    )
    monkeypatch.setattr(btd6_db, "search_facts", AsyncMock(return_value=[]))
    monkeypatch.setattr(btd6_knowledge_service, "data_version", lambda: "1.0")
    monkeypatch.setattr(btd6_knowledge_service, "game_version", lambda: "42.0")
    monkeypatch.setattr(btd6_knowledge_service, "list_towers", lambda: [])
    monkeypatch.setattr(btd6_knowledge_service, "list_heroes", lambda: [])
    monkeypatch.setattr(btd6_knowledge_service, "list_maps", lambda: [])
    monkeypatch.setattr(btd6_knowledge_service, "list_modes", lambda: [])
    monkeypatch.setattr(btd6_knowledge_service, "list_rounds", lambda: [])

    vm = await build_hub_view_model()
    assert CONTEXT_ID_RE.match(vm.context.context_id)


def test_make_context_handle_round_trips_every_type() -> None:
    """Every BTD6ContextType produces a regex-matching context_id."""
    for ctx_type in (
        "hub",
        "race",
        "boss",
        "ct",
        "ct_relic",
        "odyssey",
        "event",
        "tower",
        "hero",
        "leaderboard",
        "strategy",
        "source",
        "status",
        "diagnostics",
    ):
        handle = make_context_handle(ctx_type, "test_key_42")  # type: ignore[arg-type]
        assert CONTEXT_ID_RE.match(handle.context_id), (
            f"context_id {handle.context_id!r} for type {ctx_type!r} "
            f"does not match the contract regex"
        )
