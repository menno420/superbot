"""titles — pure earn-check + catalogue model (mining Slice F)."""

from __future__ import annotations

import pytest

from utils.mining import titles
from utils.skill_trees import TREES


def _ctx(*trees, max_depth=0, level=0):
    """Somebody who learned everything in these trees."""
    learned = {s.key: s.most for tree in trees for s in TREES[tree].skills}
    return titles.TitleContext(skills=learned, max_depth=max_depth, level=level)


def test_fresh_player_earns_nothing():
    assert titles.earned_titles(_ctx()) == ()


def test_unique_ids_and_lookup_round_trips():
    ids = [t.id for t in titles.ALL_TITLES]
    assert len(ids) == len(set(ids))  # ids are unique
    for t in titles.ALL_TITLES:
        assert titles.get_title(t.id) is t
    assert titles.get_title("not_a_title") is None
    assert titles.get_title(None) is None


def test_a_whole_tree_gives_its_title():
    owners = {
        "strength": "the_deep",
        "agility": "shadow",
        "wits": "master_smith",
        "magic": "archmage",
        "heart": "ironclad",
        "luck": "the_lucky",
    }
    for tree, title in owners.items():
        assert [t.id for t in titles.earned_titles(_ctx(tree))] == [title]
        almost = _ctx(tree)
        almost.skills[TREES[tree].skills[0].key] -= 1
        assert titles.earned_titles(almost) == ()


def test_depth_milestones_are_thresholds():
    assert not titles.is_earned("spelunker", _ctx(max_depth=0))
    assert titles.is_earned("spelunker", _ctx(max_depth=1))
    assert titles.is_earned("deepdelver", _ctx(max_depth=2))
    assert titles.is_earned("coreborn", _ctx(max_depth=3))
    # a deeper world (future P6 grid) still satisfies the shallower milestones.
    deep = _ctx(max_depth=9)
    assert titles.is_earned("spelunker", deep)
    assert titles.is_earned("coreborn", deep)


def test_level_milestones_are_thresholds():
    assert not titles.is_earned("veteran", _ctx(level=9))
    assert titles.is_earned("veteran", _ctx(level=10))
    assert titles.is_earned("legend", _ctx(level=25))


def test_earned_titles_preserves_catalogue_order():
    ctx = _ctx("strength", max_depth=3, level=25)
    earned_ids = [t.id for t in titles.earned_titles(ctx)]
    catalogue_ids = [t.id for t in titles.ALL_TITLES]
    # earned is a subsequence of the catalogue order.
    assert earned_ids == [i for i in catalogue_ids if i in set(earned_ids)]
    assert "the_deep" in earned_ids and "coreborn" in earned_ids


def test_display_includes_emoji_and_label():
    t = titles.get_title("coreborn")
    assert titles.display(t) == f"{t.emoji} {t.label}"


# ------------------------------------------------------------------- deed titles

_DEEDS = {
    "adventurer": ("adventures", 1),
    "storyseeker": ("endings", 4),
    "companion": ("together", 3),
    "pathfinder": ("adventures", 10),
    "undaunted": ("hard", 1),
    "duelist": ("duel_wins", 10),
    "unbroken": ("best_run", 10),
    "tamer": ("creature_kinds", 10),
    "angler": ("fish_kinds", 15),
    "sage": ("quiz_wins", 5),
}


def _did(**deeds):
    return titles.TitleContext(
        skills={}, max_depth=0, level=0, deeds=titles.Deeds(**deeds)
    )


@pytest.mark.parametrize(("title", "deed"), _DEEDS.items())
def test_a_deed_gives_its_title_at_the_threshold(title, deed):
    name, need = deed
    assert not titles.is_earned(title, _did(**{name: need - 1}))
    assert titles.is_earned(title, _did(**{name: need}))


def test_the_catalogue_fits_one_select_menu():
    assert len(titles.ALL_TITLES) <= 24  # and "(none)" makes 25


def test_the_member_card_reads_a_title_by_name():
    assert titles.get_title("sage").name == "the Sage"


def test_nearest_is_the_largest_part_done():
    assert titles.nearest(_did()).title.id == "adventurer"
    near = titles.nearest(_did(adventures=1, endings=1))
    assert (near.title.id, near.have, near.need) == ("storyseeker", 1, 4)
    near = titles.nearest(_did(adventures=1, endings=1, duel_wins=9))
    assert near.title.id == "duelist"


def test_nobody_is_near_anything_when_they_have_it_all():
    deeds = titles.Deeds(
        adventures=10,
        together=3,
        hard=1,
        endings=4,
        duel_wins=10,
        best_run=10,
        creature_kinds=10,
        fish_kinds=15,
        quiz_wins=5,
    )
    learned = {s.key: s.most for t in TREES.values() for s in t.skills}
    full = titles.TitleContext(learned, max_depth=3, level=25, deeds=deeds)
    assert titles.nearest(full) is None
    assert titles.earned_titles(full) == titles.ALL_TITLES
