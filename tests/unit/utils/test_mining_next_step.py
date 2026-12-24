"""The one sentence on the mining menu that says what to do now."""

from __future__ import annotations

import pytest

from utils.mining.next_step import next_step

_DRESSED = {"tool": "pickaxe", "light": "torch"}


@pytest.mark.parametrize(
    ("pack", "equipped", "energy", "broken", "expected"),
    [
        ({}, {}, 60, None, "Get 2 wood (🌲 Harvest) and 3 stone (⛏️ Mine)"),
        ({"stone": 5}, {}, 60, None, "Get 2 wood (🌲 Harvest) for a **pickaxe**"),
        ({"wood": 2, "stone": 3}, {}, 60, None, "Make a **pickaxe**"),
        ({"iron pickaxe": 1}, {}, 60, None, "Put on your **iron pickaxe**"),
        ({"wood": 2}, {"tool": "pickaxe"}, 60, None, "Make a **torch**"),
        ({f"thing {n}": 1 for n in range(60)}, _DRESSED, 60, None, "pack is full"),
        ({}, _DRESSED, 0, None, "out of energy"),
        ({}, _DRESSED, 60, None, "⛏️ Mine."),
        ({}, _DRESSED, 60, "torch", "Your **torch** broke"),
    ],
)
def test_next_step(pack, equipped, energy, broken, expected):
    text = next_step(pack, equipped, energy_now=energy, last_broken=broken)
    assert expected in text
