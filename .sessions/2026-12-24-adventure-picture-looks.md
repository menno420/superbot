# 2026-12-24 — the look of the adventure pictures

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows), fresh clone

## Order

The owner, about one dragon in four styles: "A and C are both very nice in different ways, I think we should also not
necessarily lock a certain style. we should adapt to the usecases". A is a painted storybook, C a dark oil painting.

## Done

- `services/adventure/looks.py`: two named looks, `storybook` and `dark`. A story names one, a scene may name another;
  an unknown name fails the story check.
- An optional `picture` line for each scene says what must be visible. All 23 scenes have one.
- A changed look or line makes a new picture by itself.
- What members ask for with `/imagine` or the AI gets no look.
- Fix, seen in the live try of the picture tool: after a refused picture the AI later said that it had made it. It
  remembered its "I'm making your picture" and not the refusal; now it remembers both.

## Decisions made alone

- Dark: the flooded passage, the three fights, and the ending in which the village is lost. The rest is storybook.

## Checks

- Tests for the look, the line, the story check and the new picture. All 23 prompts pass the text safety check
  (highest score 0.023). The pictures themselves are looked at live after the deploy.

## Context delta

- **Discovered by hand:** the image model takes comparisons literally ("like a cat") and leaves out what is not named.

## 💡 Session idea

A check that a `picture` line names no item of the story: the first draft of the river scene gave a secret away.

## ⟲ Previous-session review

Keeping pictures by the words they were made from paid off at once: a new look needed no clean-up of old pictures.

## 📤 Run report

- **Did:** looks for adventure pictures · **Outcome:** shipped
- **Shipped:** this PR
- **Run type:** `manual`
- **⚑ Owner decisions needed:** none new (Q-0281 is open)
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** the AI storyteller uses the same list of looks
