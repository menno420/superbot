# 2026-12-28 — Ready-made word lists

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** opus-5.6 · low · feature
- **📍 Venue:** owner laptop, with the owner.

## ⟲ Previous-session review

Named lists were built so that a list is one write and one filter. That made this step small: nothing new is stored.
Improvement: the swear jar's words were chosen to count, not to remove. Check a shared list again when it gets a heavier action.

## What was done

- Six lists to start from: swearing in English, Dutch and German, slurs, sexual words, gift and money scams.
- Choosing one makes a normal list of the server's own, off and only removing. In Discord the words are in the window before saving;
  on the website they can be opened first. A list that is there by name is not offered again.
- Every list went through the English, Spanish and French dictionaries of LibreOffice (about 290,000 entries), plain and strict. That
  took out `douche*` (a shower in Dutch and French), Dick, `nigga*` (niggardly) and `milf*` (milfoil).
- An independent review also read digits as letters ("900k" is "gook" and "A55" is "ass" when hidden spellings count), found names and
  games, and missing plurals ("kutwijven"). Those are changed and in the test.

## Context delta

- **Decided here:** the swear jar keeps its own words; the English list differs from it where removing would hit ordinary words.
- **Decided here:** the public demo does not get the list of slurs.
- **Known limit:** no Dutch or German dictionary was at hand. Those were checked with hand-picked sentences.

## 🛠 Friction → guard

`tests/unit/services/test_ready_word_lists.py` keeps ordinary sentences in three languages that no list may catch.

## 💡 Session idea

Tell a server when a ready-made list got new words, with the difference and one button to add them.

## 📤 Run report

- **Did:** ready-made word lists · **Outcome:** shipped
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** ready-made sets for the filters (Relaxed, Normal, Strict)
- **⚑ Owner manual steps:** none
- **↪ Next:** those sets, or lists by AI (step 5, costs money).

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
