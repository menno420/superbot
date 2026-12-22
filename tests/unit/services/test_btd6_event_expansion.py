"""Which races and bosses the hourly import looks at more closely.

The pages in ``tests/fixtures/ninjakiwi/*_2026-12-22.json`` are what the API answered
that evening: five events still to come on top, with no scores to fetch, and the ones
people were playing below them.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import services.parsers  # noqa: F401 - registers the parsers
from services import btd6_ingestion_service as ingestion
from services import btd6_source_parser
from services.parsers._envelope import EnvelopeError

_FIXTURES = Path(__file__).parents[2] / "fixtures" / "ninjakiwi"
_NOW = 1797974000000  # 2026-12-22, 22:13
_NO_SCORES = {"error": "No Scores Available", "success": False}


def _parent(name: str) -> ingestion.IngestionResult:
    source = f"nk_btd6_{name}"
    page = json.loads(
        (_FIXTURES / f"{name}_index_2026-12-22.json").read_text(encoding="utf-8"),
    )
    facts = btd6_source_parser.get(source).parse(page, game_version=None)
    return ingestion.IngestionResult(
        source_key=source,
        status="ok",
        fact_count=len(facts),
        duration_ms=1,
        error_code=None,
        run_id=1,
        written_entity_keys=tuple(f["entity_key"] for f in facts),
        event_windows=ingestion._event_windows(facts),
    )


def _picked(parent: ingestion.IngestionResult, kind: str) -> list[str]:
    source = f"{parent.source_key}_{kind}"
    [spec] = [
        s
        for s in ingestion._DEPENDENCY_CHAINS[parent.source_key]
        if s.child_source == source
    ]
    return ingestion._child_keys(spec, parent, _NOW)


@pytest.mark.parametrize("name", ["races", "bosses"])
def test_leaderboards_are_asked_of_events_that_have_begun(name):
    parent = _parent(name)
    picked = _picked(parent, "leaderboard")
    assert len(picked) == 3
    assert all(parent.event_windows[key][0] <= _NOW for key in picked)


def test_the_running_boss_comes_first():
    parent = _parent("bosses")
    [running] = [k for k, (a, b) in parent.event_windows.items() if a <= _NOW < b]
    assert _picked(parent, "leaderboard")[0] == running
    assert _picked(parent, "metadata")[0] == running


def test_entries_without_a_time_keep_their_order():
    parent = ingestion.IngestionResult(
        source_key="nk_btd6_maps_filter",
        status="ok",
        fact_count=3,
        duration_ms=1,
        error_code=None,
        run_id=1,
        written_entity_keys=("c", "a", "b"),
    )
    [spec] = ingestion._DEPENDENCY_CHAINS["nk_btd6_maps_filter"]
    assert ingestion._child_keys(spec, parent, _NOW) == ["c", "a", "b"]


@pytest.mark.parametrize(
    ("source", "params"),
    [
        ("nk_btd6_races_leaderboard", {"raceID": "r"}),
        (
            "nk_btd6_bosses_leaderboard",
            {"bossID": "b", "type": "standard", "teamSize": "1"},
        ),
    ],
)
def test_no_scores_yet_is_an_empty_leaderboard(source, params):
    parser = btd6_source_parser.get(source)
    assert parser.parse(_NO_SCORES, game_version=None, path_params=params) == []
    with pytest.raises(EnvelopeError, match="Out of order"):
        parser.parse(
            {"error": "Out of order", "success": False},
            game_version=None,
            path_params=params,
        )
