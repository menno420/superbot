"""Which event runs now is decided by its dates, not by being in the index."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services import btd6_context_service as context
from services import btd6_live_query_service as live
from services.btd6_current_event_service import current_event_reply


def _ms(days: float) -> int:
    when = datetime.now(tz=timezone.utc) + timedelta(days=days)
    return int(when.timestamp() * 1000)


def _row(kind: str, name: str, start: float, end: float) -> dict:
    return {
        "entity_kind": kind,
        "entity_key": name,
        "body_json": {"name": name, "start_ms": _ms(start), "end_ms": _ms(end)},
        "fetched_at": datetime.now(tz=timezone.utc),
    }


@pytest.fixture
def index(monkeypatch):
    """A stored index as Ninja Kiwi publishes it: past, running and planned."""
    rows = [
        _row("btd6_race", "Later Race", 9, 12),
        _row("btd6_race", "Next Race", 2, 5),
        _row("btd6_race", "Christmas Rush", -1, 2),
        _row("btd6_race", "Old Race", -9, -6),
        _row("btd6_boss", "Lych63", -5, 1),
        _row("btd6_boss", "Vortex64", 3, 9),
        _row("btd6_ct", "mxogimyp", -1, 6),
        _row("btd6_odyssey", "Monkey Blast!", 4, 11),
    ]
    from utils.db import btd6_sources

    async def search(*, fact_type=None, entity_kind=None, limit=50):
        return [row for row in rows if row["entity_kind"] == entity_kind]

    monkeypatch.setattr(btd6_sources, "search_facts", search)
    return rows


async def test_only_started_events_are_active(index) -> None:
    names = [e.name for e in await live.get_active_events(("btd6_race",))]
    assert names == ["Christmas Rush"]
    coming = [e.name for e in await live.get_upcoming_events(("btd6_race",))]
    assert coming == ["Next Race", "Later Race"]


async def test_current_race_names_one_race(index) -> None:
    reply = await current_event_reply("<@42> what is the current race")
    assert reply is not None
    assert "**Christmas Rush**" in reply
    assert "Next Race" not in reply


async def test_current_boss_drops_the_index_number(index) -> None:
    reply = await current_event_reply("who is the current boss")
    assert reply is not None
    assert "**Lych**" in reply


async def test_next_and_nothing_running(index) -> None:
    following = await current_event_reply("what is the next race")
    assert following is not None
    assert "**Next Race**" in following
    assert "Christmas Rush" not in following
    odyssey = await current_event_reply("what is the current odyssey")
    assert odyssey is not None
    assert odyssey.startswith("No odyssey is running right now. Next odyssey")


async def test_ct_code_is_not_shown(index) -> None:
    reply = await current_event_reply("is there a ct event right now")
    assert reply is not None
    assert "mxogimyp" not in reply
    assert "Current Contested Territory, ends" in reply


async def test_all_events_at_once(index) -> None:
    reply = await current_event_reply("what events are live right now")
    assert reply is not None
    assert reply.count("•") == 4


@pytest.mark.parametrize(
    "question",
    [
        "what towers are banned in the current race",
        "who is on the leaderboard of the current race",
        "how do i beat the current boss",
        "what is a race",
        "what was the previous boss",
    ],
)
async def test_other_event_questions_are_left_alone(index, question: str) -> None:
    assert await current_event_reply(question) is None


async def test_empty_index_gives_no_answer(monkeypatch) -> None:
    from utils.db import btd6_sources

    async def search(**_kwargs):
        return []

    monkeypatch.setattr(btd6_sources, "search_facts", search)
    assert await current_event_reply("what is the current race") is None


def test_facts_say_whether_an_event_runs(index) -> None:
    lines = [context._render_fact(row) for row in index[1:4]]
    assert "NOT STARTED YET" in lines[0]
    assert "RUNNING NOW" in lines[1]
    assert "ENDED" in lines[2]


async def test_overview_keeps_planned_events_apart(index, monkeypatch) -> None:
    from unittest.mock import AsyncMock

    from services.btd6_view_model_service import build_live_overview_view_model
    from utils.db import btd6_sources
    from views.btd6.live_events_view import build_live_overview_embed

    monkeypatch.setattr(
        btd6_sources,
        "latest_fact_per_entity_kind",
        AsyncMock(return_value={}),
    )
    vm = await build_live_overview_view_model()
    race = next(kind for kind in vm.kinds if kind.entity_kind == "btd6_race")
    assert [item.name for item in race.live] == ["Christmas Rush"]
    assert race.upcoming is not None
    assert race.upcoming.name == "Next Race"
    assert vm.total_live == 3
    assert len(vm.all_items) == 6
    field = next(f for f in build_live_overview_embed(vm).fields if "Race" in f.name)
    assert "Next: Next Race, starts in" in field.value
