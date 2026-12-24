"""The farm shop says what a purchase gives, so nobody buys blind."""

import time

import pytest

from utils import farm as farm_mod
from views.farm.menu import build_farm_embed, build_shop_embed


@pytest.mark.parametrize("hens,coop", [(1, 0), (4, 2), (12, 4)])
def test_each_offer_says_what_it_gives_and_when_it_is_earned_back(hens, coop):
    embed = build_shop_embed(farm_mod.FarmState(hens, 0, int(time.time()), coop), 500)
    assert len(embed.fields) == 2
    for field in embed.fields:
        assert "more a day" in field.value and "Earned back in" in field.value


def test_more_room_than_three_visits_need_gives_time():
    embed = build_shop_embed(farm_mod.FarmState(12, 0, 0, 5), 500)
    assert "stay away for 9 hours" in embed.fields[1].value


def test_a_full_farm_says_so():
    state = farm_mod.FarmState(farm_mod.MAX_CHICKENS, 0, 0, farm_mod.MAX_COOP_LEVEL)
    assert [f.value for f in build_shop_embed(state).fields] == ["maxed", "maxed"]


def test_the_farm_says_how_many_hours_the_coop_holds():
    text = build_farm_embed(farm_mod.FarmState(3, 5, 0, 2), 10).description
    assert "holds 5 hours of eggs" in text and "18 eggs an hour" in text
