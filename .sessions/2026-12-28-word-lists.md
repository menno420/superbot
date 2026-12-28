# 2026-12-28 — Named word lists

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** opus-5.6 · low · feature
- **📍 Venue:** owner laptop, with the owner.

## ⟲ Previous-session review

Speechlock and the clearer picture errors are live. That card said named lists were next, and the plan had enough to build from.
Improvement: the plan said single letters were refused; only a letter with a star was. Check such a line in the code when writing it.

## What was done

- A server can make up to 10 lists of words, each with a switch, channels, an action and a line for the member of its own. They are
  filters with the key `list:<id>`, so the choice per channel, the website, `!automod` and the history treat them like the others.
- A save is one write and one line in the log and history. Undo of a delete puts the list back under its old id, with the choices of
  its channels.
- A single letter counts anywhere in a message, and only in a list that is not on for the whole server.
- When several lists catch a message, the strictest one acts. A list for staff never keeps a message that another list removes.
- `!cleanuphistory` also looks for the words of the lists that remove messages in that channel.
- The spaced-out word next to other words ("such a b a d", BUG-0042) is not in here. A first version also read "a 5 s" as a word, so
  #2762 does it with the other matcher bugs.

## Context delta

- **Decided here:** the filter rows of a deleted list stay, so that an undo is complete. They are not shown.
- **Known limit:** a list over 4,000 letters can not be edited in Discord, only on the website.

## 🛠 Friction → guard

A refused save drew the page again and lost what was typed. The page now keeps the words until they are saved.

## 💡 Session idea

Let the reply packs and the swear jar pick one of these lists, so that a server types its words once.

## 📤 Run report

- **Did:** named word lists · **Outcome:** shipped
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **↪ Next:** ready-made sets (step 4 of the message rules plan).

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
