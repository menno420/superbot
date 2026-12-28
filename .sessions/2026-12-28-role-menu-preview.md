# 2026-12-28 — Role menus with a preview, in one message

> **Status:** `in-progress`
> **Run type:** owner-directed

- **📊 Model:** opus-5.6 · low · feature
- **📍 Venue:** owner laptop, with the owner; Discord on SuperBot Test 2026-12-21 and the live control panel.

## ⟲ Previous-session review

The word lists were called shipped before anybody saw them work, and the next card repaired that. This session looked at the live
screen first: every bug below was seen there before it was changed. Improvement: start a redesign with a test as the owner does it.

## What was done

- Made a menu live as the owner would. Found: roles chosen under Colours or Packs were dropped by Roles; closing a list already made
  roles in the server; a staff role was offered without a warning; each role was named twice; every step left a message behind.
- The builder is one message now. Each step shows the menu itself, drawn by the code that draws the posted one.
- Six ready-made menus bring their roles. They are made on Post, after the rights in the channel are checked.
- A role with staff rights needs an extra yes, also when it got those rights while the menu was being made.
- The menus of a server open in place too, with their preview. Deleting asks first. Reposting sends the new message before the old
  one goes.
- "Autoroles" finds both kinds: on joining, and picked by the member.

## Decisions recorded

Q-0291: always a preview, and menus update in place everywhere. Both are in the rules for views.

## Context delta

- The layout simulator of July and its test are gone: they described the old buttons, and said to delete them in that case.
- The exceptions of `edit_in_place` for this builder are gone, so the checker guards it.
- A changed menu keeps its emoji now. The old editor wiped them.

## 🛠 Friction → guard

`ruff format tests/unit/views` rewrites 110 files that nobody asked for. Give it the file names.

## 💡 Session idea

Count per release how many exceptions `edit_in_place` still has, so the owner can see the wish of today come closer.

## 📤 Run report

- **Did:** the builder in Discord · **Outcome:** built, live check after the merge
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **↪ Next:** the same on the website, then Setup and Cleanup in place.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
