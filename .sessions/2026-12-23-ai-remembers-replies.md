# 2026-12-23 — The bot remembers its fixed answers and sees what you reply to

> **Status:** `complete`
> **Run type:** owner-directed fix

- **📊 Model:** claude · opus-5.6 · high · bugfix
- **📍 Venue:** owner laptop (Windows)

## Done

- Fixed answers are kept in the chat memory like the model's own (BUG-0035).
- The message a member replies to is shown to the model, also right after a restart.
- "How many pops for a balanced d100 paragon" is answered without a named paragon.

## Open

- Live check after the deploy.

## Enders

- **💡 Session idea:** a test that walks every place the bot sends an AI answer and checks that it is
  remembered.
- **⟲ Previous-session review:** each new fixed answer made the memory worse and no test looked at the
  message after it.

## Context delta

- **Discovered by hand:** the chat memory lives in the process, so every deploy empties it.
