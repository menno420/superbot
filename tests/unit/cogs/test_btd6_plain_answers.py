"""What a player reads: clean answers, real scores, a status without internals."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cogs.btd6._builders import build_leaderboard_embed
from cogs.btd6._embeds import build_status_embed, response_to_embed
from services import btd6_data_service, btd6_knowledge_service
from services import btd6_live_query_service as live
from services.btd6_ai_service import answer_question
from services.btd6_live_query_service import LeaderboardRow
from utils.btd6.fact_text import readable_fact
from utils.btd6.leaderboard_score import format_score
from views.btd6.leaderboard_browser_view import build_leaderboard_detail_embed

_NK = Path(__file__).parents[2] / "fixtures" / "ninjakiwi"


async def _ask(text: str) -> tuple[str, dict[str, str]]:
    embed = response_to_embed(await answer_question(text))
    fields = {f.name: f.value for f in embed.fields}
    everything = "\n".join([embed.title or "", embed.description or "", *fields.values()])
    return everything, fields


# --- answers -----------------------------------------------------------------


@pytest.mark.parametrize(
    "question",
    ["Dart Monkey", "Quincy", "round 63", "ceramic", "Cubism", "monkey boost"],
)
async def test_an_answer_shows_no_machine_text(question):
    everything, _fields = await _ask(question)
    for mark in ("[btd6_", "(source:", "decoded effect", "from memory", " more)"):
        assert mark not in everything


async def test_an_answer_is_not_repeated_but_new_facts_stay():
    _all, dart = await _ask("Dart Monkey")
    assert "Apex Plasma Master" in dart["More details"]
    assert "Sharp Shots" not in dart["More details"]
    _all, ceramic = await _ask("ceramic")
    assert ceramic["More details"] == (
        "• Ceramic Bloon — first sent on round 38 of the normal rounds"
    )
    _all, round_63 = await _ask("round 63")
    assert "More details" not in round_63


@pytest.mark.parametrize(
    ("question", "number"),
    [("can Quincy pop lead", "Quincy Level 1: "), ("ninja monkey camo", "Ninja Monkey ")],
)
async def test_a_question_about_the_numbers_gets_them(question, number):
    _all, fields = await _ask(question)
    assert number in fields["More details"]


async def test_the_overview_alone_stays_short():
    for question in ("Quincy", "tell me about Quincy", "how much does Quincy cost"):
        _all, fields = await _ask(question)
        assert "Quincy Level 1: " not in fields.get("More details", "")


async def test_a_second_bloon_and_an_exact_build_are_not_thrown_away():
    _all, both = await _ask("lead and ceramic")
    assert "Ceramic Bloon — health: 10" in both["More details"]
    _all, price = await _ask("dart monkey 5-0-2 damage")
    assert "5-0-2 Dart Monkey" in price["More details"]


async def test_an_answer_made_of_facts_only_keeps_them():
    everything, fields = await _ask("bloonarius")
    assert "Bloonarius (boss bloon)" in everything
    assert "T1 20,000 HP" in fields["More details"]


async def test_no_live_event_says_so_in_plain_words():
    everything, _fields = await _ask("current race")
    assert "no live information" in everything


def test_a_live_fact_still_says_how_old_it_is():
    fact = "[btd6_race] Loop — running now (source: data.ninjakiwi.com, v2, fetched 3m ago)"
    assert readable_fact(fact) == "Loop — running now (updated 3m ago)"


@pytest.mark.parametrize("name", ["super ceramic", "superceramic", "Super Ceramics"])
async def test_super_ceramic_is_a_bloon(name):
    everything, _fields = await _ask(name)
    assert "Ceramic Bloon" in everything
    assert "Super Monkey" not in everything
    assert "Health: 60 (120 fortified)" in everything


async def test_super_monkey_is_still_a_tower():
    everything, _fields = await _ask("super monkey")
    assert "Super Monkey — overview" in everything


async def test_a_miss_only_says_what_to_try():
    everything, fields = await _ask("zzz")
    assert "Confidence" not in everything
    assert "Dart Monkey" in everything
    assert not fields


# --- leaderboards ------------------------------------------------------------


def _rows(file_name: str) -> tuple[LeaderboardRow, ...]:
    body = json.loads((_NK / file_name).read_text(encoding="utf-8"))["body"]
    return tuple(
        LeaderboardRow(rank, r["displayName"], r["score"], r["scoreParts"], None, None)
        for rank, r in enumerate(body[:3], start=1)
    )


@pytest.mark.parametrize(
    ("kind", "file_name", "first"),
    [
        (
            "race",
            "btd6_races_Reversed_Loop_mpbd7tcu_leaderboard.json",
            "#1 **TheDoctor** · 2:01.83",
        ),
        (
            "boss",
            "btd6_bosses_Diamondback5_mpfz8mi4_leaderboard_standard_1.json",
            "#1 **drop dead** · Tier 5 · $157,745 spent · 47:29.20",
        ),
    ],
)
async def test_both_leaderboards_show_a_real_result(monkeypatch, kind, file_name, first):
    rows = _rows(file_name)
    monkeypatch.setattr(live, f"get_{kind}_leaderboard", AsyncMock(return_value=rows))
    typed = await build_leaderboard_embed(kind, "E1")
    menu = build_leaderboard_detail_embed(
        SimpleNamespace(
            event_kind=kind,
            event_id="E1",
            event_name=None,
            rows=rows,
            footer_hint="",
            freshness=SimpleNamespace(state="fresh", source_key="x"),
        ),
    )
    assert typed.description.splitlines()[0] == first
    assert menu.description == typed.description


def test_a_score_without_parts_or_of_an_unknown_kind():
    assert format_score("race", 3_723_450, None) == "1:02:03.45"
    assert format_score("boss", 4, None) == "Tier 4"
    assert format_score("race", None, None) == ""
    parts = [{"type": "number", "score": 1234, "name": "Least Tiers"}]
    assert format_score("boss", 5, parts) == "Least Tiers 1,234"


# --- status ------------------------------------------------------------------


async def test_status_keeps_upkeep_for_staff(monkeypatch):
    monkeypatch.setattr(
        btd6_knowledge_service, "fact_summary_by_kind", AsyncMock(return_value=())
    )
    monkeypatch.setattr(btd6_data_service, "served_data_drift", lambda: ("1", "2"))

    def text(embed):
        return "\n".join(f"{f.name} {f.value}" for f in embed.fields)

    member = text(await build_status_embed())
    for word in ("Data source", "seed", "btd6_facts", "refresh-source", "drift"):
        assert word not in member
    staff = text(await build_status_embed(staff=True))
    assert "Data source" in staff
    assert "!btd6 ops seed-data" in staff
