# 2026-12-24 — asking the AI for a picture

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows), fresh clone

## Order

The owner: "the AI should be able to use it image creation after a natural languare request". Ten images per member
per day stays.

## Done

- Tool `make_picture`: it takes the request, the bot makes the picture after its reply. Same gateway, safety, limits
  and switches as `/imagine`, counted together; the member comes from the message.
- The reply about a picture is the bot's own line, and becomes the reason when there is no picture.
- Runbook: `docs/operations/ai-image-generation.md` § Asking the AI for a picture.

## Checks

- Tests for the tool, the reply, the switches and the delivery; 16 sentences with a real small model, all right.

## Context delta

- **Discovered by hand:** everything the AI does for one answer shares 20 seconds, tools included. Slow work belongs
  after the reply, through the event bus and a task of its own, because a bus handler gets 5 seconds.

## 💡 Session idea

A **redraw** button under a picture ("the same, but darker"): the bot can keep the description of a picture for an hour.

## ⟲ Previous-session review

The dice tool had already solved the hard part, a model that claims what did not happen. This reuses its notes on what
the tools did instead of adding a second way.

## 📤 Run report

- **Did:** pictures through the AI · **Outcome:** shipped
- **Shipped:** this PR
- **Run type:** `manual`
- **⚑ Owner decisions needed:** none new (Q-0281 is open)
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** pictures in the adventure game
