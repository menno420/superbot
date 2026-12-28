"""Ready-made word lists: a start for a list of the server's own.

Nothing here filters by itself. A person looks at the words, changes them and saves, and
from then on it is a list like any other (:mod:`services.word_lists`). A later change here
never reaches a list that a server already has.

What goes in: words that are nearly always meant that way. Out: an ordinary word, name or
word in another language with the same spelling ("kut" is in, "eikel" and "Schwanz" are
not). Digits count too: with hidden spellings on, "900k" reads as "gook". A star only where every longer word is meant too.
``tests/unit/services/test_ready_word_lists.py`` keeps a list of words that must stay.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from services.swearjar_config import DEFAULT_WORDS

#: Fine to count in a jar, too wide to remove: "douche" is a shower in Dutch and French,
#: Dick is a name, "damnificar" is Spanish, "pissenlit" a flower, "craps" a game, you
#: prick a finger, and with hidden spellings on "A55" and "45s" read as "ass".
_TOO_WIDE = {"ass", "crap", "damn*", "dick", "douche*", "goddamn*", "piss*", "prick"}
_INSTEAD = (
    *("damn", "damned", "damnit", "douchebag*", "goddamn", "goddamned", "goddamnit"),
    *("piss", "pissed", "pisses", "pissing", "pissoff"),
)


@dataclass(frozen=True)
class ReadyList:
    """One list to start from; ``about`` (100 letters at most) helps to choose."""

    key: str
    name: str
    about: str
    words: tuple[str, ...]


def _words(text: str) -> tuple[str, ...]:
    return tuple(sorted(" ".join(word.split()) for word in text.split(",")))


READY: tuple[ReadyList, ...] = (
    ReadyList(
        "swearing_en",
        "Swearing (English)",
        "Common English swear words.",
        tuple(sorted({*DEFAULT_WORDS, *_INSTEAD} - _TOO_WIDE)),
    ),
    ReadyList(
        "swearing_nl",
        "Swearing (Dutch)",
        "Common Dutch swear words. An illness only counts as part of an insult. Danish: take out slet.",
        _words(
            """
            godver, godverd*, gvd, geneukt, hoer, hoeren, hoerenjong*,
            hoerenkind*, hoerenzoon*, hoerejong*, hoerezoon*, kankerhond*, kankerwijven*,
            kutwijven*, neukte, neukten, optiefen, pokkewijven*, rotwijven*,
            teringwijven*, tyfuswijven*, kankerhoer*, kankerkind*, kankerkop*, kankerlijer*,
            kankermongool*, kankerwijf*, kankerzooi, klootviool*, klootzak*, klote,
            klotezooi, kolerelijer*, kut, kuthoer*, kutkind*, kutkop*, kutwijf*, kutzooi,
            lulhannes*, neuk, neuken, neukt, opgekankerd, opkankeren, optyfen,
            pleurislijer*, pokkewijf*, rotwijf*, rotzak*, schijtlijster*, slappe lul,
            slet, sletten, sletje*, teringhoer*, teringlijer*, teringwijf*, trut, trutten,
            tyfushoer*, tyfuslijer*, tyfuswijf*, vuile lul
            """
        ),
    ),
    ReadyList(
        "swearing_de",
        "Swearing (German)",
        "Common German swear words.",
        _words(
            """
            arsch, arschgeige*, arschgesicht*, arschloch*, arschlöcher*, dreckskerl*,
            drecksau, arschloecher*, beschissen*, ficken, fickst, fickt, fick deine,
            fick dich, hurensoehne*, miststueck*, fotze*, gefickt*, hackfresse*,
            hure, hurensohn*, hurensöhne*, kacke, miststück*, mistkerl*, scheiss*,
            scheiß*, schlampe*, verfickt*, verpiss*,
            wichser*, wixer*, wixxer*
            """
        ),
    ),
    ReadyList(
        "slurs",
        "Slurs",
        "Hateful words in English, Dutch and German. For French, take out retard: there it "
        "means late.",
        _words(
            """
            beaner*, chinaman, ching chong, faggot*, jigaboo*, nigga,
            niggaz, nigger*, paki, porch monkey*, raghead*, retard, retarded, sandnigger*,
            shemale*, towelhead*, trannies, tranny, wetback*, zipperhead*,
            geitenneuker*, kankerflikker*, kankerhomo*, kankerjood, kankerjoden,
            kankermarokk*, kankerneger*, kankerturk*, kutmarokk*, kutneger*,
            roetmop*, spleetogen, spleetoog, zandneger*,
            judensau*, kanake, kanaken, schlitzauge*, schwuchtel*
            """
        ),
    ),
    ReadyList(
        "sexual",
        "Sexual words",
        "Words about sex, for a server where that does not belong.",
        _words(
            """
            anal, blow job, blowjob*, boobs, cocksucker*, creampie*, cumshot*, dildo*,
            gangbang*, handjob*, hentai, horny, jerk off, jerking off, masturbat*, milf,
            nudes, onlyfans, orgasm*, penis, porn, pornhub, porno, pornstar*, pussies,
            pussy, rule34, titties, vagina, xvideos
            """
        ),
    ),
    ReadyList(
        "scams",
        "Gift and money scams",
        "Phrases of hacked accounts, such as free Nitro. A warning with those words goes too.",
        _words(
            """
            claim your gift, claim your nitro, claim your prize, crypto giveaway*,
            double your bitcoin, double your crypto, free discord nitro, free nitro,
            free robux, free steam gift*, free v-bucks, free vbucks,
            help 10 people earn, help 20 people earn, leaked onlyfans, nitro for free,
            onlyfans leak*, robux for free, v-bucks for free, vbucks for free
            """
        ),
    ),
)


def ready_for(names: Iterable[str]) -> list[dict[str, Any]]:
    """The lists to offer to a server that already has lists with these *names*."""
    taken = {name.casefold() for name in names}
    return [
        {
            "key": one.key,
            "name": one.name,
            "about": one.about,
            "words": list(one.words),
        }
        for one in READY
        if one.name.casefold() not in taken
    ]


__all__ = ["READY", "ReadyList", "ready_for"]
