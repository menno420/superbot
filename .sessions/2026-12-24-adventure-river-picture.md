# 2026-12-24 — a picture for the flooded passage

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · bug fix
- **📍 Venue:** owner laptop (Windows), fresh clone

## Order

Live try of the adventure pictures, after the owner had them turned on.

## Done

- The finished picture of the flooded passage was refused by the safety check, most likely for its skeleton. Its
  `picture` line leaves the skeleton out; the story still has it. The check itself is unchanged.
- Runbook: what was seen live, and how to find out why a scene has no picture.

## Checks

- Adventure tests, and the new line passes the text check. Not seen live yet: the picture is made the next time a
  group gets there.

## Context delta

- **Discovered by hand:** a line that passes the text check easily (0.016) can still give a picture that is refused.

## 💡 Session idea

Make the pictures of a new story once before it goes live, so that a refused one is found by us and not by players.

## ⟲ Previous-session review

Testing prompts only as text was not enough; the live try found what it missed.

## 📤 Run report

- **Did:** one picture line · **Outcome:** shipped
- **Shipped:** this PR
- **Run type:** `manual`
- **⚑ Owner decisions needed:** none new (Q-0281 is open)
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** see the new picture in a game
