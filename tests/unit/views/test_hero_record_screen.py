"""The hero record on the Character and Titles screens.

Only the database is faked, per member and per server, so the real services, rules
and screens run. Three members: one with nothing, a Wanderer who only fishes, and
a Warrior with a long history.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

from services import hero_record_service, title_service
from services.adventure.story import stories
from utils import db
from utils.mining import titles
from views.mining import character_hub, character_panel, skills_panel, titles_panel

GUILD = 9
NEW, WANDERER, VETERAN = 1, 2, 3
AETHERMOOR = list(stories()["aethermoor"].endings)
MOUNTAIN = list(stories()["mountain"].endings)


def _row(story, ending, times=1, together=0, hard=0):
    return {
        "story": story,
        "ending": ending,
        "times": times,
        "together": together,
        "hard": hard,
    }


def _member(**has):
    return {
        "character": None,
        "changes": 0,
        "points": {},
        "skills": {},
        "xp": 0,
        "max_depth": 0,
        "title": None,
        "adventures": [],
        "counts": {},
        **has,
    }


def _world():
    return {
        (GUILD, NEW): _member(),
        (GUILD, WANDERER): _member(
            points={"agility": 6000},
            xp=60,
            counts={"fish_kinds": 3},
        ),
        (GUILD, VETERAN): _member(
            character="warrior",
            changes=1,
            points={"strength": 500_000, "wits": 120_000},
            xp=2500,
            max_depth=3,
            title="undaunted",
            adventures=[
                _row("aethermoor", AETHERMOOR[0], times=2, together=1),
                _row("aethermoor", AETHERMOOR[1], together=1, hard=1),
                _row("mountain", MOUNTAIN[0], together=1, hard=1),
                _row("mountain", MOUNTAIN[1]),
            ],
            counts={
                "duel_wins": 11,
                "battle_wins": 2,
                "quiz_wins": 4,
                "fish_kinds": 16,
                "creature_kinds": 4,
                "best_run": 12,
            },
        ),
    }


@pytest.fixture
def world(monkeypatch):
    """The stored rows, by (guild, member). Every read is noted in ``asked``."""
    members = _world()
    asked: set[tuple[int, int]] = set()

    def read(guild, user):
        asked.add((guild, int(user)))
        return members.get((guild, int(user))) or _member()

    async def character(user, guild, **_):
        row = read(guild, user)
        return row["character"], row["changes"]

    async def adventures(guild, user, **_):
        return read(guild, user)["adventures"]

    async def counts(guild, user, **_):
        return {**dict.fromkeys(_COUNTS, 0), **read(guild, user)["counts"]}

    def stored(key, nothing):
        async def get(user, guild, **_):
            return read(guild, user).get(key, nothing)

        return get

    monkeypatch.setattr(db, "get_character", character)
    for name, fake in {
        "get_stat_points": stored("points", {}),
        "get_skills": stored("skills", {}),
        "get_total_xp": stored("xp", 0),
        "get_max_depth": stored("max_depth", 0),
        "get_depth": stored("depth", 0),
        "get_coins": stored("coins", 0),
        "get_equipped_title": stored("title", None),
        "get_taken_moves": stored("taken", ()),
        "get_mining_inventory": stored("inventory", {}),
    }.items():
        monkeypatch.setattr(db, name, fake)
    monkeypatch.setattr(hero_record_service.db, "adventures", adventures)
    monkeypatch.setattr(hero_record_service.db, "counts", counts)
    return SimpleNamespace(members=members, asked=asked)


_COUNTS = (
    "duel_wins",
    "battle_wins",
    "quiz_wins",
    "fish_kinds",
    "creature_kinds",
    "best_run",
)


async def _screen(user):
    embed = await character_panel.build_character_embed(user, GUILD, name="Ann")
    fields = {f.name: f.value for f in embed.fields}
    return embed, fields["📜 Story so far"], fields["🌱 Grow next"]


async def test_a_new_member_is_told_where_to_start(world):
    _, story, grow = await _screen(NEW)

    assert story == "No deeds to tell yet. `!adventure` starts your first story."
    assert "Next title: **the Adventurer**" in grow
    assert "Finish an adventure · `!adventure`" in grow
    assert "Next skill point: **" in grow and "XP to go" in grow
    assert "to wear" not in grow


async def test_the_wanderer_sees_only_what_they_did(world):
    _, story, grow = await _screen(WANDERER)

    assert story == "🎣 **3** kinds of fish"
    # 3 of 15 kinds of fish is the furthest any title got.
    assert "**the Angler** 3/15" in grow
    assert "Next skill point" in grow


async def test_a_long_history_is_told_from_the_stored_rows(world):
    embed, story, grow = await _screen(VETERAN)

    assert "the Undaunted" in embed.description
    assert "🗺️ **5** adventures finished · 3 with others · 2 on Hard or Legend" in story
    assert "📖 **4** endings found" in story
    assert "The Lost City of Aethermoor 2/4" in story
    assert "The Sleeping Mountain 2/4" in story
    assert "**11** equal duels won" in story
    assert "**2** creature battles won" in story
    assert "**4** group quizzes won" in story
    assert "**16** kinds of fish" in story and "**4** kinds of creature" in story
    assert "best endless run **12**" in story
    # 4 of 5 group quizzes is the nearest title; they wear one, so no hint.
    assert "**the Sage** 4/5" in grow
    assert "to wear" not in grow
    for field in embed.fields:
        assert len(field.value) <= 1024


async def test_earned_titles_are_pointed_out_when_none_is_worn(world):
    world.members[(GUILD, VETERAN)]["title"] = None
    _, _, grow = await _screen(VETERAN)
    assert "titles to wear: **🏆 Titles**" in grow


async def test_a_story_that_is_gone_still_counts(world, monkeypatch):
    world.members[(GUILD, NEW)]["adventures"] = [_row("ai77", "end")]
    monkeypatch.setattr(hero_record_service.library, "load", AsyncMock(return_value=None))
    _, story, _ = await _screen(NEW)
    assert "**1** adventure finished" in story
    assert "**1** ending found" in story
    assert "ai77" not in story


# ------------------------------------------------------- only your own, only you


async def test_a_screen_reads_one_member_in_one_server(world):
    world.asked.clear()
    embed, story, grow = await _screen(NEW)
    assert world.asked == {(GUILD, NEW)}
    assert "duels" not in story and "Aethermoor" not in story

    world.asked.clear()
    elsewhere = await character_panel.build_character_embed(VETERAN, 1234)
    assert world.asked == {(1234, VETERAN)}
    assert "No deeds to tell yet" in elsewhere.fields[0].value


@pytest.mark.parametrize("kind", ["character", "titles", "skills"])
async def test_the_buttons_answer_only_who_opened_them(world, kind):
    owner = SimpleNamespace(id=VETERAN, display_name="Vera")
    if kind == "character":
        view = character_hub.MiningCharacterHubView(owner, GUILD)
    elif kind == "titles":
        view = await titles_panel.MiningTitlesView.create(owner, GUILD)
    else:
        _, view = await skills_panel.build_skills(owner, GUILD)
    stranger = SimpleNamespace(
        user=SimpleNamespace(id=NEW),
        response=SimpleNamespace(send_message=AsyncMock()),
    )
    assert not await view.interaction_check(stranger)
    assert stranger.response.send_message.await_args.kwargs["ephemeral"]
    assert await view.interaction_check(SimpleNamespace(user=owner))


# ------------------------------------------------------------- the titles screen


async def test_a_deed_title_goes_the_usual_equip_way(world, monkeypatch):
    async def wear(user, guild, title_id):
        world.members[(guild, int(user))]["title"] = title_id

    monkeypatch.setattr(db, "set_equipped_title", wear)
    shown = {}

    async def edit(_interaction, **what):
        shown.update(what)
        return True

    monkeypatch.setattr(titles_panel, "safe_edit", edit)
    monkeypatch.setattr(titles_panel, "safe_defer", AsyncMock(return_value=True))
    owner = SimpleNamespace(id=VETERAN, display_name="Vera")
    view = await titles_panel.MiningTitlesView.create(owner, GUILD)
    select = next(c for c in view.children if isinstance(c, discord.ui.Select))
    assert {"duelist", "unbroken", "angler"} <= {o.value for o in select.options}

    select._values = ["duelist"]
    await select.callback(SimpleNamespace(user=owner))

    assert world.members[(GUILD, VETERAN)]["title"] == "duelist"
    assert "the Duelist" in shown["embed"].description
    worn = await title_service.equipped_title(GUILD, VETERAN)
    assert worn is not None and worn.name == "the Duelist"


async def test_an_unearned_deed_title_is_refused(world, monkeypatch):
    write = AsyncMock()
    monkeypatch.setattr(db, "set_equipped_title", write)
    result = await title_service.equip(GUILD, NEW, "duelist")
    assert not result.ok and "haven't earned" in result.message
    write.assert_not_called()


@pytest.mark.parametrize("user", [NEW, WANDERER, VETERAN])
async def test_the_titles_screen_fits_discord(world, user):
    embed = await titles_panel.build_titles_embed(user, GUILD)
    listed = "\n".join(f.value for f in embed.fields)
    for title in titles.ALL_TITLES:
        assert title.label in listed
    assert all(len(f.value) <= 1024 and f.name for f in embed.fields)
    assert len(embed) <= 6000
    view = await titles_panel.MiningTitlesView.create(
        SimpleNamespace(id=user, display_name="x"),
        GUILD,
    )
    for select in (c for c in view.children if isinstance(c, discord.ui.Select)):
        assert len(select.options) <= 25


async def test_the_titles_screen_counts_towards_a_title(world):
    embed = await titles_panel.build_titles_embed(WANDERER, GUILD)
    listed = "\n".join(f.value for f in embed.fields)
    assert "Catch 15 kinds of fish (3/15)" in listed
    assert "Finish an adventure\n" in listed  # one step needs no counter
