"""What the AI is told about the bot itself (:mod:`services.bot_guide`)."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import replace
from types import SimpleNamespace

import discord
import pytest
from discord import app_commands

from core.runtime import command_descriptions as descriptions
from core.runtime import permission_checks
from services import ai_tools, bot_guide, bot_knowledge_service
from utils import command_texts


def _entry(name: str, does: str, tier: str = "user", subsystem: str = "fun"):
    return descriptions.CommandDescription(
        name, f"!{name}", "prefix", does, "", subsystem, tier
    )


@pytest.fixture()
def catalog(monkeypatch):
    entries = (
        _entry("sell", "Sells things you mined for coins."),
        _entry("fish", "Cast your line and wait for a bite."),
        _entry("giveaway", "Shows the running giveaways.", "moderator"),
        _entry("word add", "Adds a blocked word.", "administrator"),
    )
    built = descriptions.CommandDescriptionCatalog(
        entries, dt.datetime.now(), 0, 0, 0, frozenset({"sell", "fish", "lb"})
    )
    monkeypatch.setattr(descriptions, "get_cached_catalog", lambda: built)


def _commands(text: str) -> set[str]:
    return set(re.findall(r"(?<!\w)!([a-z][\w-]*)", text))


def test_every_command_in_the_guide_exists():
    named = _commands(bot_guide.guide("administrator", pictures=True))
    assert len(named) > 30
    assert [name for name in sorted(named) if not command_texts.has_text(name)] == []


def test_a_member_is_not_sent_to_staff_commands():
    member = _commands(bot_guide.guide("user", pictures=True))
    staff = _commands(bot_guide.guide("administrator", pictures=True)) - member
    assert {"warn", "giveaway", "quizadmin", "settings", "setup", "ai"} <= staff


def test_the_guide_stays_short_because_every_answer_pays_for_it():
    assert len(bot_guide.guide("administrator", pictures=True)) < 2_500


def test_pictures_follow_the_server_and_the_real_limit(monkeypatch):
    monkeypatch.setenv("AI_IMAGE_MEMBER_DAILY_IMAGES", "7")
    assert "7 pictures a day" in bot_guide.guide("user", pictures=True)
    off = bot_guide.guide("user", pictures=False)
    assert "cannot make them in this server" in off
    assert "/imagine" not in off


def test_search_finds_commands_by_what_they_do(catalog):
    assert bot_guide.search("sell fish", "user")[0].display_name in {"!sell", "!fish"}
    assert bot_guide.search("birthday", "user") == []
    assert bot_guide.search("", "user") == []
    # Only common words: this once put !resetxp under "how do I set up the bot".
    assert bot_guide.search("how do I set up the bot on my server?", "user") == []


def test_search_never_names_a_command_somebody_may_not_use(catalog):
    assert bot_guide.search("start a giveaway", "user") == []
    assert [e.display_name for e in bot_guide.search("start a giveaway", "moderator")]
    assert bot_guide.search("block a word", "moderator") == []
    assert [e.display_name for e in bot_guide.search("block a word", "administrator")]


@pytest.mark.parametrize(
    ("answer", "question", "sent"),
    [
        ("Use `!mining` or `!fish`.", "", "Use `!help mining` or `!fish`."),
        ("Type `!level @Sam`!", "", "Type `!help level`!"),
        ("`!LB` works, wow!yes", "", "`!LB` works, wow!yes"),
        ("`!play` is not mine.", "what does !play do?", "`!play` is not mine."),
        ("```js\nif (`!valid`)\n```", "", "```js\nif (`!valid`)\n```"),
    ],
)
def test_a_made_up_command_becomes_a_search_that_works(catalog, answer, question, sent):
    assert bot_guide.only_real_commands(answer, question) == sent


async def test_the_ai_can_look_a_command_up_for_the_one_who_asks(catalog):
    look_up = ai_tools._make_find_bot_command(None)
    found = await look_up({"what": "sell"})
    assert [c["command"] for c in found["commands"]] == ["!sell"]
    staff_only = await look_up({"what": "giveaway"})
    assert staff_only["commands"] == []
    assert "only for staff" in staff_only["note"]
    assert "!giveaway" not in str(staff_only)
    assert "no command" in (await look_up({"what": "birthday"}))["note"]


async def test_a_dutch_question_gets_the_guide_too():
    blocks = await bot_knowledge_service.gather(
        guild_id=1,
        channel_id=2,
        user_id=3,
        user_text="hoe werkt de kippenboerderij?",
        user_tier="user",
        accessible_channel_ids=frozenset(),
    )
    assert "!farm" in next(b.text for b in blocks if b.kind == "bot_guide")


@pytest.mark.parametrize(
    ("check", "tier"),
    [
        (permission_checks.admin_or_owner(), "administrator"),
        (permission_checks.perms_or_owner(manage_channels=True), "moderator"),
        (permission_checks.perms_or_owner(create_instant_invite=True), "user"),
    ],
)
def test_a_permission_check_says_who_a_command_is_for(check, tier):
    assert descriptions._tier_a_check_asks(check.predicate) == tier


def test_a_slash_command_and_its_group_say_who_they_are_for():
    @app_commands.command(name="open")
    @permission_checks.app_admin_or_owner()
    async def slash(interaction: discord.Interaction) -> None:
        """Opens it."""

    everybody = SimpleNamespace(visibility_tier="user")
    assert descriptions._tier_of(slash, everybody) == "administrator"
    child = SimpleNamespace(checks=[], parent=slash)
    assert descriptions._tier_of(child, everybody) == "administrator"
    assert descriptions._tier_of(SimpleNamespace(checks=[]), everybody) == "user"
    assert descriptions._tier_of(slash, None) is None


def _somebody(owner_id: int = 1, **permissions: bool):
    return SimpleNamespace(
        id=5,
        guild=SimpleNamespace(owner_id=owner_id),
        guild_permissions=discord.Permissions(**permissions),
    )


def test_every_tier_somebody_can_have_is_ranked_and_an_owner_is_like_an_admin(catalog):
    """A server's owner was treated as an ordinary member."""
    people = {
        "user": _somebody(),
        "moderator": _somebody(manage_guild=True),
        "administrator": _somebody(administrator=True),
        "server_owner": _somebody(owner_id=5),
    }
    tiers = {name: bot_knowledge_service.resolve_user_tier(who) for name, who in people.items()}
    assert tiers == {name: name for name in people}
    assert set(tiers) | set(bot_knowledge_service._STANDING_TEXT) <= set(bot_guide.TIER_RANK)
    assert bot_guide.guide("server_owner", pictures=True) == bot_guide.guide(
        "administrator", pictures=True
    )


def test_a_command_of_the_bot_owner_stays_hidden_from_a_server_owner(monkeypatch):
    built = descriptions.CommandDescriptionCatalog(
        (
            _entry("word add", "Adds a blocked word.", "administrator"),
            _entry("word purge", "Removes every blocked word.", "owner"),
        ),
        dt.datetime.now(), 0, 0, 0, frozenset(),
    )
    monkeypatch.setattr(descriptions, "get_cached_catalog", lambda: built)
    found = [e.qualified_name for e in bot_guide.search("blocked word", "server_owner")]
    assert found == ["word add"]


@pytest.mark.parametrize(
    "query",
    ["Ik wil mijn gevangen vissen bekijken", "I want to see the fish I caught", "fishdex"],
)
async def test_catch_history_tool_only_suggests_the_log(catalog, monkeypatch, query):
    tool = ai_tools._make_find_bot_command(None)
    assert (await tool({"what": query}))["commands"] == []
    current = descriptions.get_cached_catalog()
    assert current is not None
    log = _entry("fishlog", "Shows the fish you caught.", subsystem="fishing")
    monkeypatch.setattr(
        descriptions,
        "get_cached_catalog",
        lambda: replace(current, entries=(*current.entries, log)),
    )
    found = await tool({"what": query})
    assert [row["command"] for row in found["commands"]] == ["!fishlog"]
