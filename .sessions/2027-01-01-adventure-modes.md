# 2027-01-01 — Story modes and picture levels

> **Status:** `complete`
> **📊 Model:** Claude

Owner, live: an admin command for how rough AI adventures and pictures may get, from child-friendly to nearly no limits (Q-0294).

## What happened

#3012: `!adventuremode` / `/adventuremode` with four story modes and three picture levels. The mode sets the instructions
of both writers and the limits of the safety check. See `docs/subsystems/adventure.md`, Story modes and picture levels.

## Verification

- With the real safety check and models, a few cents on the owner's OpenAI key: 18 sample texts through all four modes, 10 picture
  descriptions through all three levels, the bold question over 63 descriptions, and six stories written from five ideas in
  Gentle, Mature and Open. All six were kept after the simulator.
- Codex: three rounds, 4 + 2 + 2 findings, all real and fixed. No review saw the fixes of the last two (a kept picture after a
  wait, and a failed edit); each has a test.
- **Not tried:** the panel in Discord, and a finished Bold picture.

## Context delta

- **Needed but not pointed to:** migration 144 is also taken by the held role stack #3000, which needs another number.
- **Decisions made alone:** the choice is for a whole server; sexual content stays out of every mode; Open asks once more; the
  picture level also counts for `/imagine`.
- **⚑ Self-initiated:** none

💡 Session idea: a choice per channel, so one server can have a children's channel and an adults' channel.

## ⟲ Previous-session review

The release session of today tested its merges well, but called the role stack "the next release" before running it.
