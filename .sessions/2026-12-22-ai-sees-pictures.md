# 2026-12-22 — the AI can look at pictures and GIFs

> **Status:** `complete`
> **Run type:** owner-directed feature

- **📊 Model:** claude · opus-5.6 · high · code
- **📍 Venue:** owner laptop (Windows)

## Order

Owner: "does this also mean we could make the bots AI see and react to images and gifs?", then
started the proposed task.

## How it works

- `services/ai_pictures.py` takes pictures from the message being answered and the one it replies
  to: uploads, picture links and GIF-picker previews. Only Discord's own servers are opened.
- Everything is re-encoded as a small JPEG (1024 px; frames 512 px). Neither provider reads an
  animation, so a GIF becomes at most four stills. A GIF from the picker arrives as a video, of
  which Discord gives one still.
- `AIRequest.images` carries them; both provider adapters put them before the words. Without
  pictures the request is unchanged.
- Off by default (`ai_guild_policy.see_images`, migration 111). Per day at most 10 pictures for a
  member and 50 for a server, counted in memory (a restart starts the day again).
- If the provider refuses, the words are answered once without the picture and the bot says it
  could not see it.

## Cost (provider pages, 2026-12-22)

- Live chat runs on Claude Haiku 4.5 (seen 2026-12-22): at most 1,369 tokens per 1024 px picture
  at $1 per million input tokens, so about $0.0014. Every tool step sends the picture again.
- gpt-4o-mini: 2,833 tokens coarse, plus 5,667 per 512 px tile in detail, at $0.15 per million
  input tokens: up to about $0.004 for one picture. The page marks this model as deprecated.
- claude-sonnet-4-6: up to 1,369 tokens for one picture. The price was not looked up.
- A question that makes the AI use tools sends the picture again at each step.

## Found in the live check of #2510

- Right: an expired button says so; the AI answers only when mentioned.
- Wrong: the rank picture still had tiny text. The live host has no DejaVu, and Pillow's fallback
  ignored the size. DejaVu Sans now ships in `disbot/assets/fonts` (Bitstream Vera license).

- Right: Games off in one channel refuses `!blackjack` there, hides Games in Help and leaves the
  other channels alone. Wrong: two refusals; `cleanup_cog` now leaves the answer to the command gate.
- Still rough: Final review in `!setupadvanced` shows internal names such as `set_cog_routing`.

## Not done

Reacting with an emoji. Not tested live yet: whether the live bot's key accepts pictures.
