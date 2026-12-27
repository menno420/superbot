"""Speech styles against real chat: readable, varied, and still the same message.

One corpus for every style. The properties below are what "keep the meaning"
means here; the examples at the end pin the tone.
"""

from __future__ import annotations

import re

import pytest

from utils.speech_engine import MAX_MESSAGE_LEN, STRENGTHS
from utils.speech_styles import STYLE_KEYS, find_style, rewrite_scored

# ruff: noqa: S101

CORPUS = (
    "Wait for me, I'll be there in 5 minutes",
    "ok",
    "gg",
    "no",
    "why?",
    "No idea what you mean",
    "no, I can't come tomorrow",
    "Hello everyone! How are you today?",
    "I don't know where Rose put the keys",
    "Stop! That's not funny.",
    "Is the bus stop on the left or right?",
    "My friend has an awesome idea",
    "Can you send me 20 dollars before 8pm?",
    "Thanks for the help, that was really nice of you",
    "I'm going home, see you tomorrow",
    "Don't worry, you didn't break anything",
    "I love this game so much",
    "We never agreed to that",
    "Good luck with your exam!",
    "I think the boss is very tired",
    "HELLO MY FRIEND",
    "it's not your fault",
    "What time is it?",
    "I'll bring food and coffee for the team",
    "My grandma died last night",
    "the police never found the money",
    "let's go",
    "good morning",
    "He stole my idea and I'm not happy about it",
    "Are you ready to play?",
    "Is Mark coming?",
    "You’re the best, don’t forget it",
    "Everyone is waiting for you",
    "please help me with this problem",
    "I was sailing all morning",
    "We need 3 more players and 2 friends, meet at 21:30",
    "It costs 5 dollars, not 50",
    "first line of my plan\nsecond line, for you",
)

PROTECTED_ONLY = (
    "https://example.com/you/are/my/friend",
    "<@123> <@&456> <#789>",
    "`you are my friend`",
    "```\nhello my friend\n```",
    "<:hello:999> <a:friend:998> :friend:",
    "<t:1700000000:R> <t:1700000000>",
    "</help:123456> <id:customize>",
    "hello.friend@example.com",
    "youtube.com/my/friend my_friend_v2.txt",
    "@everyone @friend",
    "!balance /help",
    "> hello my friend",
    "12:30 10pm 2nd",
    "🎉🎉",
    "...",
)

EVERY = pytest.mark.parametrize("style", STYLE_KEYS)
_NEGATION = re.compile(r"\b(?:not|never|\w+n['’]t|ny?ot|nyevew)\b", re.IGNORECASE)


def _all(style: str):
    for text in CORPUS:
        for strength in STRENGTHS:
            yield text, strength, rewrite_scored(style, text, strength)[0]


def test_the_corpus_is_big_enough():
    assert len(set(CORPUS)) >= 30


@EVERY
def test_same_message_same_result(style):
    assert list(_all(style)) == list(_all(style))


@EVERY
@pytest.mark.parametrize("strength", STRENGTHS)
@pytest.mark.parametrize("text", PROTECTED_ONLY)
def test_a_message_of_only_protected_parts_is_left_alone(style, strength, text):
    assert rewrite_scored(style, text, strength) == (text, 0)


@EVERY
def test_protected_parts_survive_inside_a_sentence(style):
    for strength in STRENGTHS:
        for part in PROTECTED_ONLY[:-2]:
            if part.startswith("> "):
                continue
            out, _ = rewrite_scored(style, f"hello my friend {part} please", strength)
            assert part in out


@EVERY
def test_numbers_stay_with_what_they_count(style):
    for text, _, out in _all(style):
        numbers = re.findall(r"\d[\d:]*\w*", text)
        # A uwu face (":3", "x3") may follow the message.
        assert re.findall(r"\d[\d:]*\w*", out)[: len(numbers)] == numbers
    for strength in ("light", "standard") if style == "uwu" else STRENGTHS:
        out, _ = rewrite_scored(style, "It costs 5 coins and 20 minutes", strength)
        assert "5 coins" in out and "20 minutes" in out


@EVERY
def test_a_no_stays_a_no(style):
    for text, strength, out in _all(style):
        assert len(_NEGATION.findall(out)) == len(_NEGATION.findall(text)), (
            strength,
            text,
            out,
        )


@EVERY
def test_questions_stay_questions_and_lines_stay_lines(style):
    for text, _, out in _all(style):
        # ", see?" is a closing line, only ever after a statement.
        assert out.removesuffix(", see?").count("?") == text.count("?")
        assert out.count("\n") == text.count("\n")
        if style != "uwu" and text.endswith("?"):
            assert out.endswith("?")


@pytest.mark.parametrize("style", ["pirate", "gangster"])
def test_names_are_not_translated(style):
    for name in ("Rose", "Mark", "Buddy", "Captain Friend", "Boss"):
        for strength in STRENGTHS:
            out, _ = rewrite_scored(style, f"I saw {name} at the shop today", strength)
            assert name in out


@pytest.mark.parametrize("style", ["pirate", "gangster"])
def test_words_with_another_meaning_are_left(style):
    """The old lists said "starboard" for "you're right" and "head" for a bathroom."""
    for text, kept in (
        ("you are right about that", "right"),
        ("he left the bathroom", "left the bathroom"),
        ("the bus stop is here", "bus stop"),
        ("no idea", "no idea"),
        ("I can wait here", "wait here"),
        ("leave it as it is", "leave it"),
    ):
        for strength in STRENGTHS:
            assert kept in rewrite_scored(style, text, strength)[0].replace("th' ", "the ")


@EVERY
def test_no_joke_under_sad_news(style):
    for strength in STRENGTHS:
        text = "hello my friend, my dog died and I am so sad today"
        out, _ = rewrite_scored(style, text, strength)
        assert out[-5:].strip(" .").lower() in ("today", "oday")


EVERYDAY = (
    "You're right, the bathroom is on the left. ok?",
    "I need to go to the store later",
    "What time does the movie start?",
    "Can you help me with my homework?",
    "I just finished my work",
    "Who wants to play a round?",
    "See you tomorrow",
    "This is so funny",
    "Are you going to school tomorrow?",
    "I forgot my keys at home 😂",
    "Mark is here now",
)


@EVERY
@pytest.mark.parametrize("strength", ["light", "standard"])
@pytest.mark.parametrize("text", EVERYDAY)
def test_a_locked_member_always_sounds_locked(style, text, strength):
    """Live on 2026-12-22: under a gangster lock most messages came out as typed."""
    out, score = rewrite_scored(style, text, strength)
    assert out != text and score
    assert out.count("?") - out.endswith(", see?") == text.count("?")


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("idk maybe later", "I've not a clue, maybe later"),
        ("idk why", "I've not a clue why"),
        ("idk", "I've not a clue"),
        ("idk, maybe", "I've not a clue, maybe"),
        ("brb in 5", "back before the tide turns in 5"),
    ],
)
def test_shorthand_is_a_sentence_of_its_own(text, said):
    assert said in rewrite_scored("pirate", text)[0]


@EVERY
def test_a_sentence_without_a_word_to_swap_keeps_its_name_and_its_sadness(style):
    # Pig Latin changes the first word too: a name there looks like any other word.
    text = "Now Mark is here" if style == "piglatin" else "Mark is here now"
    assert "Mark" in rewrite_scored(style, text)[0]
    sad = "Her funeral is at noon"
    assert rewrite_scored("gangster", sad) == (sad, 0)


def test_no_catchphrase_is_used_all_the_time():
    """Openings and closings come and go, and not always the same one."""
    for style in ("pirate", "gangster"):
        ends = [
            rewrite_scored(style, f"my friend {w} has a plan for the money")[0]
            for w in "one two three four five six seven eight nine ten red blue".split()
        ]
        plain = [e for e in ends if re.search(r"(?:gold|dough)$", e)]
        assert 2 <= len(plain) <= 11
        assert len({e.rsplit(" ", 2)[-1] for e in ends if e not in plain}) >= 2


def test_gangster_is_film_slang_not_an_accent():
    for _, _, out in _all("gangster"):
        assert not re.search(
            r"\b(?:dese|dem|dose|youse|fuhged\w*|capisce|\w+in')(?!\w)", out, re.I
        )


def test_nothing_is_swapped_twice():
    # "hi guys" → "ahoy, me hearties"; the "me" and "hearties" stay put.
    assert rewrite_scored("pirate", "hi guys")[0] == "ahoy, me hearties"
    assert rewrite_scored("gangster", "a friend")[0] == "a pal"


def test_a_and_an_follow_the_new_word():
    assert "a grand" in rewrite_scored("pirate", "it was an awesome night")[0]
    assert "a swell" in rewrite_scored("gangster", "it was an awesome night")[0]


@EVERY
def test_a_result_over_the_limit_gives_the_original_back(style):
    text = ("very lovely police problem " * 90)[: MAX_MESSAGE_LEN - 1]
    for strength in STRENGTHS:
        out, score = rewrite_scored(style, text, strength)
        assert len(out) <= MAX_MESSAGE_LEN
        assert score or out == text


def test_an_unknown_strength_reads_as_standard():
    text = "Thanks, my friend"
    assert rewrite_scored("pirate", text, "loud") == rewrite_scored("pirate", text)


def test_styles_are_found_by_key_or_name():
    assert find_style(" PIRATE ") == "pirate"
    assert find_style("UwU") == "uwu"
    assert find_style("2") is None


@pytest.mark.parametrize(
    ("style", "strength", "text", "said"),
    [
        ("pirate", "light", CORPUS[0], "Hold fast, mateys! I'll be there in 5 minutes"),
        ("gangster", "light", CORPUS[0], "Hold up, pals. I'll be there in 5 minutes"),
        ("pirate", "standard", "Stop! That's not funny.", "Avast! That's not funny."),
        ("pirate", "standard", "why?", "why be that?"),
        ("gangster", "standard", "why?", "why's that, pal?"),
        ("pirate", "standard", "no", "nay"),
        ("gangster", "standard", "no", "no dice"),
        ("pirate", "standard", "What time is it?",
         "Speak up, sailor: what time is it?"),
        ("uwu", "standard", "please help me with this problem",
         "pwease help me with dis pwobwem"),
        ("uwu", "strong", "gg", "gg"),
    ],
)
def test_the_tone(style, strength, text, said):
    assert rewrite_scored(style, text, strength)[0] == said
