"""The ready-made lists: they save as they are, catch what they should, and little else."""

from __future__ import annotations

import pytest

from services import word_lists
from services.ready_word_lists import READY, ready_for
from utils.text_obfuscation import matcher_for

BY_KEY = {one.key: one for one in READY}

#: Ordinary words, names and sentences near a word on one of the lists.
STAYS = (
    "Nigeria and Niger are countries, Pakistan too",
    "a niggardly sum, a denigrating word, he sniggered",
    "a chink in the armour, my Maine Coon, Dick van Dyke",
    "Benedict Cumberbatch, Sean Cummings, Scunthorpe, cum laude",
    "assassin class, bass, cocktail, analysis, canal, therapist, grape, spice",
    "a fickle friend, Charles Dickens, prickly pear, shiitake, Hello",
    "milfoil, Milford, peninsula, title, titan, competition",
    "Ik ga even douchen, de douche is vrij. Dick komt ook.",
    "Mijn oma heeft kanker. Vroeger had je tering en tyfus.",
    "De lamp flikkert, het kuthout ligt bij de eikel, de kikker en de teef",
    "een slot, slecht weer, rotweer, neus, neuriën, huren, hoera, trui",
    "Hurra, der Hurrikan! Der Hund wedelt mit dem Schwanz. Arschäologie",
    "eine Schlampigkeit, das Mist, wischen, ein Fink, die Ficht",
    "un poco damnificado, le pissenlit, prendre une douche",
    "I got a free gift from a friend, the first 10 people get a role, Nitro is nice",
    "LUL that was funny",
    "I have 900k coins and 600k views, wait 45s, my Samsung A55 costs 455",
    "Kike Hernandez hit a homer, spic and span, a game of craps, prick your finger",
    "rule 34: no spam. Blue tits in the garden, a fag end",
    "Jag fick ett brev. Das Ass im Ärmel, Herr Ficker",
)


@pytest.mark.parametrize("one", READY, ids=lambda one: one.key)
def test_a_list_can_be_saved_as_it_is(one):
    assert word_lists.checked_words(one.words) == list(one.words)
    assert not any(word_lists.is_broad(word) for word in one.words)
    assert len("\n".join(one.words)) <= 4000  # one text field in Discord
    assert len(one.name) <= word_lists.MAX_NAME_LENGTH and len(one.about) <= 100


def test_every_list_is_there_once():
    assert len(BY_KEY) == len(READY) == len({one.name.casefold() for one in READY})
    assert len(READY) < 25  # with "An empty list" in one menu


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize("one", READY, ids=lambda one: one.key)
def test_ordinary_words_stay(one, strict):
    matcher = matcher_for(one.words)
    caught = {text: matcher.find(text, strict=strict) for text in STAYS}
    assert {t for t, hit in caught.items() if hit} == set()


@pytest.mark.parametrize(
    ("key", "text"),
    [
        ("swearing_en", "what the FUCKING hell"),
        ("swearing_nl", "wat een klootzakken"),
        ("swearing_nl", "jij kankerlijer"),
        ("swearing_nl", "stelletje kutwijven, godverdomse"),
        ("swearing_en", "damnit"),
        ("swearing_de", "so eine Scheiße"),
        ("swearing_de", "Scheißegal"),
        ("swearing_de", "ihr Arschloecher"),
        ("slurs", "kutmarokkanen"),
        ("swearing_de", "du Arschlöcher"),
        ("slurs", "you faggots"),
        ("sexual", "send nudes"),
        ("scams", "Hey @everyone FREE NITRO here"),
    ],
)
def test_what_it_is_for_is_caught(key, text):
    for strict in (False, True):
        assert matcher_for(BY_KEY[key].words).find(text, strict=strict)


def test_a_list_that_is_here_is_not_offered_again():
    offered = [one["name"] for one in ready_for(["SLURS", "Mine"])]
    assert "Slurs" not in offered and len(offered) == len(READY) - 1
