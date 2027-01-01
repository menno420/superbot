"""Plain words lead to the one panel that does the job (owner brief 2026-12-22)."""

from __future__ import annotations

import importlib
import pathlib

import pytest

from core.runtime import subsystem_schema
from services import task_finder as tf
from utils.subsystem_registry import SUBSYSTEMS
from views.settings import destinations

_COGS = pathlib.Path(subsystem_schema.__file__).parents[2] / "cogs"


@pytest.fixture(autouse=True)
def _real_settings(monkeypatch):
    """The settings the bot really declares, without starting the bot."""
    monkeypatch.setattr(subsystem_schema, "_REGISTRY", {})
    for path in sorted(_COGS.glob("*/schemas.py")):
        module = importlib.import_module(f"cogs.{path.parent.name}.schemas")
        register = getattr(module, "register_schemas", None)
        if register is not None:
            register()
    tf._index_of.cache_clear()
    yield
    tf._index_of.cache_clear()


def _first(query: str) -> str:
    return tf.find(query)[0].destination


@pytest.mark.parametrize(
    ("query", "destination"),
    [
        # What an owner asks
        ("block a word", "config:blocked_words"),
        ("delete a role", "panel:role"),
        ("rol verwijderen", "panel:role"),
        ("give a role when someone joins", "settings:welcome"),
        ("where do deleted messages go?", "settings:logging"),
        ("let staff answer tickets", "config:help_desk"),
        ("run a giveaway", "panel:proof_channel"),
        # What a member asks
        ("choose my roles", "member:roles"),
        ("see my XP", "panel:xp"),
        ("play a game", "panel:games"),
        ("ask for support", "panel:ticket"),
        ("change my preferences", "member:preferences"),
        ("Ik wil mijn gevangen vissen bekijken", "panel:fishing"),
        ("I want to see the fish I caught", "panel:fishing"),
        ("fishdex", "panel:fishing"),
        ("show my fishing log", "panel:fishing"),
        ("fishing", "panel:fishing"),
        ("change help layout", "member:help.home_look"),
        # Other words for the same things
        ("ban swear words", "config:blocked_words"),
        ("autorole", "settings:welcome"),
        ("who deleted a message", "settings:logging"),
        ("report a member", "panel:ticket"),
        ("talk like a pirate", "panel:uwulock"),
        ("only allow commands in one channel", "hub:command_access"),
        ("mute someone", "panel:moderation"),
        ("settings", "hub:settings"),
        ("my rank", "panel:xp"),
        ("stop the bot talking here", "hub:ai_here"),
        ("compact help", "member:help.home_look"),
        # A slip of the finger
        ("giveway", "panel:proof_channel"),
        ("leaderbord", "panel:leaderboard"),
    ],
)
def test_the_words_people_use_find_the_panel(query, destination):
    assert _first(query) == destination


@pytest.mark.parametrize("query", ["autoroles", "help me make new autoroles"])
def test_autoroles_can_mean_both_kinds(query):
    """On joining, or picked by the member: the person sees both (28 December)."""
    found = [entry.destination for entry in tf.find(query)]
    assert {"settings:welcome", "panel:role"} <= set(found)


@pytest.mark.parametrize("name", ["Pirate", "Gangster", "UwU", "Speech styles"])
def test_speech_styles_are_findable_by_name(name):
    assert "panel:uwulock" in [e.destination for e in tf.find(name)]


@pytest.mark.parametrize("query", ["", "   ", "🎉", "xyzzy", "qwrtp plugh"])
def test_nothing_fits_is_said_instead_of_guessed(query):
    assert tf.find(query) == []


def test_every_feature_is_findable_by_its_own_name():
    """New features need no entry here: the registry is the source."""
    missing = [
        key
        for key, meta in SUBSYSTEMS.items()
        if key not in {e.subsystem for e in tf.find(meta["display_name"], limit=8)}
    ]
    assert missing == []


def test_results_never_repeat_a_panel_and_stay_short():
    for query in ("role", "message", "log", "channel", "xp", "ticket"):
        found = tf.find(query)
        assert len(found) <= tf.MAX_RESULTS
        assert len({e.destination for e in found}) == len(found)


def test_what_a_person_may_not_open_is_not_named():
    found = tf.find("block a word", allowed=lambda e: e.destination[:6] == "panel:")
    assert all(e.destination.startswith("panel:") for e in found)


def test_every_task_goes_somewhere_real():
    kinds = {"settings", "config", "panel", "hub", "member"}
    for task in tf.TASKS:
        kind, _, name = task.destination.partition(":")
        assert kind in kinds and task.subsystem in SUBSYSTEMS, task
        if kind in ("settings", "panel"):
            assert name in SUBSYSTEMS, task
        if kind == "config":
            assert name in destinations._CONFIG_OPENERS, task
        if kind == "settings":
            schema = subsystem_schema.get_schema(name)
            assert schema and (schema.settings or schema.bindings), task


@pytest.mark.parametrize(
    "phrase",
    ["personal settings", "my superbot", "mijn superbot", "persoonlijke instellingen"],
)
def test_private_preferences(phrase):
    assert _first(phrase) == "member:preferences"


@pytest.mark.parametrize(
    "phrase, hint",
    [
        ("channel info", "!channelinfo"),
        ("check channel permissions", "!channelinfo"),
        ("kanaalrechten controleren", "!channelinfo"),
        ("rename a channel", "!rename"),
        ("kanaal hernoemen", "!rename"),
        ("create a category", "Custom names"),
        ("categorie maken", "Custom names"),
    ],
)
def test_channel_discovery(phrase, hint):
    top = tf.find(phrase)[0]
    assert top.destination == "panel:channel" and hint in top.detail
    assert top.panel_permission == "administrator"
    assert not tf.find(phrase, allowed=lambda e: not e.panel_permission)


def test_task_titles_are_plain():
    for task in tf.TASKS:
        shown = f"{task.title} {task.detail}"
        assert "_" not in shown and "subsystem" not in shown.lower(), task
        assert len(task.title) <= 80  # a button label


@pytest.mark.parametrize(
    "words,destination",
    [
        ("welcome settings", "settings:welcome"),
        ("games menu", "panel:games"),
        ("quiz settings", "settings:quiz"),
        ("moderation settings", "settings:moderation"),
        ("shop menu", "panel:economy"),
        ("bloons", "panel:btd6"),
        ("settings", "hub:settings"),
    ],
)
def test_the_word_menu_or_settings_does_not_decide_what_is_meant(words, destination):
    assert tf.find(words)[0].destination == destination


@pytest.mark.parametrize(
    "query", ["play a game", "block a word", "sell fish", "fish bait"]
)
def test_other_requests_are_not_rewritten_as_history(query):
    assert tf.search_terms(query) == tf.tokens(query)


def test_fishing_unavailable_does_not_offer_a_cast_or_game():
    assert tf.find("fish I caught", allowed=lambda e: e.subsystem != "fishing") == []


def test_unavailable_role_delete_never_suggests_message_purges():
    assert not tf.find("delete a role", allowed=lambda entry: entry.subsystem != "role")


@pytest.mark.parametrize(
    "query, title",
    [
        ("create a role", "Create a role"),
        ("hoe kan ik een rol aanmaken", "Create a role"),
        ("rename a role", "Rename or delete a role"),
        ("rol hernoemen", "Rename or delete a role"),
    ],
)
def test_role_actions_do_not_fall_back_to_channel_or_self_roles(query, title):
    assert tf.find(query)[0].title == title
    assert not tf.find(query, allowed=lambda entry: not entry.panel_permission)


@pytest.mark.parametrize(
    ("query", "action"),
    [
        ("let members choose games", "role_menu"),
        ("reaction roles", "role_reaction"),
        ("zelf rollen kiezen", "role_menu"),
        ("rollen bij binnenkomst", "settings:welcome"),
    ],
)
def test_role_setup_destinations(query, action):
    first = tf.find(query)[0]
    assert (first.action or first.destination) == action


@pytest.mark.parametrize(
    "query",
    [
        "I want members to subscribe to announcements",
        "Let members opt in to announcements",
        "I want members to choose which games they play",
        "Let members pick their games",
        "Laat leden zelf hun rollen kiezen",
        "Ik wil dat leden zelf hun games kunnen kiezen",
        "Hoe laat ik leden zelf een kleur kiezen?",
        "Leden laten kiezen voor meldingen",
        "Hoe maak ik een rollenmenu?",
    ],
)
def test_member_opt_ins_only_offer_the_authorized_role_editor(query):
    results = tf.find(query)
    assert [entry.action for entry in results] == ["role_menu"]
    assert results[0].panel_permission == "manage_roles"
    assert not tf.find(query, allowed=lambda entry: not entry.panel_permission)


@pytest.mark.parametrize(
    "query",
    [
        "Ik wil zelf een rol kiezen",
        "Leden kiezen een spel en spelen een quiz",
        "I want to play a game",
        "Which games do members play?",
        "I want members to play games",
        "Post an announcement",
        "Subscribe to announcements",
        "Let members choose games and play a quiz",
        "Give a temporary role and post an announcement",
    ],
)
def test_other_requests_are_not_rewritten_as_role_setup(query):
    assert tf.search_terms(query) == tf.tokens(query)


@pytest.mark.parametrize(
    "query",
    [
        "Let users select their gaming interests",
        "Let members choose their name colours",
        "Members should pick their notification preferences",
        "Let members choose pronouns",
        "Members can opt in to event notifications",
        "Let members pick events to participate in",
        "Create a verification role menu",
        "Find existing role menus",
    ],
)
def test_role_menu_intent_uses_the_same_permission_gate(query):
    results = tf.find(query)
    assert [entry.action for entry in results] == ["role_menu"]
    assert not tf.find(query, allowed=lambda entry: not entry.panel_permission)


@pytest.mark.parametrize(
    ("query", "title"),
    [
        ("assign a temporary role to a member", "Give a temporary role"),
        ("give someone a role for two hours", "Give a temporary role"),
        ("assign a role to a member", "Assign a role to a member"),
        ("create a new role", "Create a role"),
        ("reaction roles", "React to a message for roles"),
    ],
)
def test_staff_role_actions_are_not_self_service(query, title):
    entry = tf.find(query)[0]
    assert entry.title == title
    assert entry.panel_permission == "manage_roles"


@pytest.mark.parametrize(
    ("query", "destination"),
    [
        ("Welke rollen kan ik zelf kiezen?", "member:roles"),
        ("Welke rollen mag ik zelf kiezen?", "member:roles"),
        ("Hoe zet ik een rollenmenu klaar?", "panel:role"),
        ("Hoeveel munten heb ik?", "panel:economy"),
        ("Waar kan ik mijn baan veranderen?", "panel:economy"),
        ("Change my job", "panel:economy"),
        ("Ik wil mijn spullen zien", "panel:inventory"),
        ("Show my stuff", "panel:inventory"),
        ("Ik wil een avontuur met vrienden beginnen", "panel:adventure"),
        ("Ik wil met een vriend spelen. Hoe nodig ik die uit?", "panel:games"),
        ("Hoe verberg ik mezelf op het scorebord?", "member:preferences"),
        ("Mijn gegevens verwijderen", "member:preferences"),
    ],
)
def test_everyday_member_tasks(query, destination):
    assert _first(query) == destination


def test_personal_words_do_not_hide_a_second_request_or_grant_staff_access():
    assert "saldo" in tf.search_terms("mijn saldo en mijn spullen zien")
    assert tf.find("Hoe zet ik een rollenmenu klaar?", allowed=lambda e: not e.panel_permission) == []


@pytest.mark.parametrize("query, destinations", [
    ("Ik wil zelf een rol kiezen", ["member:roles"]),
    ("What can you do?", ["member:guide"]),
    ("How do I use SuperBot?", ["member:guide"]),
    ("Hoe werkt SuperBot?", ["member:guide"]),
    ("Wat kun je allemaal?", ["member:guide"]),
    ("Show my inventory and check my balance", ["panel:inventory", "panel:economy"]),
    ("Ik wil mijn saldo zien en mijn inventaris bekijken", ["panel:economy", "panel:inventory"]),
    ("Give a temporary role and show my items", ["panel:role", "panel:inventory"]),
    ("Ik wil rollen kiezen en mijn saldo zien en vissen", ["member:roles", "panel:economy", "panel:fishing"]),
    ("Ik wil rollen kiezen en mijn saldo zien", ["member:roles", "panel:economy"]),
    ("Hoe kan ik rollen geven en een kanaal maken?", ["panel:role", "panel:channel"]),
    ("Ik wil mijn saldo zien en vissen", ["panel:economy", "panel:fishing"]),
    ("Leden kiezen een spel en spelen een quiz", ["panel:role", "panel:quiz"]),
    ("Assign a temporary role and post an announcement", ["panel:role", "panel:server_management"]),
    ("Let members choose games and play a quiz", ["panel:role", "panel:quiz"]),
    ("Pick my roles and check my balance", ["member:roles", "panel:economy"]),
])
def test_distinct_help_actions(query, destinations):
    results = tf.find(query)
    assert [entry.destination for entry in results] == destinations
    assert tf.find(query, limit=1) == results[:1]
    for denied in destinations:
        assert tf.find(query, allowed=lambda e: e.destination != denied) == [
            e for e in results if e.destination != denied
        ]


def test_compound_help_filters_each_task_separately():
    query = "Assign a temporary role and post an announcement"
    assert not tf.find(query, allowed=lambda e: not e.panel_permission)
    assert [e.title for e in tf.find(query, allowed=lambda e: e.panel_permission == "manage_roles")] == ["Give a temporary role"]
    assert [e.destination for e in tf.find("Leden kiezen een spel en spelen een quiz", allowed=lambda e: not e.panel_permission)] == ["panel:quiz"]
    assert len(tf.find("Mijn saldo zien en mijn saldo bekijken")) == 1
    assert not tf.find("Ik wil geen rollen kiezen en mijn saldo zien")


@pytest.mark.parametrize("query", [
    "rollen beheren", "Hoe kan ik een rol beheren?", "Ik wil de rollen beheren",
    "Hoe beheer ik rollen?", "Waar beheer ik de rollen?",
])
def test_dutch_role_management_uses_english_staff_gate(query):
    results = tf.find(query)
    assert results == tf.find("manage roles")
    assert [(e.destination, e.panel_permission) for e in results] == [
        ("panel:role", "manage_roles")
    ]
    assert not tf.find(query, allowed=lambda e: not e.panel_permission)


def test_dutch_role_management_preserves_second_task_and_member_intent():
    query = "Rollen beheren en vissen"
    assert [e.destination for e in tf.find(query)] == ["panel:role", "panel:fishing"]
    assert [e.destination for e in tf.find(query, allowed=lambda e: not e.panel_permission)] == ["panel:fishing"]
    assert tf.find("Welke rollen kan ik zelf kiezen?")[0].destination == "member:roles"
    assert not tf.find("Ik wil geen rollen beheren en vissen")
