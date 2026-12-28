"""Integer USD estimates shared with the usage meter. No billing credentials."""

from dataclasses import dataclass

VERSION = "2026-12-28.1"
# Nano-USD per fresh, cache read, default write (Claude 5m, GPT 30m), total output.
RATES = {
    ("openai", "gpt-4o-mini"): (150, 75, 0, 600),
    ("openai", "gpt-4o-mini-2024-07-18"): (150, 75, 0, 600),
    ("openai", "gpt-5.4-mini"): (750, 75, 0, 4500),
    ("anthropic", "claude-haiku-4-5-20251001"): (1000, 100, 1250, 5000),
    ("anthropic", "claude-haiku-4-5"): (1000, 100, 1250, 5000),
    ("anthropic", "claude-sonnet-4-6"): (3000, 300, 3750, 15000),
}
# Short requests only. Never apply this table to aggregate rows spanning tiers.
_SHORT = {
    ("anthropic", "claude-sonnet-5-6"): (2000, 100, 2500, 10000),
    ("anthropic", "claude-haiku-5-5"): (100, 10, 125, 500),
    ("openai", "gpt-6-luna"): (100, 10, 125, 500),
    ("openai", "gpt-6.1-terra"): (1000, 50, 1250, 5000),
    ("openai", "gpt-6.2-sol"): (2000, 100, 2500, 10000),
    ("openai", "gpt-6.3-astra"): (8000, 400, 10000, 40000),
}


# Direct standard text only. Long rates apply to the entire submission,
# including reads, default-lifetime writes and output. See ai-answer-levels.md.
_WINDOWS = {
    ("anthropic", "claude-haiku-4-5"): 200_000,
    ("anthropic", "claude-haiku-4-5-20251001"): 200_000,
    **{key: 1_050_000 if key[0] == "openai" else 1_000_000 for key in _SHORT},
}
_LONG = {
    ("anthropic", "claude-haiku-5-5"): (100_000, (500, 50, 625, 2500)),
    **{
        key: (272_000, (2 * fresh, 2 * read, 2 * write, 3 * output // 2))
        for key, (fresh, read, write, output) in _SHORT.items()
        if key[0] == "openai"
    },
}


_RECEIPT_WINDOWS = {
    **_WINDOWS,
    ("openai", "gpt-4o-mini"): 128_000,
    ("openai", "gpt-4o-mini-2024-07-18"): 128_000,
}


def rates_for(key: tuple[str, str], inputs: int) -> tuple[int, int, int, int] | None:
    if inputs > _RECEIPT_WINDOWS.get(key, 100_000):
        return None
    tier = _LONG.get(key)
    if tier and inputs > tier[0]:
        return tier[1]
    return RATES.get(key) or _SHORT.get(key)


def lab_ceiling(provider: str, model: str, output: int) -> int:
    """Standard text requests, default cache TTL, worst tier, in micro-USD."""
    if type(output) is not int or not 1 <= output <= 1024:
        raise ValueError("unverified output cap")
    if (provider, model) == ("openai", "gpt-4o-mini"):
        # Synthetic classifier control only. Full 128k window at fresh rates.
        fresh, _, _, generation = RATES[(provider, model)]
        return (128_000 * fresh + output * generation + 999) // 1000
    return text_ceiling(provider, model, output)


def text_ceiling(provider: str, model: str, output: int) -> int:
    """Full input window plus capped generation. No media or hosted tools."""
    key = (provider, model)
    if type(output) is not int or not 1 <= output <= 4096:
        raise ValueError("unverified output cap")
    window = _WINDOWS.get(key)
    if window is None:
        raise ValueError("unverified model")
    rates = rates_for(key, window)
    if rates is None:
        raise ValueError("unverified tier")
    write, generation = max(rates[:3]), rates[3]
    return (window * write + output * generation + 999) // 1000


@dataclass(frozen=True)
class Units:
    """Disjoint token counts. Output already includes reasoning."""

    fresh: int
    read: int
    write: int
    output: int
    reasoning: int = 0


def quote(
    provider: str,
    model: str,
    units: Units,
    *,
    fees_nano: tuple[int, ...] = (),
) -> int | None:
    """Round once per attempt. Pass verified, extended tool/media fees only."""
    counts = (units.fresh, units.read, units.write, units.output)
    if any(type(n) is not int or n < 0 for n in (*counts, units.reasoning, *fees_nano)):
        return None
    if units.reasoning > units.output:
        return None
    key = (provider, model)
    rates = rates_for(key, sum(counts[:3]))
    if not rates or (units.write and not rates[2]):
        return None
    total = sum(n * rate for n, rate in zip(counts, rates, strict=True))
    return (total + sum(fees_nano) + 999) // 1000
