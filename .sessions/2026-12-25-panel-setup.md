# 2026-12-25 — Set up your server on the website

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** cloud session

The control panel now has a guided first setup (welcome, staff, spam, log), and an owner can choose there where the log,
level-ups, coins, prizes and weekly winners go. PR #2646.

- Those channels are bindings, not settings, so the panel could not see them. `services/channel_slots.py` offers them and
  writes through the existing binding pipeline.
- A step saves its main switch last: a refused log channel leaves the log off instead of on without a place.
- Checked in a browser at two widths with a stand-in for the bot. Not on a real server: the panel's sign-in needs keys only
  the owner can set (`docs/operations/botsite-deploy.md`).
- Next, asked by the owner the same day: staff commands and private answers in every channel, posts on a schedule, a
  profile card that updates itself, more server templates, and trying the AI helper on servers with different layouts.

## 💡 Session idea
Show in the setup page what the bot would post, such as the welcome picture, before it is saved.

## ⟲ Previous-session review
The Channels page made it possible to switch features per channel, but nothing told a new owner to begin with the basics.
