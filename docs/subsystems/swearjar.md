# Swear jar subsystem — folio

> **Status:** `living-ledger` (area index). Source + `docs/current-state.md` win.
> **Last updated:** 2026-12-21 (built — owner-directed: *"see if we can add some
> different features like the swear jar"*).

## What & where

The swear jar **counts each member's swearing per server**. When the jar is on,
every message is checked against the jar's words; each swear goes in the jar: the
member's count goes up, the message gets a 🫙 reaction, and — only when the server
sets a fine — the member pays that many coins per word into the jar. `/swearjar`
shows the server total, the top ten swearers and your own count.

- **DB:** `disbot/utils/db/swearjar.py` + migration `disbot/migrations/106_swear_jar.sql`
  (`swear_jar`: per-member `swears` + `coins`, PK `guild_id, user_id`).
- **Service (the only write seam):** `disbot/services/swearjar_service.py` —
  `count_swears` / `record` / `reset`, plus the read side (`totals`, `leaderboard`,
  `member`). Emits `swearjar.counted` / `swearjar.reset`; `reset` is audited.
- **Config read model:** `disbot/services/swearjar_config.py` over the `swearjar_*`
  KV settings (`disbot/utils/settings_keys/swearjar.py`); schema in
  `disbot/cogs/swearjar/schemas.py`. The built-in word list lives here.
- **Matcher:** `utils.text_obfuscation.count_occurrences` — the prohibited-word
  filter's own matcher (leetspeak, look-alike letters, spaced and stretched
  letters), counting instead of deciding. One stretch of text counts once,
  however many listed words match it.
  **Censored spellings** (`f*ck`, `f**k`, `sh#t`, `a*****e`) and symbol swaps the
  plain matcher misses (`sh!t`, `5h1t`) are counted by a second, jar-only pass,
  `utils.text_obfuscation.count_masked` (added 2026-12-21 after the owner's
  *"why it blind"*): a `*`/`#` run hides at most as many letters as it has stars,
  and at least half the word stays visible unless every star stands for one
  letter. `*word*` is italics, not a mask. The prohibited-word filter does **not**
  use it — it deletes, so it never guesses at hidden letters.
- **Message stage:** `disbot/cogs/swearjar/stage.py` (`order=35`).
- **Cog:** `disbot/cogs/swearjar_cog.py` — commands and the Help hook.

## Commands

- `/swearjar show [member]` · `!swearjar [@member]` — the jar.
- `/swearjar reset [member]` · `!swearjar reset [@member]` — empty one tally or the
  whole jar (Manage Server, or the bot owner).

## Rules & invariants (binding)

- **Off by default** (`swearjar_enabled`).
- **Counts only — never deletes.** The Prohibited words filter (cleanup, order 10)
  deletes; a word on both lists is removed before the jar (order 35) sees it, so it
  is not counted.
- **Which words** — the built-in list (common English swearing, no slurs;
  `use_default_words`, on) plus the server's `extra_words` (comma list, `*` = also
  longer words). Links, code, mentions and custom emoji are ignored.
- **At most 10 per message** (`MAX_HITS_PER_MESSAGE`).
- **Fine** — `fine` coins per counted word (default 0 = no fine), taken through
  `economy_service.debit_in_txn` in the same transaction as the tally (coins are
  never taken without the jar showing them); a member pays what they have, never
  below 0. Reset does
  not refund (the debit is in the economy audit log).
- **No text is ever stored or shown** — only counts, so the jar can post anywhere
  without quoting a private channel (the cross-channel lesson from sb #2494).
- **Skipped** — counting and word-chain channels, real bot commands, bots and DMs
  (the pipeline pre-filter).
- **Pipeline order** — after auto-mod and XP, before the uwulock relay (45), so a
  locked member is counted on what they wrote.
