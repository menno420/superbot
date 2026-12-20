# 2026-12-20 — counting: number emoji (🕑0️⃣ = 20)

> **Status:** `complete`
> **Run type:** feature build · owner-directed live

- **📊 Model:** opus-5 · low · feature build
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXW1FMs3RzBk9JiMYVS](https://claude.ai/code/session_01QRypXW1FMs3RzBk9JiMYVS)

## Previous-session review

`.sessions/2026-12-20-count-refresh.md` (sb #2479) added `!count_refresh`; parsing untouched.

## Order

Owner, live: the counting cog should recognise emotes that depict numbers — e.g.
"🕑0️⃣" should count as 20; the existing parser is not good enough.

## What was done

Measured first: before this change `🕑0️⃣`, bare keycaps `2⃣0⃣`, `💯`, `①⑨`, `⑳`, `２０`,
`5²`, `🥇` and custom emotes all parsed to `None` (rejected).

`parsing.normalize_number_symbols` now runs before tokenising and rewrites symbols to
bare digits, so adjacent ones compose like typed digits:

- keycaps with or without VS16 (`2️⃣` / `2⃣`), 🔟
- clock faces as their hour (🕐…🕛 = 1…12; half-hour faces read as the hour)
- 💯 = 100, 🥇🥈🥉 = 1/2/3
- circled / parenthesised / full-width digits and Roman-numeral characters via NFKC
  (`⑳`, `⒇`, `２０`, `Ⅻ`)
- superscripts as powers (`5²` = 25, expanded to `**` so `5² + 1` = 26)
- Discord custom emotes by name (`<:twenty:…>` = 20, `<:num_5:…>` = 5)

Non-number emoji (🍕, `<:pepe:…>`) are still rejected.

## Verification

Full suite 14031 passed, 49 skipped, 2 xfailed; ruff, mypy and check_architecture clean.
`tests/unit/cogs/test_counting_number_emoji.py` pins every case above. Codex round 1 (`d1aa641`): two P2s — NFKC turned `⑴`/`⒇` into parenthesised digits and `Ⅹ` into the letter X, and `^` gave superscripts XOR precedence (`5² + 1` = 125); fixed in `6d1b05a` (glyphs by `unicodedata.numeric` before NFKC; `**`), with the reported inputs added as tests. Codex round 2 on `6d1b05a`: clean. Not tried in Discord yet.

## 💡 Session idea

Let the bot react with the parsed value when the message was emoji-only, so players see
"🕑0️⃣ → 20" was understood.

## Not done / owner calls

- Spaced emoji still add, like spaced digits always have: `1️⃣ 0️⃣` is 1 + 0 = 1, not 10.
