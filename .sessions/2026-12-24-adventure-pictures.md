# 2026-12-24 — pictures in the adventure game

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows), fresh clone

## Order

The owner: image creation "will also be used for the dungeons and dragons game". The story never waits for a picture.

## Done

- One picture for each scene, made the first time a group gets there, kept in `adventure_pictures` (migration 126) and
  shown to every group after that.
- The scene is posted at once; a new picture is added to the message when it is ready, if the scene is still on show.
- `AI_ADVENTURE_IMAGE_GENERATION_ENABLED` is now an off switch: the pictures follow image generation.

## Decisions made alone

- Kept pictures instead of a new one for each group: 23 images in total, and everybody sees the same place.
- A kept picture is shown also where a server has AI switched off, because nothing is sent anywhere then.
- An attachment above the text, not a picture inside the embed: an edit of the embed can't lose it.

## Checks

- Tests on the imitation Discord with memory and with a real Postgres: late, too late, refused, missing right, database away.

## Context delta

- **Discovered by hand:** the first version of the hook threw a finished picture away when the players had moved on.
  With kept pictures that is the wrong thing to do: the next group needs it.

## 💡 Session idea

A page for the platform owner with the kept pictures of a story, with **Make again** under each: one odd picture is seen
by everybody.

## ⟲ Previous-session review

The adventure engine posts from what is stored and may be cut off anywhere. That made this small: a picture is one more
thing that may come later.

## 📤 Run report

- **Did:** pictures in adventures · **Outcome:** shipped
- **Shipped:** this PR
- **Run type:** `manual`
- **⚑ Owner decisions needed:** none new (Q-0281 is open)
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** the owner looks at the pictures while playing
