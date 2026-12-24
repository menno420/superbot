# 2026-12-24 — fair and visible image budget

> **Status:** `in-progress`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows), fresh clone

## Order

Improve the image generation of PRs 2580, 2582 and 2584: show who asked, a fair share per server, a budget from
settings with a monthly ceiling, and an Adventure picture that belongs to its scene. Measure whether ordinary
fantasy fights are refused, without loosening the check.

## Done (PR 2585)

- A public picture names the member (display name and real username, plain text, no ping). A member who may not send
  messages and attach files in the channel gets no picture there, and nothing is spent when the bot can't post.
- One server may use half of the members' daily budget, and half of the Adventure one.
- Six bounded variables; the defaults are the old numbers. A wrong value keeps the default. The monthly ceiling is
  31 times the daily budget, so it changes nothing until somebody raises the daily one.
- **Image budget** in the AI panel: today and this month, for the platform owner only.
- The Adventure key is guild/run/scene/slot. The revision is gone from the key and from both checks.
- Runbook updated: `docs/operations/ai-image-generation.md`.

## Decisions made alone

- 50% per server (`AI_IMAGE_SERVER_SHARE_PERCENT`): the brief named no number.
- A username in the text and not a mention: a mention without a ping can show as an unknown user.

## Flagged for maintainer

- Q-0281: 10 of 12 plain fantasy fights are refused. The check is unchanged.
- The Adventure change has tests only: nothing calls the hook yet.

## Context delta

- **Discovered by hand:** OpenAI's own `flagged` verdict refuses fights below our 0.5, so that number alone decides
  little. Pressing a button in a channel needs no right to post there, so a public answer needs its own check.

## 💡 Session idea

Tell a member **what** was refused ("this looks violent") instead of one sentence for every refusal, so they can
word it differently. The gateway knows the category already.

## ⟲ Previous-session review

The image work had strict tests for the providers, but the switch to a standalone message dropped the name that the
reply had shown. A change of how something is delivered deserves the question what the old form told people.

## 📤 Run report

- **Did:** visible, fair and settable image budget · **Outcome:** shipped
- **Shipped:** #2585
- **Run type:** `manual`
- **⚑ Owner decisions needed:** Q-0281 (fantasy fights)
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** the owner's choice of a Cloudflare plan and higher numbers
