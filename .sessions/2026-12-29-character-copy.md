# 2026-12-29 — Align Character descriptions with the privacy fix

> **Status:** `complete`
> **Run type:** manual

## Arc and checks

The coordinator found that the public description still promised coins after
the code stopped showing them. Based on #2840 at 1f075e8f. Updated the
command text source, site command text, both browser strings and two
dashboard briefs. Existing help and catalogue parity checks apply.
Connector-only work. The coordinator owns deployment and live verification.

## Context delta

- **Needed but not pointed to:** the website summary reads command_texts.json.
- **Pointed to but didn't need:** wallet storage.
- **Discovered by hand:** the dashboard kept both old command briefs.
- **Decisions made alone:** mention deeds in place of coins.
- **Flagged for maintainer:** inspect the website and Help after rollout.
- **🛠 Friction → guard:** a regression now checks the public Character descriptions.
- **📊 Model:** gpt-6

## 📤 Run report

- **Did:** aligned the public descriptions · **Outcome:** draft for review
- **Shipped:** candidate on `codex/character-copy-29`
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** check the live command summary from the member account.
