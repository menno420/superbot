"""Swear jar policy — the config read model for the swear jar subsystem.

Mirrors :mod:`services.uwulock_config`: canonical defaults (shared with the
:class:`SettingSpec` declarations in ``cogs/swearjar/schemas.py``), a frozen
read model and :func:`load_policy`. Top-level imports are stdlib only; the one
cross-package import is function-local.

Which words count: the jar keeps **its own** word list and only counts — it
never deletes. The prohibited-words filter (cleanup, pipeline order 10)
deletes a banned word before the jar's stage (order 35) sees the message, so
a word on both lists is removed, not counted.
"""

from __future__ import annotations

from dataclasses import dataclass, field

SUBSYSTEM = "swearjar"

# Off until a server turns it on.
DEFAULT_ENABLED = False

# Count the built-in list below (on) plus the server's own extra words.
DEFAULT_USE_DEFAULT_WORDS = True
DEFAULT_EXTRA_WORDS = ""

# Coins taken per counted word. 0 = no fine: the jar only counts.
DEFAULT_FINE = 0
MIN_FINE = 0
MAX_FINE = 1000

# React with the jar emoji on a message that was counted.
DEFAULT_REACT = True

# One message adds at most this many to the jar (a pasted wall of swearing
# counts, but cannot add hundreds at once).
MAX_HITS_PER_MESSAGE = 10

# The extra-words setting: comma-separated, each word 2–32 characters.
MAX_EXTRA_WORDS = 50
MIN_WORD_LEN = 2
MAX_WORD_LEN = 32

JAR_EMOJI = "\U0001fad9"  # 🫙

# The built-in list: common English swearing, no slurs (those belong on the
# prohibited-words list, which deletes). A trailing ``*`` also matches longer
# words that start with it (``fuck*`` → ``fucking``); without it only the word,
# its plural and its possessive match. Chosen to avoid ordinary words: no bare
# ``dick`` stem (``dickens``), ``prick`` stem (``prickly``) or ``hell``.
DEFAULT_WORDS: tuple[str, ...] = (
    "fuck*",
    "motherf*",
    "shit*",
    "bullshit*",
    "bitch*",
    "ass",
    "asshole*",
    "dumbass*",
    "jackass*",
    "bastard*",
    "damn*",
    "dammit",
    "goddamn*",
    "crap",
    "crappy",
    "dick",
    "dickhead*",
    "piss*",
    "prick",
    "cunt*",
    "wanker*",
    "bollocks",
    "douche*",
    "wtf",
    "stfu",
)


def parse_extra_words(raw: object) -> tuple[str, ...]:
    """Split the extra-words setting into clean, de-duplicated words.

    Lenient (the read side): blanks and out-of-range entries are skipped.
    :func:`validate_extra_words` is the strict write-side check.
    """
    if not isinstance(raw, str):
        return ()
    seen: dict[str, None] = {}
    for part in raw.split(","):
        word = part.strip().lower()
        if len(word.rstrip("*")) >= MIN_WORD_LEN and len(word) <= MAX_WORD_LEN:
            seen.setdefault(word, None)
    return tuple(seen)[:MAX_EXTRA_WORDS]


def validate_extra_words(value: object) -> None:
    """Raise ``ValueError`` unless ``value`` is a valid extra-words list."""
    from utils.text_obfuscation import normalized_entry

    if not isinstance(value, str):
        raise ValueError(f"expected text, got {value!r}")
    parts = [p.strip() for p in value.split(",") if p.strip()]
    if len(parts) > MAX_EXTRA_WORDS:
        raise ValueError(f"at most {MAX_EXTRA_WORDS} words")
    for part in parts:
        bare = part.rstrip("*")
        if not (len(bare) >= MIN_WORD_LEN and len(part) <= MAX_WORD_LEN):
            raise ValueError(
                f"{part!r}: each word must be {MIN_WORD_LEN}–{MAX_WORD_LEN} characters",
            )
        clean, open_ended = normalized_entry(part)
        if open_ended and len(clean.strip()) < MIN_WORD_LEN:
            raise ValueError(
                f"{part!r}: too short for a '*'; it would count every word"
            )
        if "*" in bare:
            raise ValueError(f"{part!r}: '*' is only allowed at the end of a word")


@dataclass(frozen=True)
class SwearJarPolicy:
    """Resolved swear jar behaviour for one guild."""

    enabled: bool = DEFAULT_ENABLED
    use_default_words: bool = DEFAULT_USE_DEFAULT_WORDS
    extra_words: tuple[str, ...] = field(default_factory=tuple)
    fine: int = DEFAULT_FINE
    react: bool = DEFAULT_REACT

    @property
    def words(self) -> tuple[str, ...]:
        """Every word the jar counts, built-in first, without duplicates."""
        base = DEFAULT_WORDS if self.use_default_words else ()
        return tuple(dict.fromkeys((*base, *self.extra_words)))


async def load_enabled(guild_id: int) -> bool:
    """Just the master switch — the message hot path reads this first."""
    from services.settings_resolution import resolve_value

    return bool(await resolve_value(guild_id, SUBSYSTEM, "enabled", DEFAULT_ENABLED))


async def load_policy(guild_id: int) -> SwearJarPolicy:
    """Load the effective :class:`SwearJarPolicy` for ``guild_id``."""
    from services.settings_resolution import resolve_value

    async def value(name: str, default: object) -> object:
        return await resolve_value(guild_id, SUBSYSTEM, name, default)

    return SwearJarPolicy(
        enabled=bool(await value("enabled", DEFAULT_ENABLED)),
        use_default_words=bool(
            await value("use_default_words", DEFAULT_USE_DEFAULT_WORDS),
        ),
        extra_words=parse_extra_words(await value("extra_words", DEFAULT_EXTRA_WORDS)),
        fine=int(await value("fine", DEFAULT_FINE)),  # type: ignore[call-overload]
        react=bool(await value("react", DEFAULT_REACT)),
    )
