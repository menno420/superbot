"""The bot can always state its live BTD6 data version, and names the newest
towers/heroes from the game-data dump history (owner live-test 2026-12-16:
"the exact version label isn't exposed to me", Beast Handler called newest).
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

_DISBOT = Path(__file__).parents[3] / "disbot"
if str(_DISBOT) not in sys.path:
    sys.path.insert(0, str(_DISBOT))

from services import btd6_context_service, btd6_data_service  # noqa: E402


def _facts(text: str) -> list[str]:
    return asyncio.run(btd6_context_service.build(text)).facts


@pytest.mark.parametrize(
    "text",
    [
        "which btd version are you on now? name the newest towers",
        "what version is btd6 on",
        "what patch is the bot data on",
    ],
)
def test_version_is_grounded(text):
    version = btd6_data_service.get_dataset().game_version
    assert version
    assert any(
        f.startswith("[btd6_version] This bot's BTD6 data is game version " + version)
        for f in _facts(text)
    )


def test_newest_towers_in_release_order():
    line = next(
        f
        for f in _facts("name the newest towers")
        if f.startswith("[btd6_version] Newest towers")
    )
    assert line.index("Bloonscrapper (v58.0)") < line.index("Skywarden (v56.0)")
    assert line.index("Skywarden") < line.index("Desperado (v49.0)")
    assert "Beast Handler" not in line


def test_newest_heroes():
    line = next(
        f
        for f in _facts("who is the newest hero")
        if f.startswith("[btd6_version] Newest heroes")
    )
    assert line.index("Dan D'Monke (v55.0)") < line.index("Silas (v50.0)")
    assert line.index("Silas (v50.0)") < line.index("Rosalia (v43.0)")


def test_no_version_fact_without_cue():
    assert not [
        f for f in _facts("how much does a dart monkey cost") if "[btd6_version]" in f
    ]


def test_added_in_parsed():
    towers = {t.id: t for t in btd6_data_service.get_dataset().towers}
    assert towers["bloonscrapper"].added_in == "58.0"
    assert towers["beast_handler"].added_in == ""
