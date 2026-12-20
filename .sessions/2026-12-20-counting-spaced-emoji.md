# 2026-12-20 — counting: spaced number emoji (2️⃣ 0️⃣ = 20)

> **Status:** `complete`
> **Run type:** runtime bugfix · owner-directed live

- **📊 Model:** opus-5 · low · runtime bugfix
- **📍 Venue:** cloud-container
- **🔗 Session:** [session_01QRypXW1FMs3RzBk9JiMYVS](https://claude.ai/code/session_01QRypXW1FMs3RzBk9JiMYVS)

## Previous-session review

`.sessions/2026-12-20-counting-number-emoji.md` (sb #2480) added number emoji; the owner
found `🕑0️⃣` counted but `2️⃣0️⃣` did not.

## Order

Owner, live: "Mixed with the clock it counts but 2️⃣0️⃣ did not count."

## What was found

Production log (Railway, deployment of `f49620f`, 18:53:46Z):
`AUTO_DELETE:COUNTING.INVALID … incorrect count! The next number should be 20.` So the
message parsed, but to a number other than 20. The raw text is not logged and the message
was deleted, so the exact characters are unknown. The likely cause is Discord's emoji picker,
which inserts a space after each emoji: `2️⃣ 0️⃣` was parsed as 2 + 0 = 2.

## What was done

- Whitespace between two number symbols is dropped before parsing (keycaps, 🔟, 💯, clock
  faces, circled/dingbat digits, digit-named custom emotes): `2️⃣ 0️⃣` = 20,
  `1️⃣ 0️⃣ 0️⃣` = 100. Typed digits keep the old rule (`2 0` is still 2).
- Zero-width space/joiner, word joiner and text-presentation selectors are stripped.
- Rejected counts are now logged with their raw text (escaped, 80 chars), so the next
  misread symbol can be diagnosed from the log instead of guessed.

## Verification

Full suite 14043 passed, 49 skipped, 2 xfailed; ruff, mypy and check_architecture clean.
New cases in `tests/unit/cogs/test_counting_number_emoji.py`. Codex round 1 on `575413d`: clean.

## 💡 Session idea

A `!count_parse <text>` staff command that shows what the parser reads, for debugging in
the server.

## Not done / owner calls

- If `2️⃣0️⃣` still fails after deploy, the new log line shows the exact characters.
